from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.core.security import hash_password
from fastapi.testclient import TestClient


def test_swagger_oauth_token_accepts_email_as_username():
    user = {
        "_id": "user-1",
        "email": "patient@example.com",
        "password_hash": hash_password("CorrectPass123!"),
        "role": "patient",
        "is_active": True,
    }
    database = SimpleNamespace(users=SimpleNamespace(find_one=AsyncMock(return_value=user)))

    from app.main import app

    with (
        patch("app.main.connect_to_mongo", new_callable=AsyncMock),
        patch("app.main.close_mongo_connection", new_callable=AsyncMock),
        patch("app.routes.auth.get_database", return_value=database),
        TestClient(app) as client,
    ):
        oauth_response = client.post(
            "/api/v1/auth/token",
            data={"username": "PATIENT@example.com", "password": "CorrectPass123!"},
        )
        json_response = client.post(
            "/api/v1/auth/login",
            json={"email": "PATIENT@example.com", "password": "CorrectPass123!"},
        )

    assert oauth_response.status_code == 200
    assert oauth_response.json()["token_type"] == "bearer"
    assert oauth_response.json()["access_token"]
    assert json_response.status_code == 200
    assert json_response.json()["access_token"]
    assert database.users.find_one.await_count == 2
    database.users.find_one.assert_any_await({"email": "patient@example.com"})
