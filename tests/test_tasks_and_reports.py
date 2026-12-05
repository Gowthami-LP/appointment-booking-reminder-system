from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from app.core.dependencies import get_current_user
from app.tasks.email_tasks import send_reminder_email
from app.tasks.reminder_tasks import dispatch_due_reminders
from app.tasks.report_tasks import _sanitize_csv_cell
from bson import ObjectId
from fastapi.testclient import TestClient


def test_send_reminder_email_handles_objectid_and_updates_sent():
    oid = ObjectId()
    fake_db = SimpleNamespace(
        reminders=SimpleNamespace(
            find_one=MagicMock(return_value={"_id": oid, "status": "PROCESSING"}),
            update_one=MagicMock(),
        ),
        appointments=SimpleNamespace(
            find_one=MagicMock(return_value={"_id": "appt-1", "status": "CONFIRMED"})
        ),
        notifications=SimpleNamespace(insert_one=MagicMock()),
    )
    fake_client = MagicMock()

    with patch(
        "app.database.sync_mongodb.get_sync_client_and_database",
        return_value=(fake_client, fake_db),
    ):
        result = send_reminder_email.run(
            str(oid),
            "appt-1",
            "patient@example.com",
            "Reminder",
            "Body",
        )

    assert result == {"status": "SIMULATED", "recipient": "patient@example.com"}
    query_arg = fake_db.reminders.update_one.call_args[0][0]
    assert oid in query_arg["_id"]["$in"]
    assert str(oid) in query_arg["_id"]["$in"]
    fake_db.notifications.insert_one.assert_called_once()
    fake_client.close.assert_called_once()


def test_send_reminder_email_skips_cancelled_appointment():
    oid = ObjectId()
    fake_db = SimpleNamespace(
        reminders=SimpleNamespace(
            find_one=MagicMock(return_value={"_id": oid, "status": "PROCESSING"}),
            update_one=MagicMock(),
        ),
        appointments=SimpleNamespace(
            find_one=MagicMock(return_value={"_id": "appt-1", "status": "CANCELLED"})
        ),
        notifications=SimpleNamespace(insert_one=MagicMock()),
    )
    fake_client = MagicMock()

    with patch(
        "app.database.sync_mongodb.get_sync_client_and_database",
        return_value=(fake_client, fake_db),
    ):
        result = send_reminder_email.run(
            str(oid),
            "appt-1",
            "patient@example.com",
            "Reminder",
            "Body",
        )

    assert result == {"status": "SKIPPED", "reason": "appointment_inactive"}
    fake_db.notifications.insert_one.assert_not_called()


def test_dispatch_due_reminders_recovers_stale_and_handles_enqueue_failure():
    reminder_doc = {"_id": "rem-1", "appointment_id": "appt-1"}
    fake_db = SimpleNamespace(
        reminders=SimpleNamespace(
            update_many=MagicMock(),
            find_one_and_update=MagicMock(side_effect=[reminder_doc, None]),
            update_one=MagicMock(),
        ),
        appointments=SimpleNamespace(
            find_one=MagicMock(
                return_value={
                    "_id": "appt-1",
                    "status": "CONFIRMED",
                    "patient_email": "p@example.com",
                    "doctor_name": "Dr. Priya",
                    "appointment_date": "2026-12-10",
                    "start_time": "10:00",
                }
            )
        ),
    )
    fake_client = MagicMock()

    with (
        patch(
            "app.database.sync_mongodb.get_sync_client_and_database",
            return_value=(fake_client, fake_db),
        ),
        patch(
            "app.tasks.reminder_tasks.send_reminder_email.delay",
            side_effect=RuntimeError("redis down"),
        ),
    ):
        result = dispatch_due_reminders()

    assert result == {"dispatched": 0}
    fake_db.reminders.update_many.assert_called_once()
    fake_db.reminders.update_one.assert_called_once_with(
        {"_id": "rem-1"},
        {"$set": {"status": "PENDING"}, "$unset": {"processing_started_at": ""}},
    )
    fake_client.close.assert_called_once()


def test_report_download_rejects_path_traversal():
    from app.main import app

    app.dependency_overrides[get_current_user] = lambda: {
        "id": "admin-1",
        "role": "admin",
        "email": "admin@example.com",
    }
    try:
        with (
            patch("app.main.connect_to_mongo", new_callable=AsyncMock),
            patch("app.main.close_mongo_connection", new_callable=AsyncMock),
            TestClient(app) as client,
        ):
            bad_ext = client.get("/api/v1/reports/appointments/secret.txt")
            traversal = client.get("/api/v1/reports/appointments/..evil.csv")
    finally:
        app.dependency_overrides.clear()

    assert bad_ext.status_code == 400
    assert traversal.status_code == 400


def test_csv_cell_sanitization_neutralizes_formulas():
    assert _sanitize_csv_cell("=CMD()") == "'=CMD()"
    assert _sanitize_csv_cell("+1+1") == "'+1+1"
    assert _sanitize_csv_cell("normal@example.com") == "normal@example.com"

