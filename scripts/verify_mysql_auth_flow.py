from __future__ import annotations

from datetime import datetime
from pathlib import Path
import sys

from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

from app.core.config import get_settings
from app.db.session import reset_database_state
from app.main import create_app


def assert_success(response, label: str) -> dict:
    if response.status_code >= 400:
        raise AssertionError(f"{label} failed: {response.status_code} {response.text}")
    payload = response.json()
    if payload["code"] != "0":
        raise AssertionError(f"{label} failed: {payload}")
    return payload["data"]


def main() -> None:
    settings = get_settings()
    reset_database_state()

    username = f"biz_{datetime.now().strftime('%Y%m%d%H%M%S')}"
    password = "biz123456"

    with TestClient(create_app()) as client:
        admin_login = assert_success(
            client.post(
                "/api/v1/auth/login",
                json={
                    "tenant_id": settings.initial_admin_tenant_id,
                    "username": settings.initial_admin_username,
                    "password": settings.initial_admin_password,
                },
            ),
            "admin login",
        )
        admin_token = admin_login["access_token"]
        print(f"admin login ok: {admin_login['user']['username']}")

        admin_me = assert_success(
            client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {admin_token}"}),
            "admin me",
        )
        print(
            "admin context ok: "
            f"tenant={admin_me['tenant_id']}, permissions={len(admin_me['permission_codes'])}"
        )

        created_user = assert_success(
            client.post(
                "/api/v1/auth/users",
                headers={"Authorization": f"Bearer {admin_token}"},
                json={
                    "tenant_id": settings.initial_admin_tenant_id,
                    "username": username,
                    "password": password,
                    "display_name": "业务测试用户",
                    "role_codes": ["business_user"],
                    "is_active": True,
                },
            ),
            "create business user",
        )
        print(f"business user created: id={created_user['id']}, username={created_user['username']}")

        user_login = assert_success(
            client.post(
                "/api/v1/auth/login",
                json={
                    "tenant_id": settings.initial_admin_tenant_id,
                    "username": username,
                    "password": password,
                },
            ),
            "business user login",
        )
        user_token = user_login["access_token"]
        print(f"business user login ok: {user_login['user']['username']}")

        user_me = assert_success(
            client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {user_token}"}),
            "business user me",
        )
        print(
            "business user context ok: "
            f"tenant={user_me['tenant_id']}, permissions={user_me['permission_codes']}"
        )

        denied = client.get(
            "/api/v1/auth/users",
            headers={"Authorization": f"Bearer {user_token}"},
        )
        if denied.status_code != 403:
            raise AssertionError(f"permission denied check failed: {denied.status_code} {denied.text}")
        print("permission denied check ok: business_user cannot access /api/v1/auth/users")

    print("mysql auth flow verified")


if __name__ == "__main__":
    main()
