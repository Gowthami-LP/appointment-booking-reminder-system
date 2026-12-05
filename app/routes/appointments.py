import logging
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, status
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.core.config import settings
from app.core.dependencies import get_current_user
from app.database.mongodb import get_database
from app.schemas.appointment import AppointmentCreate, RescheduleRequest
from app.services.time_service import generate_slots, local_datetime
from app.tasks.email_tasks import send_email_task

router = APIRouter(prefix="/appointments", tags=["Appointments"])
logger = logging.getLogger(__name__)
ACTIVE_STATUSES = ["PENDING", "CONFIRMED"]


def serialize(doc):
    doc["id"] = str(doc.pop("_id"))
    return doc


async def schedule_reminders(db, appointment_id: str, start_at: datetime) -> None:
    """Persist 24-hour and 1-hour reminder records for future dispatch by Celery Beat."""
    now = datetime.now(timezone.utc)
    for kind, when in [
        ("24_HOUR", start_at - timedelta(hours=24)),
        ("1_HOUR", start_at - timedelta(hours=1)),
    ]:
        if when > now:
            await db.reminders.update_one(
                {"appointment_id": appointment_id, "reminder_type": kind},
                {
                    "$setOnInsert": {
                        "_id": uuid4().hex,
                        "appointment_id": appointment_id,
                        "reminder_type": kind,
                        "scheduled_at": when,
                        "status": "PENDING",
                    }
                },
                upsert=True,
            )


def enqueue_email(
    recipient: str,
    subject: str,
    body: str,
    appointment_id: str | None = None,
    notification_type: str = "APPOINTMENT_CONFIRMATION",
) -> None:
    try:
        send_email_task.delay(
            recipient,
            subject,
            body,
            appointment_id=appointment_id,
            notification_type=notification_type,
        )
    except Exception:
        # Booking remains saved even if the broker is temporarily unavailable.
        logger.exception("Could not enqueue email (%s) to %s", notification_type, recipient)


async def validate_slot(
    doctor_id: str,
    appointment_date: date,
    start_time: str,
    exclude_appointment_id: str | None = None,
):
    db = get_database()
    doctor = await db.doctors.find_one({"_id": doctor_id, "is_active": True})
    if not doctor:
        raise HTTPException(404, "Active doctor not found")
    rule = await db.availability.find_one(
        {"doctor_id": doctor_id, "weekday": appointment_date.weekday()}
    )
    if not rule:
        raise HTTPException(400, "Doctor is not available on this day")
    valid_starts = {
        slot[0]
        for slot in generate_slots(
            appointment_date, rule["start_time"], rule["end_time"], rule["slot_duration_minutes"]
        )
    }
    if start_time not in valid_starts:
        raise HTTPException(400, "Requested time is not a valid appointment slot")
    start_at = local_datetime(appointment_date, start_time)
    if start_at <= datetime.now(timezone.utc):
        raise HTTPException(400, "Appointment must be in the future")
    end_at = start_at + timedelta(minutes=rule["slot_duration_minutes"])

    overlap_query: dict = {
        "doctor_id": doctor_id,
        "status": {"$in": ACTIVE_STATUSES},
        "start_at": {"$lt": end_at},
        "end_at": {"$gt": start_at},
    }
    if exclude_appointment_id:
        overlap_query["_id"] = {"$ne": exclude_appointment_id}
    if await db.appointments.find_one(overlap_query):
        raise HTTPException(409, "This appointment slot overlaps an existing booking")

    return doctor, start_at, end_at


async def ensure_appointment_access(db, appointment: dict, user: dict) -> None:
    role = user["role"]
    if role == "admin":
        return
    if role == "patient":
        allowed = appointment["patient_id"] == user["id"]
    elif role == "doctor":
        doctor = await db.doctors.find_one(
            {"_id": appointment["doctor_id"], "email": user["email"]}
        )
        allowed = doctor is not None
    else:
        allowed = False
    if not allowed:
        raise HTTPException(403, "Not allowed to access this appointment")


@router.post("", status_code=status.HTTP_201_CREATED)
async def book_appointment(payload: AppointmentCreate, user=Depends(get_current_user)):
    if user["role"] != "patient":
        raise HTTPException(403, "Only patients can book appointments")
    doctor, start_at, end_at = await validate_slot(
        payload.doctor_id, payload.appointment_date, payload.start_time
    )
    db = get_database()
    appointment = {
        "_id": uuid4().hex,
        "patient_id": user["id"],
        "patient_name": user["name"],
        "patient_email": user["email"],
        "doctor_id": payload.doctor_id,
        "doctor_name": doctor["name"],
        "appointment_date": payload.appointment_date.isoformat(),
        "start_time": payload.start_time,
        "end_time": end_at.astimezone(ZoneInfo(settings.app_timezone)).strftime("%H:%M"),
        "start_at": start_at,
        "end_at": end_at,
        "reason": payload.reason,
        "status": "CONFIRMED",
        "created_at": datetime.now(timezone.utc),
    }
    try:
        await db.appointments.insert_one(appointment)
    except DuplicateKeyError as exc:
        raise HTTPException(409, "This appointment slot has already been booked") from exc

    appointment_id = appointment["_id"]
    await schedule_reminders(db, appointment_id, start_at)
    enqueue_email(
        user["email"],
        "Appointment confirmed",
        (
            f"Your appointment with {doctor['name']} is booked for "
            f"{payload.appointment_date} at {payload.start_time}."
        ),
        appointment_id=appointment_id,
        notification_type="APPOINTMENT_CONFIRMATION",
    )
    return {"id": appointment_id, "message": "Appointment booked", "status": appointment["status"]}


