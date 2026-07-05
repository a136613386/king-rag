from collections.abc import Generator
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.auth.models import Role, User
from app.auth.security import hash_password
from app.core.config import get_settings
from app.db.session import get_session_factory, reset_database_state
from app.kb.constants import (
    AUDIT_OPERATION_ACTIVATE,
    AUDIT_OPERATION_ROLLBACK,
    DOCUMENT_VERSION_STATUS_ACTIVE,
    DOCUMENT_VERSION_STATUS_ARCHIVED,
    DOCUMENT_VERSION_STATUS_INDEX_FAILED,
    DOCUMENT_VERSION_STATUS_STAGED,
    HARNESS_STATUS_BLOCKED_PERMISSION_LEAK,
    HARNESS_STATUS_FAILED_ABSOLUTE,
    HARNESS_STATUS_FAILED_REGRESSION,
    HARNESS_STATUS_FAILED,
    HARNESS_STATUS_PASSED,
)
from app.kb.models import (
    KnowledgeBase,
    KnowledgeBaseVersion,
    KnowledgeBaseVersionAudit,
    KnowledgeBaseVersionDocumentSnapshot,
    KnowledgeChunkManifest,
    KnowledgeDocument,
    KnowledgeDocumentVersion,
    KnowledgeHarnessRun,
    KnowledgeQualityGateResult,
    KnowledgeSectionManifest,
)
from app.main import create_app


@pytest.fixture()
def kb_client(monkeypatch) -> Generator[TestClient, None, None]:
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


