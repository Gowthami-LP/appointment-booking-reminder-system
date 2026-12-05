from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from app.core.config import settings


def parse_clock(clock: str) -> time:
    try:
        parsed_time = time.fromisoformat(clock)
    except ValueError as exc:
        raise ValueError("Time must use HH:MM format") from exc
    if parsed_time.strftime("%H:%M") != clock:
        raise ValueError("Time must use HH:MM format")
    return parsed_time


def local_datetime(day: date, clock: str) -> datetime:
    parsed_time = parse_clock(clock)
    local = datetime.combine(day, parsed_time).replace(tzinfo=ZoneInfo(settings.app_timezone))
    return local.astimezone(timezone.utc)


def generate_slots(day: date, start: str, end: str, duration: int):
    if duration <= 0:
        raise ValueError("Slot duration must be positive")

    start_dt = datetime.combine(day, parse_clock(start))
    end_dt = datetime.combine(day, parse_clock(end))
    if start_dt >= end_dt:
        raise ValueError("Slot start time must be before end time")

    slots = []
    current = start_dt
    while current + timedelta(minutes=duration) <= end_dt:
        slots.append(
            (current.strftime("%H:%M"), (current + timedelta(minutes=duration)).strftime("%H:%M"))
        )
        current += timedelta(minutes=duration)
    return slots