@router.get("")
async def list_appointments(user=Depends(get_current_user)):
    query = {}
    if user["role"] == "patient":
        query["patient_id"] = user["id"]
    elif user["role"] == "doctor":
        doctor = await get_database().doctors.find_one({"email": user["email"]})
        query["doctor_id"] = str(doctor["_id"]) if doctor else "__none__"
    elif user["role"] != "admin":
        raise HTTPException(403, "Not allowed to list appointments")
    items = []
    async for doc in get_database().appointments.find(query).sort("start_at", 1):
        items.append(serialize(doc))
    return items


@router.get("/{appointment_id}")
async def get_appointment(appointment_id: str, user=Depends(get_current_user)):
    doc = await get_database().appointments.find_one({"_id": appointment_id})
    if not doc:
        raise HTTPException(404, "Appointment not found")
    await ensure_appointment_access(get_database(), doc, user)
    return serialize(doc)


@router.patch("/{appointment_id}/cancel")
async def cancel_appointment(appointment_id: str, user=Depends(get_current_user)):
    db = get_database()
    doc = await db.appointments.find_one({"_id": appointment_id})
    if not doc:
        raise HTTPException(404, "Appointment not found")
    await ensure_appointment_access(db, doc, user)
    if doc["status"] not in ACTIVE_STATUSES:
        raise HTTPException(400, "Appointment cannot be cancelled")

    updated = await db.appointments.find_one_and_update(
        {"_id": appointment_id, "status": {"$in": ACTIVE_STATUSES}},
        {"$set": {"status": "CANCELLED", "cancelled_at": datetime.now(timezone.utc)}},
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        raise HTTPException(400, "Appointment cannot be cancelled")

    await db.reminders.update_many(
        {"appointment_id": appointment_id, "status": "PENDING"}, {"$set": {"status": "CANCELLED"}}
    )
    enqueue_email(
        doc["patient_email"],
        "Appointment cancelled",
        (
            f"Your appointment with {doc['doctor_name']} on "
            f"{doc['appointment_date']} at {doc['start_time']} has been cancelled."
        ),
        appointment_id=appointment_id,
        notification_type="APPOINTMENT_CANCELLATION",
    )
    return {"message": "Appointment cancelled"}


@router.patch("/{appointment_id}/reschedule")
async def reschedule_appointment(
    appointment_id: str, payload: RescheduleRequest, user=Depends(get_current_user)
):
    db = get_database()
    old = await db.appointments.find_one({"_id": appointment_id})
    if not old:
        raise HTTPException(404, "Appointment not found")
    await ensure_appointment_access(db, old, user)
    if old["status"] not in ACTIVE_STATUSES:
        raise HTTPException(400, "Only active appointments can be rescheduled")
    if (
        payload.appointment_date.isoformat() == old["appointment_date"]
        and payload.start_time == old["start_time"]
    ):
        raise HTTPException(400, "New slot must differ from the current appointment slot")

    _, new_start, new_end = await validate_slot(
        old["doctor_id"],
        payload.appointment_date,
        payload.start_time,
        exclude_appointment_id=appointment_id,
    )
    claimed = await db.appointments.find_one_and_update(
        {"_id": appointment_id, "status": {"$in": ACTIVE_STATUSES}},
        {"$set": {"status": "RESCHEDULED"}},
        return_document=ReturnDocument.BEFORE,
    )
    if not claimed:
        raise HTTPException(409, "Appointment state changed; please retry")

    new_doc = {k: v for k, v in old.items() if k != "_id"}
    new_doc["_id"] = uuid4().hex
    new_doc.update(
        {
            "appointment_date": payload.appointment_date.isoformat(),
            "start_time": payload.start_time,
            "end_time": new_end.astimezone(ZoneInfo(settings.app_timezone)).strftime("%H:%M"),
            "start_at": new_start,
            "end_at": new_end,
            "status": "CONFIRMED",
            "rescheduled_from": appointment_id,
            "created_at": datetime.now(timezone.utc),
        }
    )
    try:
        await db.appointments.insert_one(new_doc)
    except DuplicateKeyError as exc:
        await db.appointments.update_one(
            {"_id": appointment_id}, {"$set": {"status": claimed["status"]}}
        )
        raise HTTPException(409, "Requested slot is already booked") from exc

    await db.reminders.update_many(
        {"appointment_id": appointment_id, "status": "PENDING"}, {"$set": {"status": "CANCELLED"}}
    )
    new_id = new_doc["_id"]
    await schedule_reminders(db, new_id, new_start)
    enqueue_email(
        old["patient_email"],
        "Appointment rescheduled",
        (
            f"Your appointment with {old['doctor_name']} has been rescheduled to "
            f"{payload.appointment_date} at {payload.start_time}."
        ),
        appointment_id=new_id,
        notification_type="APPOINTMENT_RESCHEDULED",
    )
    return {"message": "Appointment rescheduled", "new_appointment_id": new_id}
