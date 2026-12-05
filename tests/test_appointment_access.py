import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from app.core.dependencies import get_current_user
from app.routes.appointments import ensure_appointment_access
from fastapi import HTTPException
from fastapi.testclient import TestClient


def test_doctor_cannot_access_another_doctors_appointment():
    db = SimpleNamespace(doctors=SimpleNamespace(find_one=AsyncMock(return_value=None)))
    appointment = {"doctor_id": "doctor-1"}
    user = {"role": "doctor", "email": "doctor@example.com"}

    with pytest.raises(HTTPException) as error:
        asyncio.run(ensure_appointment_access(db, appointment, user))

    assert error.value.status_code == 403


def test_doctor_can_access_their_own_appointment():
    db = SimpleNamespace(
        doctors=SimpleNamespace(find_one=AsyncMock(return_value={"_id": "doctor-1"}))
    )
    appointment = {"doctor_id": "doctor-1"}
    user = {"role": "doctor", "email": "doctor@example.com"}

    asyncio.run(ensure_appointment_access(db, appointment, user))

    db.doctors.find_one.assert_awaited_once_with({"_id": "doctor-1", "email": "doctor@example.com"})


def test_cancel_rejects_rescheduled_appointment():
    from app.main import app

    appointment = {
        "_id": "appt-1",
        "patient_id": "patient-1",
        "doctor_id": "doctor-1",
        "status": "RESCHEDULED",
    }
    db = SimpleNamespace(appointments=SimpleNamespace(find_one=AsyncMock(return_value=appointment)))
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "patient-1",
        "role": "patient",
        "email": "p@example.com",
    }
    try:
        with (
            patch("app.main.connect_to_mongo", new_callable=AsyncMock),
            patch("app.main.close_mongo_connection", new_callable=AsyncMock),
            patch("app.routes.appointments.get_database", return_value=db),
            TestClient(app) as client,
        ):
            response = client.patch("/api/v1/appointments/appt-1/cancel")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 400


def test_reschedule_rejects_same_slot():
    from app.main import app

    appointment = {
        "_id": "appt-1",
        "patient_id": "patient-1",
        "doctor_id": "doctor-1",
        "appointment_date": "2026-12-10",
        "start_time": "10:00",
        "status": "CONFIRMED",
    }
    db = SimpleNamespace(appointments=SimpleNamespace(find_one=AsyncMock(return_value=appointment)))
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "patient-1",
        "role": "patient",
        "email": "p@example.com",
    }
    try:
        with (
            patch("app.main.connect_to_mongo", new_callable=AsyncMock),
            patch("app.main.close_mongo_connection", new_callable=AsyncMock),
            patch("app.routes.appointments.get_database", return_value=db),
            TestClient(app) as client,
        ):
            response = client.patch(
                "/api/v1/appointments/appt-1/reschedule",
                json={"appointment_date": "2026-12-10", "start_time": "10:00"},
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 400
