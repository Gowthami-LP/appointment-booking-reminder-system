import logging
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from app.core.dependencies import require_roles
from app.tasks.report_tasks import REPORT_DIR, generate_appointments_csv

router = APIRouter(prefix="/reports", tags=["Reports"])
logger = logging.getLogger(__name__)


@router.post("/appointments", dependencies=[Depends(require_roles("admin"))])
async def request_appointments_report():
    try:
        task = generate_appointments_csv.delay()
    except Exception as exc:
        logger.exception("Failed to enqueue report generation task")
        raise HTTPException(503, "Background task queue unavailable") from exc
    return {"message": "Report generation started", "task_id": task.id}


@router.get("/appointments/{filename}", dependencies=[Depends(require_roles("admin"))])
async def download_appointments_report(filename: str):
    if "/" in filename or "\\" in filename or ".." in filename or not filename.endswith(".csv"):
        raise HTTPException(400, "Invalid report filename")
    report_root = REPORT_DIR.resolve()
    target = (report_root / Path(filename).name).resolve()
    if target.parent != report_root or not target.is_file():
        raise HTTPException(404, "Report file not found")
    return FileResponse(path=target, media_type="text/csv", filename=target.name)