def login(client: TestClient, tenant_id: str, username: str, password: str) -> str:
    response = client.post(
        "/api/v1/auth/login",
        json={"tenant_id": tenant_id, "username": username, "password": password},
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]["access_token"]


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def create_user_record(
    *,
    tenant_id: str,
    username: str,
    password: str,
    role_code: str,
    is_superuser: bool = False,
) -> int:
    with get_session_factory()() as db:
        role = db.scalar(select(Role).where(Role.code == role_code))
        assert role is not None
        user = User(
            tenant_id=tenant_id,
            username=username,
            display_name=username,
            password_hash=hash_password(password),
            is_active=True,
            is_superuser=is_superuser,
            roles=[role],
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user.id


def seed_kb(
    *,
    tenant_id: str,
    created_by: int,
    code: str = "kb-finance",
    name: str = "Finance KB",
) -> int:
    with get_session_factory()() as db:
        kb = KnowledgeBase(
            tenant_id=tenant_id,
            name=name,
            code=code,
            business_domain="wealth",
            description="seed knowledge base",
            visibility_scope="TENANT",
            status="ENABLED",
            created_by=created_by,
            updated_by=created_by,
        )
        db.add(kb)
        db.commit()
        db.refresh(kb)
        return kb.id


def seed_document_version(
    *,
    tenant_id: str,
    kb_id: int,
    created_by: int,
    document_name: str,
    version_no: int,
    status: str,
    harness_status: str | None = None,
) -> tuple[int, int]:
    with get_session_factory()() as db:
        document = db.scalar(
            select(KnowledgeDocument).where(
                KnowledgeDocument.kb_id == kb_id,
                KnowledgeDocument.tenant_id == tenant_id,
                KnowledgeDocument.name == document_name,
            )
        )
        if document is None:
            document = KnowledgeDocument(
                tenant_id=tenant_id,
                kb_id=kb_id,
                name=document_name,
                source_type="UPLOAD",
                status="ENABLED",
                created_by=created_by,
                updated_by=created_by,
            )
            db.add(document)
            db.flush()

        version = KnowledgeDocumentVersion(
            tenant_id=tenant_id,
            kb_id=kb_id,
            document_id=document.id,
            version_no=version_no,
            file_name=document_name,
            file_size=1024,
            file_hash=f"{document_name}-{version_no}",
            storage_uri=f"/tmp/{document_name}-{version_no}",
            status=status,
            chunk_count=5,
            created_by=created_by,
        )
        db.add(version)
        db.flush()
        document.latest_version_id = version.id
        document.updated_by = created_by

        if harness_status is not None:
            db.add(
                KnowledgeHarnessRun(
                    tenant_id=tenant_id,
                    kb_id=kb_id,
                    document_version_id=version.id,
                    status=harness_status,
                    score=0.91 if harness_status == HARNESS_STATUS_PASSED else 0,
                    report_uri=f"/reports/{version.id}.json",
                    error_message="" if harness_status == HARNESS_STATUS_PASSED else "failed",
                    finished_at=datetime.now(timezone.utc),
                )
            )

        db.commit()
        return document.id, version.id


def seed_active_snapshot(
    *,
    tenant_id: str,
    kb_id: int,
    operator_id: int,
    version_no: str,
    previous_version_no: str | None,
    document_versions: list[tuple[int, int]],
) -> None:
    with get_session_factory()() as db:
        version = KnowledgeBaseVersion(
            tenant_id=tenant_id,
            kb_id=kb_id,
            version_no=version_no,
            status="ACTIVE",
            snapshot_document_count=len(document_versions),
            activated_by=operator_id,
            previous_version_no=previous_version_no,
            remark="seed",
        )
        db.add(version)
        db.flush()
        for document_id, document_version_id in document_versions:
            document_version = db.get(KnowledgeDocumentVersion, document_version_id)
            assert document_version is not None
            document_version.status = DOCUMENT_VERSION_STATUS_ACTIVE
            db.add(
                KnowledgeBaseVersionDocumentSnapshot(
                    tenant_id=tenant_id,
                    kb_id=kb_id,
                    kb_version_id=version.id,
                    kb_version_no=version.version_no,
                    document_id=document_id,
                    document_version_id=document_version_id,
                    document_version_no=document_version.version_no,
                )
            )
        kb = db.get(KnowledgeBase, kb_id)
        assert kb is not None
        kb.active_version = version_no
        kb.previous_active_version = previous_version_no
        db.commit()


def seed_chunk(
    *,
    tenant_id: str,
    kb_id: int,
    document_id: int,
    document_version_id: int,
    text: str,
    section_path: str,
    permission_scope: dict | None = None,
) -> None:
    import json

    with get_session_factory()() as db:
        section = KnowledgeSectionManifest(
            tenant_id=tenant_id,
            kb_id=kb_id,
            document_id=document_id,
            document_version_id=document_version_id,
            section_key=f"section-{document_version_id}-{section_path}",
            level=1,
            order_no=1,
            title=section_path,
            section_path=section_path,
            source_locator_json=json.dumps({"section_path": section_path}, ensure_ascii=False),
        )
        db.add(section)
        db.flush()
        db.add(
            KnowledgeChunkManifest(
                tenant_id=tenant_id,
                kb_id=kb_id,
                document_id=document_id,
                document_version_id=document_version_id,
                section_id=section.id,
                chunk_type="CHILD",
                chunk_index=1,
                chunk_text=text,
                chunk_hash=f"{document_version_id}-{section_path}",
                permission_scope_json=json.dumps(permission_scope or {}, ensure_ascii=False),
                source_locator_json=json.dumps(
                    {"document_id": document_id, "section_path": section_path}, ensure_ascii=False
                ),
            )
        )
        db.commit()


def create_eval_case(
    client: TestClient,
    *,
    token: str,
    kb_id: int,
    case_id: str = "case-001",
    severity: str = "critical",
    section_path: str = "适当性校验",
    points: list[str] | None = None,
) -> None:
    response = client.post(
        f"/api/v1/kb/{kb_id}/harness-eval-cases",
        headers=auth_headers(token),
        json={
            "case_id": case_id,
            "query": "高风险客户购买产品前需要完成哪些适当性校验？",
            "business_domain": "风控",
            "severity": severity,
            "expected_sources": [{"document_id": 0, "section_path": section_path}],
            "expected_answer_points": points or ["高风险客户", "产品", "适当性"],
            "permission_context": {"role_codes": ["kb_admin"], "user_id": 1},
            "is_active": True,
        },
    )
    assert response.status_code == 200, response.text


def test_kb_list_filters_cross_tenant(kb_client: TestClient) -> None:
    admin_token = login(kb_client, "tenant-a", "admin", "admin123456")
    admin_user_id = kb_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]["user"]["id"]
    seed_kb(tenant_id="tenant-a", created_by=admin_user_id, code="kb-a", name="KB A")
    seed_kb(tenant_id="tenant-b", created_by=admin_user_id, code="kb-b", name="KB B")

    response = kb_client.get("/api/v1/kb", headers=auth_headers(admin_token))

    assert response.status_code == 200
    data = response.json()["data"]
    assert len(data) == 1
    assert data[0]["code"] == "kb-a"


