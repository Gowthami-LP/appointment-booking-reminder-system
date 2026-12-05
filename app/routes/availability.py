from datetime import date, datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.core.dependencies import require_roles
from app.database.mongodb import get_database
from app.schemas.availability import AvailabilityCreate
from app.services.time_service import generate_slots, local_datetime

router = APIRouter(prefix="/availability", tags=["Availability"])


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_availability(
    payload: AvailabilityCreate, user=Depends(require_roles("admin", "doctor"))
):
    db = get_database()
    doctor = await db.doctors.find_one({"_id": payload.doctor_id, "is_active": True})
    if not doctor:
        raise HTTPException(404, "Active doctor not found")
    if user["role"] == "doctor" and user["email"] != doctor["email"]:
        raise HTTPException(403, "Doctors can manage only their own availability")
    if payload.start_time >= payload.end_time:
        raise HTTPException(400, "Start time must be before end time")
    document = payload.model_dump()
    await db.availability.update_one(
        {"doctor_id": payload.doctor_id, "weekday": payload.weekday},
        {"$set": document, "$setOnInsert": {"_id": uuid4().hex}},
        upsert=True,
    )
    return {"message": "Availability saved", **document}


@router.get("/{doctor_id}")
async def get_availability(doctor_id: str):
    items = []
    async for item in get_database().availability.find({"doctor_id": doctor_id}).sort("weekday", 1):
        item["id"] = str(item.pop("_id"))
        items.append(item)
    return items


@router.get("/{doctor_id}/slots")
async def get_available_slots(doctor_id: str, slot_date: date = Query(alias="date")):
    db = get_database()
    doctor = await db.doctors.find_one({"_id": doctor_id, "is_active": True})
    if not doctor:
        raise HTTPException(404, "Active doctor not found")
    rule = await db.availability.find_one({"doctor_id": doctor_id, "weekday": slot_date.weekday()})
    if not rule:
        return {"date": slot_date.isoformat(), "available_slots": []}

    slots = generate_slots(
        slot_date, rule["start_time"], rule["end_time"], rule["slot_duration_minutes"]
    )
    day_start = local_datetime(slot_date, "00:00")
    day_end = local_datetime(date.fromordinal(slot_date.toordinal() + 1), "00:00")
    booked_intervals: list[tuple[datetime, datetime]] = []
    async for appointment in db.appointments.find(
        {
            "doctor_id": doctor_id,
            "start_at": {"$lt": day_end},
            "end_at": {"$gt": day_start},
            "status": {"$in": ["PENDING", "CONFIRMED"]},
        }
    ):
        b_start = appointment["start_at"]
        b_end = appointment["end_at"]
        if b_start.tzinfo is None:
            b_start = b_start.replace(tzinfo=timezone.utc)
        if b_end.tzinfo is None:
            b_end = b_end.replace(tzinfo=timezone.utc)
        booked_intervals.append((b_start, b_end))

    now = datetime.now(timezone.utc)
    available = []
    for start, end in slots:
        start_at = local_datetime(slot_date, start)
        end_at = local_datetime(slot_date, end)
        if start_at <= now:
            continue
        overlaps = any(
            start_at < booked_end and end_at > booked_start
            for booked_start, booked_end in booked_intervals
        )
        if not overlaps:
            available.append({"start_time": start, "end_time": end})
    return {"date": slot_date.isoformat(), "available_slots": available}
