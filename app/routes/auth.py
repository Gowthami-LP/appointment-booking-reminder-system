from datetime import datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from pymongo.errors import DuplicateKeyError

from app.core.dependencies import get_current_user
from app.core.security import create_access_token, hash_password, verify_password
from app.database.mongodb import get_database
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse

router = APIRouter(prefix="/auth", tags=["Authentication"])


async def authenticate_user(email: str, password: str):
    user = await get_database().users.find_one({"email": email.strip().lower()})
    if not user or not verify_password(password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if not user.get("is_active", False):
        raise HTTPException(status_code=403, detail="Account is inactive")
    return user


@router.post("/register", status_code=status.HTTP_201_CREATED)
async def register(payload: RegisterRequest):
    db = get_database()
    normalized_email = payload.email.strip().lower()
    if await db.users.find_one({"email": normalized_email}):
        raise HTTPException(status_code=409, detail="Email already registered")
    user = {
        "_id": uuid4().hex,
        "name": payload.name,
        "email": normalized_email,
        "password_hash": hash_password(payload.password),
        "phone": payload.phone,
        "role": payload.role,
        "is_active": True,
        "created_at": datetime.now(timezone.utc),
    }
    try:
        await db.users.insert_one(user)
    except DuplicateKeyError as exc:
        raise HTTPException(status_code=409, detail="Email already registered") from exc
    return {"id": user["_id"], "name": user["name"], "email": user["email"], "role": user["role"]}


@router.post("/login", response_model=TokenResponse)
async def login(payload: LoginRequest):
    user = await authenticate_user(payload.email, payload.password)
    return TokenResponse(access_token=create_access_token(str(user["_id"]), user["role"]))


@router.post("/token", response_model=TokenResponse)
async def issue_access_token(form: OAuth2PasswordRequestForm = Depends()):
    user = await authenticate_user(form.username, form.password)
    return TokenResponse(access_token=create_access_token(str(user["_id"]), user["role"]))


@router.get("/me")
async def me(user=Depends(get_current_user)):
    return user