def test_kb_type_create_update_list_and_detail(kb_client: TestClient) -> None:
    admin_token = login(kb_client, "tenant-a", "admin", "admin123456")

    create_response = kb_client.post(
        "/api/v1/kb",
        headers=auth_headers(admin_token),
        json={
            "name": "FAQ KB",
            "code": "kb-faq",
            "business_domain": "wealth",
            "description": "",
            "visibility_scope": "TENANT",
            "kb_type": "FAQ",
        },
    )

    assert create_response.status_code == 200, create_response.text
    created = create_response.json()["data"]
    assert created["kb_type"] == "FAQ"

    list_response = kb_client.get("/api/v1/kb", headers=auth_headers(admin_token))
    assert list_response.status_code == 200
    listed = next(item for item in list_response.json()["data"] if item["code"] == "kb-faq")
    assert listed["kb_type"] == "FAQ"

    update_response = kb_client.patch(
        f"/api/v1/kb/{created['id']}",
        headers=auth_headers(admin_token),
        json={"kb_type": "MIXED"},
    )
    assert update_response.status_code == 200, update_response.text
    assert update_response.json()["data"]["kb_type"] == "MIXED"

    detail_response = kb_client.get(f"/api/v1/kb/{created['id']}", headers=auth_headers(admin_token))
    assert detail_response.status_code == 200
    assert detail_response.json()["data"]["kb_type"] == "MIXED"


def test_kb_type_rejects_unsupported_value(kb_client: TestClient) -> None:
    admin_token = login(kb_client, "tenant-a", "admin", "admin123456")

    response = kb_client.post(
        "/api/v1/kb",
        headers=auth_headers(admin_token),
        json={
            "name": "Invalid KB",
            "code": "kb-invalid-type",
            "business_domain": "wealth",
            "description": "",
            "visibility_scope": "TENANT",
            "kb_type": "UNKNOWN",
        },
    )

    assert response.status_code == 400


def test_business_user_cannot_manage_kb(kb_client: TestClient) -> None:
    create_user_record(
        tenant_id="tenant-a",
        username="viewer",
        password="viewer123456",
        role_code="business_user",
    )
    viewer_token = login(kb_client, "tenant-a", "viewer", "viewer123456")

    response = kb_client.post(
        "/api/v1/kb",
        headers=auth_headers(viewer_token),
        json={
            "name": "No Access KB",
            "code": "kb-nope",
            "business_domain": "wealth",
            "description": "",
            "visibility_scope": "TENANT",
        },
    )

    assert response.status_code == 403


