from pymongo import AsyncMongoClient

from app.core.config import settings

_client: AsyncMongoClient | None = None


async def connect_to_mongo() -> None:
    global _client
    _client = AsyncMongoClient(settings.mongodb_url, tz_aware=True)
    await _client.admin.command("ping")
    await create_indexes()


async def close_mongo_connection() -> None:
    global _client
    if _client:
        await _client.close()
        _client = None


def get_database():
    if _client is None:
        raise RuntimeError("MongoDB is not connected")
    return _client[settings.database_name]


async def create_indexes() -> None:
    db = get_database()
    await db.users.create_index("email", unique=True)
    await db.doctors.create_index("email", unique=True)
    await db.doctors.create_index([("is_active", 1), ("specialization", 1)])
    await db.appointments.create_index(
        [("doctor_id", 1), ("start_at", 1)],
        unique=True,
        partialFilterExpression={"status": {"$in": ["PENDING", "CONFIRMED"]}},
        name="active_doctor_start_at_unique",
    )
    indexes = await db.appointments.list_indexes()
    async for index in indexes:
        if index["name"] == "doctor_id_1_start_at_1":
            await db.appointments.drop_index(index["name"])
    await db.appointments.create_index([("patient_id", 1), ("start_at", -1)])
    await db.reminders.create_index([("appointment_id", 1), ("reminder_type", 1)], unique=True)
    await db.reminders.create_index([("status", 1), ("scheduled_at", 1)])
    await db.availability.create_index([("doctor_id", 1), ("weekday", 1)], unique=True)
    await db.notifications.create_index([("recipient", 1), ("created_at", -1)])
