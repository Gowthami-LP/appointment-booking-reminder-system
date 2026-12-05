import logging

from celery.result import AsyncResult
from fastapi import APIRouter, Depends, HTTPException

from app.core.dependencies import get_current_user
from app.tasks.celery_app import celery_app

router = APIRouter(tags=["Background Tasks"])
logger = logging.getLogger(__name__)


@router.get("/tasks/{task_id}", dependencies=[Depends(get_current_user)])
async def task_status(task_id: str):
    try:
        result = AsyncResult(task_id, app=celery_app)
        state = result.state
        if state == "SUCCESS":
            value = result.result
        elif state == "FAILURE":
            value = str(result.result) if result.result else "Task failed"
        else:
            value = None
    except Exception as exc:
        logger.exception("Failed to fetch task status for %s", task_id)
        raise HTTPException(503, "Background task backend unavailable") from exc
    return {"task_id": task_id, "status": state, "result": value}