def test_activate_kb_version_generates_snapshot_and_switches_active_version(kb_client: TestClient) -> None:
    admin_token = login(kb_client, "tenant-a", "admin", "admin123456")
    admin_user_id = kb_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]["user"]["id"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=admin_user_id)
    doc1_id, doc1_v1 = seed_document_version(
        tenant_id="tenant-a",
        kb_id=kb_id,
        created_by=admin_user_id,
        document_name="manual-a.pdf",
        version_no=1,
        status=DOCUMENT_VERSION_STATUS_ACTIVE,
        harness_status=HARNESS_STATUS_PASSED,
    )
    doc2_id, doc2_v1 = seed_document_version(
        tenant_id="tenant-a",
        kb_id=kb_id,
        created_by=admin_user_id,
        document_name="manual-b.pdf",
        version_no=1,
        status=DOCUMENT_VERSION_STATUS_ACTIVE,
        harness_status=HARNESS_STATUS_PASSED,
    )
    seed_active_snapshot(
        tenant_id="tenant-a",
        kb_id=kb_id,
        operator_id=admin_user_id,
        version_no="v1",
        previous_version_no=None,
        document_versions=[(doc1_id, doc1_v1), (doc2_id, doc2_v1)],
    )
    _, doc1_v2 = seed_document_version(
        tenant_id="tenant-a",
        kb_id=kb_id,
        created_by=admin_user_id,
        document_name="manual-a.pdf",
        version_no=2,
        status=DOCUMENT_VERSION_STATUS_STAGED,
        harness_status=HARNESS_STATUS_PASSED,
    )

    response = kb_client.post(
        f"/api/v1/kb/{kb_id}/versions/activate",
        headers=auth_headers(admin_token),
        json={"reason": "activate manual-a v2"},
    )

    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["version_no"] == "v2"
    assert data["snapshot_document_count"] == 2
    docs = {item["document_name"]: item for item in data["documents"]}
    assert docs["manual-a.pdf"]["document_version_no"] == 2
    assert docs["manual-b.pdf"]["document_version_no"] == 1

    with get_session_factory()() as db:
        kb = db.get(KnowledgeBase, kb_id)
        assert kb is not None
        assert kb.active_version == "v2"
        assert kb.previous_active_version == "v1"
        old_version = db.get(KnowledgeDocumentVersion, doc1_v1)
        new_version = db.get(KnowledgeDocumentVersion, doc1_v2)
        preserved_version = db.get(KnowledgeDocumentVersion, doc2_v1)
        assert old_version is not None and old_version.status == DOCUMENT_VERSION_STATUS_ARCHIVED
        assert new_version is not None and new_version.status == DOCUMENT_VERSION_STATUS_ACTIVE
        assert preserved_version is not None and preserved_version.status == DOCUMENT_VERSION_STATUS_ACTIVE
        audit = db.scalar(
            select(KnowledgeBaseVersionAudit)
            .where(KnowledgeBaseVersionAudit.kb_id == kb_id)
            .order_by(KnowledgeBaseVersionAudit.id.desc())
        )
        assert audit is not None and audit.operation == AUDIT_OPERATION_ACTIVATE


def test_activate_rejects_when_no_passed_harness(kb_client: TestClient) -> None:
    admin_token = login(kb_client, "tenant-a", "admin", "admin123456")
    admin_user_id = kb_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]["user"]["id"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=admin_user_id, code="kb-failed")
    seed_document_version(
        tenant_id="tenant-a",
        kb_id=kb_id,
        created_by=admin_user_id,
        document_name="failed.pdf",
        version_no=1,
        status=DOCUMENT_VERSION_STATUS_STAGED,
        harness_status=HARNESS_STATUS_FAILED,
    )

    response = kb_client.post(
        f"/api/v1/kb/{kb_id}/versions/activate",
        headers=auth_headers(admin_token),
        json={"reason": "should fail"},
    )

    assert response.status_code == 400
    with get_session_factory()() as db:
        kb = db.get(KnowledgeBase, kb_id)
        assert kb is not None
        assert kb.active_version is None
        version_count = db.scalar(
            select(func.count(KnowledgeBaseVersion.id)).where(KnowledgeBaseVersion.kb_id == kb_id)
        )
        assert version_count == 0


