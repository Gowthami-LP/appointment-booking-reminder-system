from celery import Celery
from celery.schedules import crontab

from app.core.config import settings

celery_app = Celery(
    "appointment_system",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["app.tasks.email_tasks", "app.tasks.reminder_tasks", "app.tasks.report_tasks"],
)

celery_app.conf.update(
    task_track_started=True,
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone=settings.app_timezone,
    enable_utc=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    beat_schedule={
        "dispatch-due-appointment-reminders-every-minute": {
            "task": "app.tasks.reminder_tasks.dispatch_due_reminders",
            "schedule": crontab(minute="*"),
        }
    },
)
