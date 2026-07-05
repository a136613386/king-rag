from collections.abc import Generator
from datetime import datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.db.session import get_session_factory, reset_database_state
from app.documents.constants import (
    INDEX_JOB_STAGES,
    JOB_STATUS_DEAD_LETTER,
    JOB_STATUS_FAILED,
    JOB_STATUS_PENDING,
    JOB_STATUS_RUNNING,
    JOB_STATUS_SUCCEEDED,
    STAGE_PARSE_DOCUMENT,
    STAGE_STATUS_FAILED,
    STAGE_STATUS_SUCCEEDED,
)
from app.documents.indexing import StageExecutionError, claim_next_index_job, run_next_index_job
from app.documents.models import KnowledgeIndexJob, KnowledgeIndexJobStage
from app.kb.models import KnowledgeBase, KnowledgeDocumentVersion
from app.main import create_app


@pytest.fixture()
def worker_client(monkeypatch, tmp_path: Path) -> Generator[TestClient, None, None]:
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


def seed_kb(*, tenant_id: str, created_by: int, code: str = "kb-worker", name: str = "Worker KB") -> int:
    with get_session_factory()() as db:
        kb = KnowledgeBase(
            tenant_id=tenant_id,
            name=name,
            code=code,
            business_domain="wealth",
            description="worker test kb",
            visibility_scope="TENANT",
            status="ENABLED",
            created_by=created_by,
            updated_by=created_by,
        )
        db.add(kb)
        db.commit()
        db.refresh(kb)
        return kb.id


def create_upload_job(client: TestClient, kb_id: int, token: str) -> dict[str, object]:
    response = client.post(
        "/api/v1/documents/upload",
        headers=auth_headers(token),
        files={"file": ("policy.pdf", b"%PDF-1.4\nbody", "application/pdf")},
        data={"kb_id": str(kb_id), "document_name": "Policy Handbook"},
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def success_handlers() -> dict[str, object]:
    return {
        stage_name: (lambda _db, _job, _version, stage=stage_name: {"stage": stage, "implemented": True})
        for stage_name in INDEX_JOB_STAGES
        if stage_name != STAGE_PARSE_DOCUMENT
    } | {
        STAGE_PARSE_DOCUMENT: lambda _db, _job, _version: {"stage": STAGE_PARSE_DOCUMENT, "implemented": True}
    }


def test_claim_next_index_job_sets_lock_and_running_status(worker_client: TestClient) -> None:
    admin_token = login(worker_client)
    me = worker_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=me["user"]["id"])
    payload = create_upload_job(worker_client, kb_id, admin_token)

    fixed_now = datetime(2026, 6, 23, 12, 0, 0)
    with get_session_factory()() as db:
        job = claim_next_index_job(db, worker_id="worker-a", now=fixed_now, lock_seconds=90)
        assert job is not None
        assert job.job_id == payload["job_id"]
        assert job.status == JOB_STATUS_RUNNING
        assert job.current_stage == STAGE_PARSE_DOCUMENT
        assert job.locked_by == "worker-a"
        assert job.heartbeat_at == fixed_now
        assert job.locked_until == fixed_now + timedelta(seconds=90)


def test_run_next_index_job_completes_state_machine(worker_client: TestClient) -> None:
    admin_token = login(worker_client)
    me = worker_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=me["user"]["id"], code="kb-worker-success")
    payload = create_upload_job(worker_client, kb_id, admin_token)

    fixed_now = datetime(2026, 6, 23, 12, 5, 0)
    with get_session_factory()() as db:
        result = run_next_index_job(
            db,
            worker_id="worker-success",
            stage_handlers=success_handlers(),
            now=fixed_now,
        )
        assert result is not None
        assert result.job_id == payload["job_id"]
        assert result.status == JOB_STATUS_SUCCEEDED

    with get_session_factory()() as db:
        job = db.scalar(select(KnowledgeIndexJob).where(KnowledgeIndexJob.job_id == payload["job_id"]))
        version = db.get(KnowledgeDocumentVersion, payload["document_version_id"])
        stages = list(
            db.scalars(
                select(KnowledgeIndexJobStage).where(KnowledgeIndexJobStage.job_id == job.id)
            )
        )
        assert job is not None
        assert version is not None
        assert job.status == JOB_STATUS_SUCCEEDED
        assert job.locked_by == ""
        assert version.last_job_id == job.id
        assert all(stage.status == STAGE_STATUS_SUCCEEDED for stage in stages)