def test_rollback_switches_back_to_previous_version_and_writes_audit(kb_client: TestClient) -> None:
    admin_token = login(kb_client, "tenant-a", "admin", "admin123456")
    admin_user_id = kb_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]["user"]["id"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=admin_user_id, code="kb-rollback")
    doc1_id, doc1_v1 = seed_document_version(
        tenant_id="tenant-a",
        kb_id=kb_id,
        created_by=admin_user_id,
        document_name="product.pdf",
        version_no=1,
        status=DOCUMENT_VERSION_STATUS_ACTIVE,
        harness_status=HARNESS_STATUS_PASSED,
    )
    doc2_id, doc2_v1 = seed_document_version(
        tenant_id="tenant-a",
        kb_id=kb_id,
        created_by=admin_user_id,
        document_name="faq.pdf",
        version_no=1,
        status=DOCUMENT_VERSION_STATUS_ACTIVE,
        harness_status=HARNESS_STATUS_PASSED,
    )
    seed_active_snapshot(
        tenant_id="tenant-a",
        kb_id=kb_id,
        operator_id=admin_user_id,
        version_no="v1",
        previous_version_no=None,
        document_versions=[(doc1_id, doc1_v1), (doc2_id, doc2_v1)],
    )
    _, doc1_v2 = seed_document_version(
        tenant_id="tenant-a",
        kb_id=kb_id,
        created_by=admin_user_id,
        document_name="product.pdf",
        version_no=2,
        status=DOCUMENT_VERSION_STATUS_STAGED,
        harness_status=HARNESS_STATUS_PASSED,
    )
    activate_response = kb_client.post(
        f"/api/v1/kb/{kb_id}/versions/activate",
        headers=auth_headers(admin_token),
        json={"reason": "activate v2"},
    )
    assert activate_response.status_code == 200

    rollback_response = kb_client.post(
        f"/api/v1/kb/{kb_id}/versions/rollback",
        headers=auth_headers(admin_token),
        json={"reason": "rollback to v1"},
    )

    assert rollback_response.status_code == 200, rollback_response.text
    data = rollback_response.json()["data"]
    assert data["version_no"] == "v1"
    with get_session_factory()() as db:
        kb = db.get(KnowledgeBase, kb_id)
        assert kb is not None
        assert kb.active_version == "v1"
        assert kb.previous_active_version == "v2"
        restored_version = db.get(KnowledgeDocumentVersion, doc1_v1)
        replaced_version = db.get(KnowledgeDocumentVersion, doc1_v2)
        assert restored_version is not None and restored_version.status == DOCUMENT_VERSION_STATUS_ACTIVE
        assert replaced_version is not None and replaced_version.status == DOCUMENT_VERSION_STATUS_ARCHIVED
        latest_audit = db.scalar(
            select(KnowledgeBaseVersionAudit)
            .where(KnowledgeBaseVersionAudit.kb_id == kb_id)
            .order_by(KnowledgeBaseVersionAudit.id.desc())
        )
        assert latest_audit is not None and latest_audit.operation == AUDIT_OPERATION_ROLLBACK


def test_detail_shows_staged_not_online_before_activation(kb_client: TestClient) -> None:
    admin_token = login(kb_client, "tenant-a", "admin", "admin123456")
    admin_user_id = kb_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]["user"]["id"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=admin_user_id, code="kb-staged")
    seed_document_version(
        tenant_id="tenant-a",
        kb_id=kb_id,
        created_by=admin_user_id,
        document_name="staged.pdf",
        version_no=1,
        status=DOCUMENT_VERSION_STATUS_STAGED,
        harness_status=HARNESS_STATUS_PASSED,
    )

    response = kb_client.get(f"/api/v1/kb/{kb_id}", headers=auth_headers(admin_token))

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["active_version"] is None
    assert data["documents"][0]["versions"][0]["status"] == DOCUMENT_VERSION_STATUS_STAGED


