import asyncio
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from app.core.dependencies import get_current_user
from app.schemas.availability import AvailabilityCreate
from app.services.cache_service import get_cached_doctors
from app.services.time_service import local_datetime
from fastapi.testclient import TestClient
from pydantic import ValidationError


class _AsyncCursor:
    def __init__(self, docs):
        self._docs = list(docs)

    def __aiter__(self):
        self._iter = iter(self._docs)
        return self

    async def __anext__(self):
        try:
            return next(self._iter)
        except StopIteration as exc:
            raise StopAsyncIteration from exc


def test_create_doctor_returns_id_without_underscore_id():
    from app.main import app

    db = SimpleNamespace(
        doctors=SimpleNamespace(
            find_one=AsyncMock(return_value=None),
            insert_one=AsyncMock(return_value=None),
        )
    )
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "admin-1",
        "role": "admin",
        "email": "admin@example.com",
    }
    try:
        with (
            patch("app.main.connect_to_mongo", new_callable=AsyncMock),
            patch("app.main.close_mongo_connection", new_callable=AsyncMock),
            patch("app.routes.doctors.get_database", return_value=db),
            patch("app.routes.doctors.invalidate_doctor_cache", new_callable=AsyncMock),
            TestClient(app) as client,
        ):
            response = client.post(
                "/api/v1/doctors",
                json={
                    "name": "Dr. Priya",
                    "specialization": "Cardiology",
                    "email": "PRIYA@clinic.example",
                    "phone": "9876543211",
                    "consultation_fee": 500,
                },
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 201
    body = response.json()
    assert "id" in body
    assert "_id" not in body
    assert body["email"] == "priya@clinic.example"


def test_get_cached_doctors_escapes_regex_special_chars():
    captured_query = {}

    def fake_find(query):
        captured_query.update(query)
        return _AsyncCursor([{"_id": "doc-1", "name": "Dr. A", "specialization": "ENT (Head)"}])

    db = SimpleNamespace(doctors=SimpleNamespace(find=fake_find))
    with (
        patch(
            "app.services.cache_service.redis_client.get",
            new_callable=AsyncMock,
            return_value=None,
        ),
        patch("app.services.cache_service.redis_client.setex", new_callable=AsyncMock),
        patch("app.services.cache_service.get_database", return_value=db),
    ):
        result = asyncio.run(get_cached_doctors("ENT [invalid"))

    assert len(result) == 1
    assert captured_query["specialization"]["$regex"] == r"ENT\ \[invalid"


def test_availability_rejects_window_smaller_than_slot_duration():
    with pytest.raises(ValidationError, match="at least one slot"):
        AvailabilityCreate(
            doctor_id="doctor-1",
            weekday=0,
            start_time="09:00",
            end_time="09:15",
            slot_duration_minutes=30,
        )


def test_get_available_slots_filters_past_and_overlapping_slots():
    from app.main import app

    future_day = date.today() + timedelta(days=7)
    rule = {
        "doctor_id": "doc-1",
        "weekday": future_day.weekday(),
        "start_time": "09:00",
        "end_time": "11:00",
        "slot_duration_minutes": 30,
    }
    # A 60-minute booking from 09:00 to 10:00 (even if naive from MongoDB) blocks 09:00 and 09:30.
    existing_appt = {
        "start_at": local_datetime(future_day, "09:00").replace(tzinfo=None),
        "end_at": local_datetime(future_day, "10:00").replace(tzinfo=None),
        "status": "CONFIRMED",
    }

    doctor_find_one = AsyncMock(return_value={"_id": "doc-1", "is_active": True})
    db = SimpleNamespace(
        doctors=SimpleNamespace(find_one=doctor_find_one),
        availability=SimpleNamespace(find_one=AsyncMock(return_value=rule)),
        appointments=SimpleNamespace(find=lambda _: _AsyncCursor([existing_appt])),
    )

    with (
        patch("app.main.connect_to_mongo", new_callable=AsyncMock),
        patch("app.main.close_mongo_connection", new_callable=AsyncMock),
        patch("app.routes.availability.get_database", return_value=db),
        TestClient(app) as client,
    ):
        future_resp = client.get(f"/api/v1/availability/doc-1/slots?date={future_day.isoformat()}")

    assert future_resp.status_code == 200
    assert future_resp.json()["available_slots"] == [
        {"start_time": "10:00", "end_time": "10:30"},
        {"start_time": "10:30", "end_time": "11:00"},
    ]

    past_day = date.today() - timedelta(days=7)
    rule_past = {**rule, "weekday": past_day.weekday()}
    past_doctor_find_one = AsyncMock(return_value={"_id": "doc-1", "is_active": True})
    db_past = SimpleNamespace(
        doctors=SimpleNamespace(find_one=past_doctor_find_one),
        availability=SimpleNamespace(find_one=AsyncMock(return_value=rule_past)),
        appointments=SimpleNamespace(find=lambda _: _AsyncCursor([])),
    )
    with (
        patch("app.main.connect_to_mongo", new_callable=AsyncMock),
        patch("app.main.close_mongo_connection", new_callable=AsyncMock),
        patch("app.routes.availability.get_database", return_value=db_past),
        TestClient(app) as client,
    ):
        past_resp = client.get(f"/api/v1/availability/doc-1/slots?date={past_day.isoformat()}")

    assert past_resp.status_code == 200
    assert past_resp.json()["available_slots"] == []
    assert datetime.now(timezone.utc) is not None
