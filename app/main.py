import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.logging_config import configure_logging
from app.database.mongodb import close_mongo_connection, connect_to_mongo, get_database
from app.routes import appointments, auth, availability, doctors, notifications, reports, tasks
from app.services.cache_service import close_redis_connection, ping_redis

configure_logging()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    await connect_to_mongo()
    logger.info("Application startup complete")
    yield
    await close_redis_connection()
    await close_mongo_connection()
    logger.info("Application shutdown complete")


app = FastAPI(title=settings.app_name, version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def unexpected_exception_handler(request: Request, exc: Exception):
    logger.error(
        "Unhandled error on %s",
        request.url.path,
        exc_info=(type(exc), exc, exc.__traceback__),
    )
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


@app.get("/health", tags=["Health"])
async def health():
    return {"status": "healthy", "application": settings.app_name}


@app.get("/health/ready", tags=["Health"])
async def readiness():
    checks = {"mongodb": "down", "redis": "down"}
    try:
        await get_database().command("ping")
        checks["mongodb"] = "up"
    except Exception as exc:
        logger.warning("MongoDB readiness check failed: %s", exc)
    try:
        if await ping_redis():
            checks["redis"] = "up"
    except Exception as exc:
        logger.warning("Redis readiness check failed: %s", exc)

    ready = checks["mongodb"] == "up" and checks["redis"] == "up"
    status_code = 200 if ready else 503
    return JSONResponse(
        status_code=status_code,
        content={"status": "ready" if ready else "degraded", "checks": checks},
    )


app.include_router(auth.router, prefix="/api/v1")
app.include_router(doctors.router, prefix="/api/v1")
app.include_router(availability.router, prefix="/api/v1")
app.include_router(appointments.router, prefix="/api/v1")
app.include_router(notifications.router, prefix="/api/v1")
app.include_router(tasks.router, prefix="/api/v1")
app.include_router(reports.router, prefix="/api/v1")