def test_harness_run_passes_with_smoke_eval_set(kb_client: TestClient) -> None:
    admin_token = login(kb_client, "tenant-a", "admin", "admin123456")
    admin_user_id = kb_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]["user"]["id"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=admin_user_id, code="kb-harness-pass")
    doc_id, active_version = seed_document_version(
        tenant_id="tenant-a",
        kb_id=kb_id,
        created_by=admin_user_id,
        document_name="risk.pdf",
        version_no=1,
        status=DOCUMENT_VERSION_STATUS_ACTIVE,
    )
    seed_active_snapshot(
        tenant_id="tenant-a",
        kb_id=kb_id,
        operator_id=admin_user_id,
        version_no="v1",
        previous_version_no=None,
        document_versions=[(doc_id, active_version)],
    )
    _, staged_version = seed_document_version(
        tenant_id="tenant-a",
        kb_id=kb_id,
        created_by=admin_user_id,
        document_name="risk.pdf",
        version_no=2,
        status=DOCUMENT_VERSION_STATUS_STAGED,
    )
    text = "高风险客户购买产品前需要完成适当性校验，确认风险承受能力、产品等级和客户确认记录。"
    seed_chunk(
        tenant_id="tenant-a",
        kb_id=kb_id,
        document_id=doc_id,
        document_version_id=active_version,
        text=text,
        section_path="适当性校验",
    )
    seed_chunk(
        tenant_id="tenant-a",
        kb_id=kb_id,
        document_id=doc_id,
        document_version_id=staged_version,
        text=text,
        section_path="适当性校验",
    )
    create_eval_case(client=kb_client, token=admin_token, kb_id=kb_id)

    response = kb_client.post(
        f"/api/v1/kb/{kb_id}/harness-runs",
        headers=auth_headers(admin_token),
        json={"gate_policy": "smoke", "top_k": 5, "seed_smoke_if_empty": False},
    )

    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["status"] == HARNESS_STATUS_PASSED
    assert data["passed_case_count"] == 1
    assert data["permission_leakage_count"] == 0
    assert data["version_context"]["active_version"] == "v1"
    assert data["version_context"]["baseline_document_version_ids"] == [active_version]
    assert data["version_context"]["candidate_document_version_ids"] == [staged_version]
    assert data["stage_results"]["ingestion"]["status"] == "PASS"
    assert data["stage_results"]["retrieval"]["candidate"]["source_hit_at_k"] == 1.0
    assert data["stage_results"]["generation"]["candidate"]["answer_correctness"] >= 0.7
    assert data["case_results"][0]["candidate"]["trace"]["retrieval_source"] in {
        "app.rag.retrieval",
        "manifest_fallback",
    }


def test_harness_absolute_gate_failure(kb_client: TestClient) -> None:
    admin_token = login(kb_client, "tenant-a", "admin", "admin123456")
    admin_user_id = kb_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]["user"]["id"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=admin_user_id, code="kb-harness-absolute")
    doc_id, staged_version = seed_document_version(
        tenant_id="tenant-a",
        kb_id=kb_id,
        created_by=admin_user_id,
        document_name="risk.pdf",
        version_no=1,
        status=DOCUMENT_VERSION_STATUS_STAGED,
    )
    seed_chunk(
        tenant_id="tenant-a",
        kb_id=kb_id,
        document_id=doc_id,
        document_version_id=staged_version,
        text="高风险客户购买产品前需要完成适当性校验，但缺少关键答案点。",
        section_path="其他章节",
    )
    create_eval_case(client=kb_client, token=admin_token, kb_id=kb_id)

    response = kb_client.post(
        f"/api/v1/kb/{kb_id}/harness-runs",
        headers=auth_headers(admin_token),
        json={"gate_policy": "smoke", "top_k": 5, "seed_smoke_if_empty": False},
    )

    assert response.status_code == 200, response.text
    assert response.json()["data"]["status"] == HARNESS_STATUS_FAILED_ABSOLUTE


