from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import jwt
import pytest
from app.core.config import settings
from app.core.security import create_access_token, decode_access_token, verify_password
from app.schemas.auth import RegisterRequest
from fastapi.testclient import TestClient
from pydantic import ValidationError


def test_access_token_round_trips():
    token = create_access_token("user-1", "patient")

    assert decode_access_token(token)["sub"] == "user-1"
    assert decode_access_token(token)["role"] == "patient"


def test_invalid_access_token_is_rejected():
    with pytest.raises(ValueError, match="Invalid or expired"):
        decode_access_token("not-a-valid-token")


def test_verify_password_handles_corrupt_hash_cleanly():
    assert verify_password("StrongPass123!", "not-a-bcrypt-hash") is False


def test_register_rejects_password_over_72_utf8_bytes():
    with pytest.raises(ValidationError, match="72 UTF-8 bytes"):
        RegisterRequest(
            name="Alice",
            email="alice@example.com",
            password="é" * 40,  # 40 chars, 80 UTF-8 bytes
            phone="9876543210",
        )


def test_register_rejects_blank_name_or_phone():
    with pytest.raises(ValidationError):
        RegisterRequest(
            name="   ",
            email="alice@example.com",
            password="StrongPass123!",
            phone="9876543210",
        )


def test_token_missing_sub_returns_401():
    from app.main import app

    token = jwt.encode(
        {"role": "patient", "exp": datetime.now(timezone.utc) + timedelta(minutes=5)},
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    with (
        patch("app.main.connect_to_mongo", new_callable=AsyncMock),
        patch("app.main.close_mongo_connection", new_callable=AsyncMock),
        TestClient(app) as client,
    ):
        response = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401