def test_run_next_index_job_sets_retry_and_backoff_on_failure(worker_client: TestClient) -> None:
    admin_token = login(worker_client)
    me = worker_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=me["user"]["id"], code="kb-worker-fail")
    payload = create_upload_job(worker_client, kb_id, admin_token)

    fixed_now = datetime(2026, 6, 23, 12, 10, 0)
    with get_session_factory()() as db:
        result = run_next_index_job(
            db,
            worker_id="worker-fail",
            stage_handlers={
                STAGE_PARSE_DOCUMENT: lambda _db, _job, _version: (_ for _ in ()).throw(
                    StageExecutionError("PARSE_FAILED", "parse failed")
                )
            },
            now=fixed_now,
        )
        assert result is not None
        assert result.status == JOB_STATUS_FAILED
        assert result.error_code == "PARSE_FAILED"

    with get_session_factory()() as db:
        job = db.scalar(select(KnowledgeIndexJob).where(KnowledgeIndexJob.job_id == payload["job_id"]))
        stage = db.scalar(
            select(KnowledgeIndexJobStage).where(
                KnowledgeIndexJobStage.job_id == job.id,
                KnowledgeIndexJobStage.stage_name == STAGE_PARSE_DOCUMENT,
            )
        )
        assert job is not None
        assert stage is not None
        assert job.status == JOB_STATUS_FAILED
        assert job.retry_count == 1
        assert job.next_run_at == fixed_now + timedelta(seconds=30)
        assert job.locked_by == ""
        assert stage.status == STAGE_STATUS_FAILED
        assert stage.retry_count == 1


def test_expired_running_job_can_be_taken_over(worker_client: TestClient) -> None:
    admin_token = login(worker_client)
    me = worker_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=me["user"]["id"], code="kb-worker-takeover")
    payload = create_upload_job(worker_client, kb_id, admin_token)

    t0 = datetime(2026, 6, 23, 12, 20, 0)
    with get_session_factory()() as db:
        first = claim_next_index_job(db, worker_id="worker-a", now=t0, lock_seconds=30)
        assert first is not None

    t1 = t0 + timedelta(seconds=31)
    with get_session_factory()() as db:
        second = claim_next_index_job(db, worker_id="worker-b", now=t1, lock_seconds=30)
        assert second is not None
        assert second.job_id == payload["job_id"]
        assert second.locked_by == "worker-b"


def test_job_enters_dead_letter_after_retry_limit(worker_client: TestClient) -> None:
    admin_token = login(worker_client)
    me = worker_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=me["user"]["id"], code="kb-worker-dead")
    payload = create_upload_job(worker_client, kb_id, admin_token)

    with get_session_factory()() as db:
        job = db.scalar(select(KnowledgeIndexJob).where(KnowledgeIndexJob.job_id == payload["job_id"]))
        assert job is not None
        job.max_retry = 1
        db.commit()

    fixed_now = datetime(2026, 6, 23, 12, 30, 0)
    with get_session_factory()() as db:
        result = run_next_index_job(
            db,
            worker_id="worker-dead",
            stage_handlers={
                STAGE_PARSE_DOCUMENT: lambda _db, _job, _version: (_ for _ in ()).throw(
                    StageExecutionError("PARSE_FAILED", "parse failed")
                )
            },
            now=fixed_now,
        )
        assert result is not None
        assert result.status == JOB_STATUS_DEAD_LETTER

    with get_session_factory()() as db:
        job = db.scalar(select(KnowledgeIndexJob).where(KnowledgeIndexJob.job_id == payload["job_id"]))
        version = db.get(KnowledgeDocumentVersion, payload["document_version_id"])
        assert job is not None
        assert version is not None
        assert job.status == JOB_STATUS_DEAD_LETTER
        assert version.status == "INDEX_FAILED"