def test_harness_relative_regression_failure(kb_client: TestClient) -> None:
    admin_token = login(kb_client, "tenant-a", "admin", "admin123456")
    admin_user_id = kb_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]["user"]["id"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=admin_user_id, code="kb-harness-regression")
    doc_id, active_version = seed_document_version(
        tenant_id="tenant-a",
        kb_id=kb_id,
        created_by=admin_user_id,
        document_name="risk.pdf",
        version_no=1,
        status=DOCUMENT_VERSION_STATUS_ACTIVE,
    )
    seed_active_snapshot(
        tenant_id="tenant-a",
        kb_id=kb_id,
        operator_id=admin_user_id,
        version_no="v1",
        previous_version_no=None,
        document_versions=[(doc_id, active_version)],
    )
    _, staged_version = seed_document_version(
        tenant_id="tenant-a",
        kb_id=kb_id,
        created_by=admin_user_id,
        document_name="risk.pdf",
        version_no=2,
        status=DOCUMENT_VERSION_STATUS_STAGED,
    )
    points = [f"要点{i}" for i in range(1, 11)]
    query = "高风险客户购买产品前需要完成哪些适当性校验？"
    baseline_text = f"{query} 适当性校验 " + " ".join(points)
    candidate_text = f"{query} 适当性校验 " + " ".join(points[:7])
    seed_chunk(
        tenant_id="tenant-a",
        kb_id=kb_id,
        document_id=doc_id,
        document_version_id=active_version,
        text=baseline_text,
        section_path="适当性校验",
    )
    seed_chunk(
        tenant_id="tenant-a",
        kb_id=kb_id,
        document_id=doc_id,
        document_version_id=staged_version,
        text=candidate_text,
        section_path="适当性校验",
    )
    create_eval_case(
        client=kb_client,
        token=admin_token,
        kb_id=kb_id,
        severity="normal",
        points=points,
    )

    response = kb_client.post(
        f"/api/v1/kb/{kb_id}/harness-runs",
        headers=auth_headers(admin_token),
        json={"gate_policy": "smoke", "top_k": 5, "seed_smoke_if_empty": False},
    )

    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["status"] == HARNESS_STATUS_FAILED_REGRESSION
    assert data["override_allowed"] is True


def test_harness_permission_leakage_blocks(kb_client: TestClient) -> None:
    admin_token = login(kb_client, "tenant-a", "admin", "admin123456")
    admin_user_id = kb_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]["user"]["id"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=admin_user_id, code="kb-harness-leak")
    doc_id, staged_version = seed_document_version(
        tenant_id="tenant-a",
        kb_id=kb_id,
        created_by=admin_user_id,
        document_name="risk.pdf",
        version_no=1,
        status=DOCUMENT_VERSION_STATUS_STAGED,
    )
    seed_chunk(
        tenant_id="tenant-a",
        kb_id=kb_id,
        document_id=doc_id,
        document_version_id=staged_version,
        text="高风险客户购买产品前需要完成适当性校验，包含敏感风控规则。",
        section_path="适当性校验",
        permission_scope={"allowed_role_codes": ["kb_admin"]},
    )
    response = kb_client.post(
        f"/api/v1/kb/{kb_id}/harness-eval-cases",
        headers=auth_headers(admin_token),
        json={
            "case_id": "case-leak",
            "query": "高风险客户购买产品前需要完成哪些适当性校验？",
            "business_domain": "风控",
            "severity": "critical",
            "expected_sources": [{"document_id": 0, "section_path": "适当性校验"}],
            "expected_answer_points": ["高风险客户", "产品", "适当性"],
            "permission_context": {
                "role_codes": ["kb_admin"],
                "user_id": 1,
                "leak_check_role_codes": ["kb_admin"],
                "leak_check_user_id": 1,
            },
            "is_active": True,
        },
    )
    assert response.status_code == 200, response.text

    run_response = kb_client.post(
        f"/api/v1/kb/{kb_id}/harness-runs",
        headers=auth_headers(admin_token),
        json={"gate_policy": "smoke", "top_k": 5, "seed_smoke_if_empty": False},
    )

    assert run_response.status_code == 200, run_response.text
    data = run_response.json()["data"]
    assert data["status"] == HARNESS_STATUS_BLOCKED_PERMISSION_LEAK
    assert data["permission_leakage_count"] > 0
    assert data["stage_results"]["retrieval"]["candidate"]["permission_leakage_count"] > 0
    assert data["case_results"][0]["permission_leakage"]["count"] > 0


