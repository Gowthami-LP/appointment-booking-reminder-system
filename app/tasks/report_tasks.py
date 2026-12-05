import csv
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from app.tasks.celery_app import celery_app

REPORT_DIR = Path("reports")
REPORT_DIR.mkdir(exist_ok=True)


def _sanitize_csv_cell(value: str) -> str:
    if value and value[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{value}"
    return value


@celery_app.task(bind=True, name="app.tasks.report_tasks.generate_appointments_csv")
def generate_appointments_csv(self):
    from app.database.sync_mongodb import get_sync_client_and_database

    client, db = get_sync_client_and_database()
    REPORT_DIR.mkdir(exist_ok=True)
    suffix = (self.request.id or uuid4().hex)[:8]
    filename = f"appointments-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}-{suffix}.csv"
    path = REPORT_DIR / filename
    try:
        with path.open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(
                file,
                fieldnames=[
                    "appointment_id",
                    "patient_email",
                    "doctor_name",
                    "appointment_date",
                    "start_time",
                    "status",
                ],
            )
            writer.writeheader()
            for item in db.appointments.find({}).sort("start_at", 1):
                writer.writerow(
                    {
                        "appointment_id": _sanitize_csv_cell(str(item["_id"])),
                        "patient_email": _sanitize_csv_cell(str(item.get("patient_email", ""))),
                        "doctor_name": _sanitize_csv_cell(str(item.get("doctor_name", ""))),
                        "appointment_date": _sanitize_csv_cell(
                            str(item.get("appointment_date", ""))
                        ),
                        "start_time": _sanitize_csv_cell(str(item.get("start_time", ""))),
                        "status": _sanitize_csv_cell(str(item.get("status", ""))),
                    }
                )
        return {"status": "SUCCESS", "file_path": str(path), "filename": filename}
    finally:
        client.close()
