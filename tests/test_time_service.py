from datetime import date

import pytest
from app.schemas.availability import AvailabilityCreate
from app.services.time_service import generate_slots
from pydantic import ValidationError


def test_generate_slots():
    slots = generate_slots(date(2026, 12, 7), "09:00", "10:00", 30)
    assert slots == [("09:00", "09:30"), ("09:30", "10:00")]


@pytest.mark.parametrize(
    ("start", "end", "duration"),
    [("09:00", "10:00", 0), ("10:00", "09:00", 30), ("09:00", "09:00", 30)],
)
def test_generate_slots_rejects_invalid_range_or_duration(start, end, duration):
    with pytest.raises(ValueError):
        generate_slots(date(2026, 12, 7), start, end, duration)


def test_generate_slots_rejects_non_hhmm_times():
    with pytest.raises(ValueError, match="HH:MM"):
        generate_slots(date(2026, 12, 7), "09:00:30", "10:00", 30)


def test_availability_rejects_end_time_before_start_time():
    with pytest.raises(ValidationError):
        AvailabilityCreate(
            doctor_id="doctor-1",
            weekday=0,
            start_time="10:00",
            end_time="09:00",
            slot_duration_minutes=30,
        )
