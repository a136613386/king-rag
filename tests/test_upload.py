from collections.abc import Generator
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select

from app.auth.models import Role, User
from app.auth.security import hash_password
from app.core.config import get_settings
from app.db.session import get_session_factory, reset_database_state
from app.documents.models import KnowledgeIndexJob, KnowledgeIndexJobStage
from app.documents.constants import JOB_STATUS_PENDING, STAGE_FILE_VALIDATE, STAGE_STORE_RAW_FILE
from app.kb.models import KnowledgeBase, KnowledgeDocument, KnowledgeDocumentVersion
from app.main import create_app


@pytest.fixture()
def upload_client(monkeypatch, tmp_path: Path) -> Generator[TestClient, None, None]:
    monkeypatch.setenv("LOAD_DOTENV", "false")
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("TOKEN_SECRET_KEY", "test-secret")
    monkeypatch.setenv("AUTO_CREATE_TABLES", "true")
    monkeypatch.setenv("INITIAL_ADMIN_USERNAME", "admin")
    monkeypatch.setenv("INITIAL_ADMIN_PASSWORD", "admin123456")
    monkeypatch.setenv("INITIAL_ADMIN_TENANT_ID", "tenant-a")
    monkeypatch.setenv("UPLOAD_ROOT", str(tmp_path / "uploads"))
    monkeypatch.setenv("MAX_UPLOAD_SIZE_MB", "1")
    get_settings.cache_clear()
    reset_database_state()

    with TestClient(create_app()) as client:
        yield client

    reset_database_state()
    get_settings.cache_clear()


def login(client: TestClient, tenant_id: str = "tenant-a", username: str = "admin", password: str = "admin123456") -> str:
    response = client.post(
        "/api/v1/auth/login",
        json={"tenant_id": tenant_id, "username": username, "password": password},
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]["access_token"]


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def seed_kb(
    *,
    tenant_id: str,
    created_by: int,
    code: str = "kb-upload",
    name: str = "Upload KB",
    kb_type: str = "DOCUMENT",
) -> int:
    with get_session_factory()() as db:
        kb = KnowledgeBase(
            tenant_id=tenant_id,
            name=name,
            code=code,
            business_domain="wealth",
            description="upload test kb",
            visibility_scope="TENANT",
            kb_type=kb_type,
            status="ENABLED",
            created_by=created_by,
            updated_by=created_by,
        )
        db.add(kb)
        db.commit()
        db.refresh(kb)
        return kb.id


def create_business_user(*, tenant_id: str, username: str, password: str) -> None:
    with get_session_factory()() as db:
        role = db.scalar(select(Role).where(Role.code == "business_user"))
        assert role is not None
        user = User(
            tenant_id=tenant_id,
            username=username,
            display_name=username,
            password_hash=hash_password(password),
            is_active=True,
            is_superuser=False,
            roles=[role],
        )
        db.add(user)
        db.commit()


def test_upload_success_creates_document_version_and_index_job(upload_client: TestClient, tmp_path: Path) -> None:
    admin_token = login(upload_client)
    me = upload_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=me["user"]["id"])

    files = {
        "file": ("policy.pdf", b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n", "application/pdf"),
    }
    data = {"kb_id": str(kb_id), "document_name": "Policy Handbook"}

    response = upload_client.post(
        "/api/v1/documents/upload",
        headers=auth_headers(admin_token),
        files=files,
        data=data,
    )

    assert response.status_code == 200, response.text
    payload = response.json()["data"]
    assert payload["status"] == JOB_STATUS_PENDING
    assert payload["current_stage"] == "PARSE_DOCUMENT"

    detail_response = upload_client.get(
        f"/api/v1/index-jobs/{payload['job_id']}",
        headers=auth_headers(admin_token),
    )
    assert detail_response.status_code == 200
    detail = detail_response.json()["data"]
    assert detail["document_name"] == "Policy Handbook"
    assert len(detail["stages"]) >= 2
    stage_names = {item["stage_name"]: item["status"] for item in detail["stages"]}
    assert stage_names[STAGE_FILE_VALIDATE] == "SUCCEEDED"
    assert stage_names[STAGE_STORE_RAW_FILE] == "SUCCEEDED"

    list_response = upload_client.get(
        f"/api/v1/index-jobs?kb_id={kb_id}",
        headers=auth_headers(admin_token),
    )
    assert list_response.status_code == 200
    assert len(list_response.json()["data"]) == 1

    with get_session_factory()() as db:
        version = db.get(KnowledgeDocumentVersion, payload["document_version_id"])
        job = db.scalar(select(KnowledgeIndexJob).where(KnowledgeIndexJob.job_id == payload["job_id"]))
        stages = list(
            db.scalars(
                select(KnowledgeIndexJobStage).where(KnowledgeIndexJobStage.job_id == job.id)
            )
        )
        assert version is not None
        assert version.status == "INDEXING"
        assert version.mime_type == "application/pdf"
        assert version.original_file_name == "policy.pdf"
        assert version.safe_file_name.endswith(".pdf")
        assert job is not None
        assert job.status == JOB_STATUS_PENDING
        assert len(stages) >= 2
        stored_file = Path(get_settings().upload_root) / version.storage_uri
        assert stored_file.exists()


def test_upload_rejects_oversized_file(upload_client: TestClient) -> None:
    admin_token = login(upload_client)
    me = upload_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=me["user"]["id"], code="kb-large")

    oversized_bytes = b"%PDF-1.4\n" + (b"a" * (1024 * 1024))
    response = upload_client.post(
        "/api/v1/documents/upload",
        headers=auth_headers(admin_token),
        files={"file": ("large.pdf", oversized_bytes, "application/pdf")},
        data={"kb_id": str(kb_id)},
    )

    assert response.status_code == 400
    assert response.json()["code"] == "FILE_TOO_LARGE"