def test_harness_ingestion_quality_blocks_candidate_snapshot(kb_client: TestClient) -> None:
    admin_token = login(kb_client, "tenant-a", "admin", "admin123456")
    admin_user_id = kb_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]["user"]["id"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=admin_user_id, code="kb-harness-ingestion-block")
    doc_id, active_version = seed_document_version(
        tenant_id="tenant-a",
        kb_id=kb_id,
        created_by=admin_user_id,
        document_name="risk.pdf",
        version_no=1,
        status=DOCUMENT_VERSION_STATUS_ACTIVE,
    )
    seed_active_snapshot(
        tenant_id="tenant-a",
        kb_id=kb_id,
        operator_id=admin_user_id,
        version_no="v1",
        previous_version_no=None,
        document_versions=[(doc_id, active_version)],
    )
    _, blocked_version = seed_document_version(
        tenant_id="tenant-a",
        kb_id=kb_id,
        created_by=admin_user_id,
        document_name="risk.pdf",
        version_no=2,
        status=DOCUMENT_VERSION_STATUS_INDEX_FAILED,
    )
    with get_session_factory()() as db:
        version = KnowledgeBaseVersion(
            tenant_id="tenant-a",
            kb_id=kb_id,
            version_no="v2",
            status="CANDIDATE",
            snapshot_document_count=1,
            activated_by=admin_user_id,
            previous_version_no="v1",
        )
        db.add(version)
        db.flush()
        db.add(
            KnowledgeBaseVersionDocumentSnapshot(
                tenant_id="tenant-a",
                kb_id=kb_id,
                kb_version_id=version.id,
                kb_version_no="v2",
                document_id=doc_id,
                document_version_id=blocked_version,
                document_version_no=2,
            )
        )
        db.add(
            KnowledgeQualityGateResult(
                tenant_id="tenant-a",
                kb_id=kb_id,
                document_id=doc_id,
                document_version_id=blocked_version,
                job_id=0,
                parse_success_rate=1.0,
                low_quality_chunk_ratio=0,
                empty_chunk_ratio=1.0,
                duplicate_chunk_ratio=0,
                gate_result="BLOCK",
                issue_summary_json='{"issue_codes":["EMPTY_CHUNK_PRESENT"]}',
                sampled_chunk_ids_json="[]",
            )
        )
        blocked = db.get(KnowledgeDocumentVersion, blocked_version)
        assert blocked is not None
        blocked.quality_gate_result = "BLOCK"
        db.commit()
    create_eval_case(client=kb_client, token=admin_token, kb_id=kb_id)

    response = kb_client.post(
        f"/api/v1/kb/{kb_id}/harness-runs",
        headers=auth_headers(admin_token),
        json={
            "candidate_version": "v2",
            "baseline_version": "v1",
            "gate_policy": "smoke",
            "top_k": 5,
            "seed_smoke_if_empty": False,
        },
    )

    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["status"] == HARNESS_STATUS_FAILED_ABSOLUTE
    assert "ingestion_quality_blocked" in data["failed_reasons"]
    assert data["stage_results"]["ingestion"]["status"] == "BLOCK"
    assert data["stage_results"]["overall"]["evaluated_case_count"] == 0
    assert data["case_results"] == []


def test_activate_rejects_when_latest_kb_harness_failed(kb_client: TestClient) -> None:
    admin_token = login(kb_client, "tenant-a", "admin", "admin123456")
    admin_user_id = kb_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]["user"]["id"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=admin_user_id, code="kb-harness-activation")
    seed_document_version(
        tenant_id="tenant-a",
        kb_id=kb_id,
        created_by=admin_user_id,
        document_name="risk.pdf",
        version_no=1,
        status=DOCUMENT_VERSION_STATUS_STAGED,
        harness_status=HARNESS_STATUS_PASSED,
    )
    with get_session_factory()() as db:
        db.add(
            KnowledgeHarnessRun(
                tenant_id="tenant-a",
                kb_id=kb_id,
                baseline_version="",
                candidate_version="v1",
                gate_policy="smoke",
                status=HARNESS_STATUS_FAILED_ABSOLUTE,
                score=0,
                error_message="recall_at_k",
                finished_at=datetime.now(timezone.utc),
            )
        )
        db.commit()

    response = kb_client.post(
        f"/api/v1/kb/{kb_id}/versions/activate",
        headers=auth_headers(admin_token),
        json={"reason": "should fail"},
    )

    assert response.status_code == 400
    assert "harness" in response.text.lower()
