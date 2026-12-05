from datetime import datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pymongo.errors import DuplicateKeyError

from app.core.dependencies import require_roles
from app.database.mongodb import get_database
from app.schemas.doctor import DoctorCreate, DoctorUpdate
from app.services.cache_service import get_cached_doctors, invalidate_doctor_cache

router = APIRouter(prefix="/doctors", tags=["Doctors"])


@router.post(
    "", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_roles("admin"))]
)
async def create_doctor(payload: DoctorCreate):
    db = get_database()
    normalized_email = payload.email.strip().lower()
    if await db.doctors.find_one({"email": normalized_email}):
        raise HTTPException(409, "Doctor email already exists")
    doc = payload.model_dump()
    doc["_id"] = uuid4().hex
    doc.update(
        {
            "email": normalized_email,
            "is_active": True,
            "created_at": datetime.now(timezone.utc),
        }
    )
    try:
        await db.doctors.insert_one(doc)
    except DuplicateKeyError as exc:
        raise HTTPException(409, "Doctor email already exists") from exc
    await invalidate_doctor_cache()
    doc["id"] = str(doc.pop("_id"))
    return doc


@router.get("")
async def list_doctors(specialization: str | None = Query(default=None)):
    return await get_cached_doctors(specialization)


@router.get("/{doctor_id}")
async def get_doctor(doctor_id: str):
    doctor = await get_database().doctors.find_one({"_id": doctor_id})
    if not doctor:
        raise HTTPException(404, "Doctor not found")
    doctor["id"] = str(doctor.pop("_id"))
    return doctor


@router.patch("/{doctor_id}", dependencies=[Depends(require_roles("admin"))])
async def update_doctor(doctor_id: str, payload: DoctorUpdate):
    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(400, "No fields supplied")
    result = await get_database().doctors.update_one({"_id": doctor_id}, {"$set": updates})
    if result.matched_count == 0:
        raise HTTPException(404, "Doctor not found")
    await invalidate_doctor_cache()
    return {"message": "Doctor updated"}


@router.delete("/{doctor_id}", dependencies=[Depends(require_roles("admin"))])
async def deactivate_doctor(doctor_id: str):
    result = await get_database().doctors.update_one(
        {"_id": doctor_id}, {"$set": {"is_active": False}}
    )
    if result.matched_count == 0:
        raise HTTPException(404, "Doctor not found")
    await invalidate_doctor_cache()
    return {"message": "Doctor deactivated"}