def test_upload_rejects_unsupported_type(upload_client: TestClient) -> None:
    admin_token = login(upload_client)
    me = upload_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=me["user"]["id"], code="kb-invalid")

    response = upload_client.post(
        "/api/v1/documents/upload",
        headers=auth_headers(admin_token),
        files={"file": ("payload.exe", b"MZ\x00\x00", "application/octet-stream")},
        data={"kb_id": str(kb_id)},
    )

    assert response.status_code == 400
    assert response.json()["code"] == "UNSUPPORTED_FILE_TYPE"


def test_upload_requires_document_upload_permission(upload_client: TestClient) -> None:
    admin_token = login(upload_client)
    me = upload_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=me["user"]["id"], code="kb-perm")
    create_business_user(tenant_id="tenant-a", username="viewer", password="viewer123456")
    viewer_token = login(upload_client, username="viewer", password="viewer123456")

    response = upload_client.post(
        "/api/v1/documents/upload",
        headers=auth_headers(viewer_token),
        files={"file": ("policy.pdf", b"%PDF-1.4\nbody", "application/pdf")},
        data={"kb_id": str(kb_id)},
    )

    assert response.status_code == 403


def test_upload_content_type_defaults_from_faq_kb(upload_client: TestClient) -> None:
    admin_token = login(upload_client)
    me = upload_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=me["user"]["id"], code="kb-faq-upload", kb_type="FAQ")

    response = upload_client.post(
        "/api/v1/documents/upload",
        headers=auth_headers(admin_token),
        files={"file": ("faq.md", b"# FAQ\nQ: How to open account?\nA: Provide KYC.", "text/markdown")},
        data={"kb_id": str(kb_id), "content_type": "AUTO"},
    )

    assert response.status_code == 200, response.text
    payload = response.json()["data"]
    assert payload["content_type"] == "FAQ_DOCUMENT"
    assert payload["parse_profile"] == "FAQ_DOCUMENT"

    with get_session_factory()() as db:
        version = db.get(KnowledgeDocumentVersion, payload["document_version_id"])
        assert version is not None
        document = db.get(KnowledgeDocument, version.document_id)
        assert document is not None
        assert document.content_type == "FAQ_DOCUMENT"
        assert version.parse_profile == "FAQ_DOCUMENT"


def test_upload_rejects_normal_document_for_faq_kb(upload_client: TestClient) -> None:
    admin_token = login(upload_client)
    me = upload_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=me["user"]["id"], code="kb-faq-conflict", kb_type="FAQ")

    response = upload_client.post(
        "/api/v1/documents/upload",
        headers=auth_headers(admin_token),
        files={"file": ("policy.md", b"# Policy\nBody text.", "text/markdown")},
        data={"kb_id": str(kb_id), "content_type": "NORMAL_DOCUMENT"},
    )

    assert response.status_code == 400
    assert response.json()["code"] == "CONTENT_TYPE_KB_TYPE_CONFLICT"


def test_upload_allows_faq_document_for_mixed_kb(upload_client: TestClient) -> None:
    admin_token = login(upload_client)
    me = upload_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=me["user"]["id"], code="kb-mixed", kb_type="MIXED")

    response = upload_client.post(
        "/api/v1/documents/upload",
        headers=auth_headers(admin_token),
        files={"file": ("faq.md", b"# FAQ\nQ: Question?\nA: Answer.", "text/markdown")},
        data={"kb_id": str(kb_id), "content_type": "FAQ_DOCUMENT"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["data"]["content_type"] == "FAQ_DOCUMENT"
