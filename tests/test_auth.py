from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.db.session import reset_database_state
from app.main import create_app


@pytest.fixture()
def auth_client(monkeypatch) -> Generator[TestClient, None, None]:
    monkeypatch.setenv("LOAD_DOTENV", "false")
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("TOKEN_SECRET_KEY", "test-secret")
    monkeypatch.setenv("AUTO_CREATE_TABLES", "true")
    monkeypatch.setenv("INITIAL_ADMIN_USERNAME", "admin")
    monkeypatch.setenv("INITIAL_ADMIN_PASSWORD", "admin123456")
    monkeypatch.setenv("INITIAL_ADMIN_TENANT_ID", "tenant-a")
    get_settings.cache_clear()
    reset_database_state()

    with TestClient(create_app()) as client:
        yield client

    reset_database_state()
    get_settings.cache_clear()


def login(client: TestClient, username: str = "admin", password: str = "admin123456") -> str:
    response = client.post(
        "/api/v1/auth/login",
        json={"tenant_id": "tenant-a", "username": username, "password": password},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["code"] == "0"
    return payload["data"]["access_token"]


def test_login_success_returns_user_roles_permissions(auth_client: TestClient) -> None:
    token = login(auth_client)

    response = auth_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["tenant_id"] == "tenant-a"
    assert data["user"]["username"] == "admin"
    assert "system_admin" in data["role_codes"]
    assert "user:manage" in data["permission_codes"]


def test_login_failure_rejects_invalid_password(auth_client: TestClient) -> None:
    response = auth_client.post(
        "/api/v1/auth/login",
        json={"tenant_id": "tenant-a", "username": "admin", "password": "wrong-password"},
    )

    assert response.status_code == 401
    assert response.json()["code"] == "401"


def test_protected_endpoint_requires_token(auth_client: TestClient) -> None:
    response = auth_client.get("/api/v1/auth/me")

    assert response.status_code == 401
    assert response.json()["code"] == "401"


def test_permission_denied_for_business_user(auth_client: TestClient) -> None:
    admin_token = login(auth_client)
    create_response = auth_client.post(
        "/api/v1/auth/users",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "tenant_id": "tenant-a",
            "username": "viewer",
            "password": "viewer123",
            "display_name": "Viewer",
            "role_codes": ["business_user"],
            "is_active": True,
        },
    )
    assert create_response.status_code == 200

    viewer_token = login(auth_client, "viewer", "viewer123")
    response = auth_client.get(
        "/api/v1/auth/users",
        headers={"Authorization": f"Bearer {viewer_token}"},
    )

    assert response.status_code == 403
    assert response.json()["code"] == "403"


def test_logout_revokes_token(auth_client: TestClient) -> None:
    token = login(auth_client)

    logout_response = auth_client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert logout_response.status_code == 200

    response = auth_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
