import logging
import smtplib
from datetime import datetime, timezone
from email.message import EmailMessage

from bson import ObjectId
from celery.exceptions import Retry

from app.core.config import settings
from app.tasks.celery_app import celery_app

logger = logging.getLogger(__name__)


def _id_filter(raw_id: str) -> dict:
    if ObjectId.is_valid(raw_id):
        return {"_id": {"$in": [raw_id, ObjectId(raw_id)]}}
    return {"_id": raw_id}


def _deliver_email(recipient: str, subject: str, body: str) -> str:
    if not settings.smtp_host or not settings.smtp_from_email:
        logger.info(
            "SMTP not configured; simulated email to %s | %s | %s",
            recipient,
            subject,
            body,
        )
        return "SIMULATED"
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = settings.smtp_from_email
    message["To"] = recipient
    message.set_content(body)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as server:
        server.starttls()
        if settings.smtp_username:
            server.login(settings.smtp_username, settings.smtp_password)
        server.send_message(message)
    return "SENT"


def _record_notification(
    db,
    recipient: str,
    notification_type: str,
    status: str,
    appointment_id: str | None = None,
) -> None:
    doc = {
        "recipient": recipient,
        "notification_type": notification_type,
        "status": status,
        "created_at": datetime.now(timezone.utc),
    }
    if appointment_id:
        doc["appointment_id"] = appointment_id
    db.notifications.insert_one(doc)


@celery_app.task(
    bind=True, max_retries=3, default_retry_delay=30, name="app.tasks.email_tasks.send_email_task"
)
def send_email_task(
    self,
    recipient: str,
    subject: str,
    body: str,
    appointment_id: str | None = None,
    notification_type: str = "APPOINTMENT_CONFIRMATION",
):
    from app.database.sync_mongodb import get_sync_client_and_database

    try:
        delivery_status = _deliver_email(recipient, subject, body)
    except Exception as exc:
        logger.exception("Email send failed for %s", recipient)
        raise self.retry(exc=exc, countdown=30 * (self.request.retries + 1)) from exc

    client, db = get_sync_client_and_database()
    try:
        _record_notification(
            db,
            recipient=recipient,
            notification_type=notification_type,
            status=delivery_status,
            appointment_id=appointment_id,
        )
    except Exception:
        logger.exception("Failed to persist notification history for %s", recipient)
    finally:
        client.close()
    return {"recipient": recipient, "status": delivery_status}


@celery_app.task(
    bind=True,
    max_retries=3,
    default_retry_delay=30,
    name="app.tasks.email_tasks.send_reminder_email",
)
def send_reminder_email(
    self, reminder_id: str, appointment_id: str, recipient: str, subject: str, body: str
):
    from app.database.sync_mongodb import get_sync_client_and_database

    client, db = get_sync_client_and_database()
    reminder_query = _id_filter(reminder_id)
    try:
        reminder = db.reminders.find_one(reminder_query)
        if not reminder or reminder.get("status") in ["SENT", "CANCELLED"]:
            return {"status": "SKIPPED", "reason": "reminder_already_handled"}

        appointment = db.appointments.find_one({"_id": appointment_id})
        if not appointment or appointment.get("status") not in ["PENDING", "CONFIRMED"]:
            db.reminders.update_one(reminder_query, {"$set": {"status": "CANCELLED"}})
            return {"status": "SKIPPED", "reason": "appointment_inactive"}

        delivery_status = _deliver_email(recipient, subject, body)
        db.reminders.update_one(
            reminder_query,
            {"$set": {"status": "SENT", "sent_at": datetime.now(timezone.utc)}},
        )
        _record_notification(
            db,
            recipient=recipient,
            notification_type="APPOINTMENT_REMINDER",
            status=delivery_status,
            appointment_id=appointment_id,
        )
        return {"status": delivery_status, "recipient": recipient}
    except Retry:
        raise
    except Exception as exc:
        logger.exception("Reminder email send failed for %s", recipient)
        if self.request.retries < self.max_retries:
            raise self.retry(exc=exc, countdown=30 * (self.request.retries + 1)) from exc
        db.reminders.update_one(reminder_query, {"$set": {"status": "PENDING"}})
        raise
    finally:
        client.close()
