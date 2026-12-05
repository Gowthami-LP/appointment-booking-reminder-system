import logging
from datetime import datetime, timedelta, timezone

from pymongo import ReturnDocument

from app.tasks.celery_app import celery_app
from app.tasks.email_tasks import send_reminder_email

logger = logging.getLogger(__name__)


@celery_app.task(name="app.tasks.reminder_tasks.dispatch_due_reminders")
def dispatch_due_reminders():
    from app.database.sync_mongodb import get_sync_client_and_database

    client, db = get_sync_client_and_database()
    now = datetime.now(timezone.utc)
    due_before = now + timedelta(minutes=1)
    stale_before = now - timedelta(minutes=5)
    dispatched = 0
    try:
        # Requeue reminders stuck in PROCESSING after a worker crash or enqueue failure.
        db.reminders.update_many(
            {"status": "PROCESSING", "processing_started_at": {"$lte": stale_before}},
            {"$set": {"status": "PENDING"}, "$unset": {"processing_started_at": ""}},
        )

        while True:
            reminder = db.reminders.find_one_and_update(
                {"status": "PENDING", "scheduled_at": {"$lte": due_before}},
                {"$set": {"status": "PROCESSING", "processing_started_at": now}},
                sort=[("scheduled_at", 1)],
                return_document=ReturnDocument.AFTER,
            )
            if not reminder:
                break
            appointment = db.appointments.find_one({"_id": reminder["appointment_id"]})
            if not appointment or appointment["status"] not in ["PENDING", "CONFIRMED"]:
                db.reminders.update_one({"_id": reminder["_id"]}, {"$set": {"status": "CANCELLED"}})
                continue
            try:
                send_reminder_email.delay(
                    str(reminder["_id"]),
                    str(appointment["_id"]),
                    appointment["patient_email"],
                    "Upcoming appointment reminder",
                    (
                        f"Reminder: your appointment with {appointment['doctor_name']} is on "
                        f"{appointment['appointment_date']} at {appointment['start_time']}."
                    ),
                )
            except Exception:
                logger.exception(
                    "Failed to enqueue reminder %s; reverting to PENDING",
                    reminder["_id"],
                )
                db.reminders.update_one(
                    {"_id": reminder["_id"]},
                    {"$set": {"status": "PENDING"}, "$unset": {"processing_started_at": ""}},
                )
                break
            dispatched += 1
        return {"dispatched": dispatched}
    finally:
        client.close()
