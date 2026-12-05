import json
import logging
import re

from redis.asyncio import Redis

from app.core.config import settings
from app.database.mongodb import get_database

logger = logging.getLogger(__name__)
redis_client = Redis.from_url(settings.redis_url, decode_responses=True)
CACHE_TTL_SECONDS = 60


async def close_redis_connection() -> None:
    await redis_client.aclose()


async def ping_redis() -> bool:
    return bool(await redis_client.ping())


async def get_cached_doctors(specialization: str | None = None):
    cleaned_spec = specialization.strip() if specialization else ""
    key = f"doctors:{cleaned_spec.lower() or 'all'}"
    try:
        cached = await redis_client.get(key)
        if cached:
            return json.loads(cached)
    except Exception as exc:
        logger.warning("Redis cache read failed for key %s: %s", key, exc)

    query: dict = {"is_active": True}
    if cleaned_spec:
        query["specialization"] = {"$regex": re.escape(cleaned_spec), "$options": "i"}
    doctors = []
    async for doc in get_database().doctors.find(query):
        doc["id"] = str(doc.pop("_id"))
        doctors.append(doc)
    try:
        await redis_client.setex(key, CACHE_TTL_SECONDS, json.dumps(doctors, default=str))
    except Exception as exc:
        logger.warning("Redis cache write failed for key %s: %s", key, exc)
    return doctors


async def invalidate_doctor_cache():
    try:
        keys = [key async for key in redis_client.scan_iter("doctors:*")]
        if keys:
            await redis_client.delete(*keys)
    except Exception as exc:
        logger.warning("Redis cache invalidation failed: %s", exc)
