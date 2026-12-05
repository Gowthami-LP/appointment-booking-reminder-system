from pymongo import MongoClient

from app.core.config import settings


def get_sync_client_and_database():
    client = MongoClient(settings.mongodb_url, serverSelectionTimeoutMS=5000, tz_aware=True)
    return client, client[settings.database_name]
