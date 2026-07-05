from collections.abc import Generator
from datetime import datetime
import json
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.db.session import get_session_factory, reset_database_state
from app.documents.constants import INDEX_JOB_STAGES
from app.documents.constants import JOB_STATUS_DEAD_LETTER, JOB_STATUS_WAITING_REVIEW, OCR_RISK_BLOCKED, OCR_RISK_MEDIUM
from app.documents.indexing import run_next_index_job
from app.documents.models import KnowledgeIndexJob, KnowledgeIndexJobStage
from app.documents.ocr import OcrLine, OcrPage, OcrResult
from app.documents.parsing import create_docx_bytes, create_pdf_bytes, parse_document
from app.documents.stage_handlers import (
    chunk_split_stage,
    clean_content_stage,
    embedding_stage,
    harness_eval_stage,
    metadata_build_stage,
    milvus_index_stage,
    mysql_commit_stage,
    ocr_recognize_stage,
    parse_document_stage,
    section_struct_stage,
)
from app.kb.models import (
    KnowledgeBase,
    KnowledgeChunkManifest,
    KnowledgeDiffAudit,
    KnowledgeDocumentVersion,
    KnowledgeHarnessRun,
    KnowledgeOcrReport,
    KnowledgeQualityGateResult,
    KnowledgeSectionManifest,
)
from app.main import create_app


@pytest.fixture()
def parsing_client(monkeypatch, tmp_path: Path) -> Generator[TestClient, None, None]:
    monkeypatch.setenv("LOAD_DOTENV", "false")
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("TOKEN_SECRET_KEY", "test-secret")
    monkeypatch.setenv("AUTO_CREATE_TABLES", "true")
    monkeypatch.setenv("INITIAL_ADMIN_USERNAME", "admin")
    monkeypatch.setenv("INITIAL_ADMIN_PASSWORD", "admin123456")
    monkeypatch.setenv("INITIAL_ADMIN_TENANT_ID", "tenant-a")
    monkeypatch.setenv("UPLOAD_ROOT", str(tmp_path / "uploads"))
    monkeypatch.setenv("MAX_UPLOAD_SIZE_MB", "1")
    monkeypatch.setenv("CHUNK_SCHEMA_VERSION", "parent_child_test_v1")
    monkeypatch.setenv("PARENT_CHUNK_SIZE", "80")
    monkeypatch.setenv("PARENT_OVERLAP", "10")
    monkeypatch.setenv("CHILD_CHUNK_SIZE", "30")
    monkeypatch.setenv("CHILD_OVERLAP", "5")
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


def seed_kb(*, tenant_id: str, created_by: int, code: str = "kb-parse", name: str = "Parse KB") -> int:
    with get_session_factory()() as db:
        kb = KnowledgeBase(
            tenant_id=tenant_id,
            name=name,
            code=code,
            business_domain="wealth",
            description="parse test kb",
            visibility_scope="TENANT",
            status="ENABLED",
            created_by=created_by,
            updated_by=created_by,
        )
        db.add(kb)
        db.commit()
        db.refresh(kb)
        return kb.id


def upload_document(client: TestClient, kb_id: int, token: str, filename: str, content: bytes, mime_type: str) -> dict[str, object]:
    response = client.post(
        "/api/v1/documents/upload",
        headers=auth_headers(token),
        files={"file": (filename, content, mime_type)},
        data={"kb_id": str(kb_id), "document_name": "Policy Handbook"},
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def persist_chunk_manifests(db, version: KnowledgeDocumentVersion, metadata_payload: dict[str, object]) -> None:
    parent_map: dict[int, int] = {}
    for item in metadata_payload.get("parent_chunks", []):
        manifest = KnowledgeChunkManifest(
            tenant_id=version.tenant_id,
            kb_id=version.kb_id,
            document_id=version.document_id,
            document_version_id=version.id,
            section_id=item["section_id"],
            parent_chunk_id=None,
            reused_from_chunk_id=item.get("reused_from_chunk_id"),
            chunk_type=item["chunk_type"],
            chunk_index=item["chunk_index"],
            chunk_text=item["chunk_text"],
            chunk_hash=item["chunk_hash"],
            char_count=item["char_count"],
            token_count=item["token_count"],
            page_start=item["page_start"],
            page_end=item["page_end"],
            source_start_offset=item["source_start_offset"],
            source_end_offset=item["source_end_offset"],
            diff_status=item.get("diff_status", "ADDED"),
            embedding_model_version=item["embedding_model_version"],
            chunk_schema_version=item["chunk_schema_version"],
            milvus_collection="",
            milvus_partition="",
            milvus_entity_id="",
            permission_scope_json=item["permission_scope_json"],
            source_locator_json=item["source_locator_json"],
        )
        db.add(manifest)
        db.flush()
        parent_map[item["chunk_index"]] = manifest.id

    for item in metadata_payload.get("child_chunks", []):
        db.add(
            KnowledgeChunkManifest(
                tenant_id=version.tenant_id,
                kb_id=version.kb_id,
                document_id=version.document_id,
                document_version_id=version.id,
                section_id=item["section_id"],
                parent_chunk_id=parent_map[item["parent_chunk_index"]],
                reused_from_chunk_id=item.get("reused_from_chunk_id"),
                chunk_type=item["chunk_type"],
                chunk_index=item["chunk_index"],
                chunk_text=item["chunk_text"],
                chunk_hash=item["chunk_hash"],
                char_count=item["char_count"],
                token_count=item["token_count"],
                page_start=item["page_start"],
                page_end=item["page_end"],
                source_start_offset=item["source_start_offset"],
                source_end_offset=item["source_end_offset"],
                diff_status=item.get("diff_status", "ADDED"),
                embedding_model_version=item["embedding_model_version"],
                chunk_schema_version=item["chunk_schema_version"],
                milvus_collection="",
                milvus_partition="",
                milvus_entity_id="",
                permission_scope_json=item["permission_scope_json"],
                source_locator_json=item["source_locator_json"],
            )
        )
    db.flush()


def _noop_handlers() -> dict[str, object]:
    return {stage_name: (lambda _db, _job, _version, stage=stage_name: {"stage": stage}) for stage_name in INDEX_JOB_STAGES}


def create_blank_pdf_bytes() -> bytes:
    import fitz

    document = fitz.open()
    try:
        document.new_page()
        return document.tobytes()
    finally:
        document.close()


def test_parse_document_supports_pdf_docx_and_markdown(tmp_path: Path) -> None:
    pdf_path = tmp_path / "sample.pdf"
    pdf_path.write_bytes(create_pdf_bytes(["1. General Rules", "Policy applies to wealth product sales."]))
    parsed_pdf = parse_document(pdf_path, extension=".pdf")
    assert parsed_pdf.parser_name == "pymupdf-text"
    assert len(parsed_pdf.blocks) >= 2

    docx_path = tmp_path / "sample.docx"
    docx_path.write_bytes(create_docx_bytes(["第一章 总则", "本制度适用于理财产品销售。"]))
    parsed_docx = parse_document(docx_path, extension=".docx")
    assert parsed_docx.parser_name == "python-docx"
    assert len(parsed_docx.blocks) >= 2

    md_path = tmp_path / "sample.md"
    md_path.write_text("# 第一章 总则\n本制度适用于理财产品销售。", encoding="utf-8")
    parsed_md = parse_document(md_path, extension=".md")
    assert parsed_md.parser_name == "plain-text"
    assert len(parsed_md.blocks) >= 2


def test_stage_handlers_write_section_manifest_for_pdf(parsing_client: TestClient) -> None:
    admin_token = login(parsing_client)
    me = parsing_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=me["user"]["id"], code="kb-parse-pdf")
    payload = upload_document(
        parsing_client,
        kb_id,
        admin_token,
        "policy.pdf",
        create_pdf_bytes(["1. General Rules", "Policy applies to wealth product sales.", "2. Suitability", "Customer risk level must be retained."]),
        "application/pdf",
    )

    with get_session_factory()() as db:
        job = db.scalar(select(KnowledgeIndexJob).where(KnowledgeIndexJob.job_id == payload["job_id"]))
        version = db.get(KnowledgeDocumentVersion, payload["document_version_id"])
        assert job is not None
        assert version is not None

        parse_summary = parse_document_stage(db, job, version)
        clean_summary = clean_content_stage(db, job, version)
        section_summary = section_struct_stage(db, job, version)
        db.commit()

        sections = list(
            db.scalars(
                select(KnowledgeSectionManifest)
                .where(KnowledgeSectionManifest.document_version_id == version.id)
                .order_by(KnowledgeSectionManifest.order_no.asc())
            )
        )
        assert parse_summary["parser_name"] == "pymupdf-text"
        assert clean_summary["char_count"] > 0
        assert section_summary["section_count"] >= 2
        assert version.parser_name == "pymupdf-text"
        assert version.parse_mode == "DIRECT_TEXT"
        assert len(sections) >= 2
        assert sections[0].title == "1. General Rules"
        assert sections[1].title == "2. Suitability"


def test_run_next_index_job_with_real_parse_handlers(parsing_client: TestClient) -> None:
    admin_token = login(parsing_client)
    me = parsing_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=me["user"]["id"], code="kb-parse-md")
    payload = upload_document(
        parsing_client,
        kb_id,
        admin_token,
        "policy.md",
        b"# \xe7\xac\xac\xe4\xb8\x80\xe7\xab\xa0 \xe6\x80\xbb\xe5\x88\x99\n\xe6\x9c\xac\xe5\x88\xb6\xe5\xba\xa6\xe9\x80\x82\xe7\x94\xa8\xe4\xba\x8e\xe7\x90\x86\xe8\xb4\xa2\xe4\xba\xa7\xe5\x93\x81\xe9\x94\x80\xe5\x94\xae\xe3\x80\x82",
        "text/markdown",
    )

    handlers = _noop_handlers()
    handlers["PARSE_DOCUMENT"] = parse_document_stage
    handlers["CONTENT_CLEAN"] = clean_content_stage
    handlers["SECTION_STRUCT"] = section_struct_stage

    with get_session_factory()() as db:
        result = run_next_index_job(
            db,
            worker_id="worker-parse",
            stage_handlers=handlers,
            now=datetime(2026, 6, 24, 9, 0, 0),
        )
        assert result is not None
        assert result.status == "SUCCEEDED"

    with get_session_factory()() as db:
        version = db.get(KnowledgeDocumentVersion, payload["document_version_id"])
        sections = list(
            db.scalars(
                select(KnowledgeSectionManifest).where(KnowledgeSectionManifest.document_version_id == version.id)
            )
        )
        assert version is not None
        assert version.parser_name == "plain-text"
        assert len(sections) == 1
        assert sections[0].title == "第一章 总则"


def test_ocr_stage_writes_report_and_allows_medium_risk(monkeypatch: pytest.MonkeyPatch, parsing_client: TestClient) -> None:
    admin_token = login(parsing_client)
    me = parsing_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=me["user"]["id"], code="kb-ocr-medium")
    payload = upload_document(
        parsing_client,
        kb_id,
        admin_token,
        "scan.pdf",
        create_blank_pdf_bytes(),
        "application/pdf",
    )

    fake_result = OcrResult(
        pages=[
            OcrPage(
                page_no=1,
                lines=[
                    OcrLine(text="客户账号 622202202406240001", confidence=0.86),
                    OcrLine(text="风险等级 稳健型", confidence=0.87),
                ],
            )
        ],
        avg_confidence=0.865,
        low_conf_line_ratio=0.0,
        blank_page_ratio=0.0,
        sensitive_hit_count=1,
        sensitive_low_confidence_hits=0,
        risk_level=OCR_RISK_MEDIUM,
        blocked_reason="",
    )
    monkeypatch.setattr("app.documents.stage_handlers.run_pdf_ocr", lambda _path: fake_result)

    handlers = _noop_handlers()
    handlers["PARSE_DOCUMENT"] = parse_document_stage
    handlers["OCR_RECOGNIZE"] = ocr_recognize_stage
    handlers["CONTENT_CLEAN"] = clean_content_stage
    handlers["SECTION_STRUCT"] = section_struct_stage

    with get_session_factory()() as db:
        result = run_next_index_job(
            db,
            worker_id="worker-ocr-medium",
            stage_handlers=handlers,
            now=datetime(2026, 6, 24, 10, 0, 0),
        )
        assert result is not None
        assert result.status == "SUCCEEDED"

    with get_session_factory()() as db:
        version = db.get(KnowledgeDocumentVersion, payload["document_version_id"])
        assert version is not None
        assert version.parse_mode == "OCR"
        assert version.ocr_risk_level == OCR_RISK_MEDIUM
        assert version.status == "INDEXING"
        assert version.quality_gate_result == "N_A"


def test_ocr_blocked_stops_pipeline_and_leaves_later_stages_pending(
    monkeypatch: pytest.MonkeyPatch, parsing_client: TestClient
) -> None:
    admin_token = login(parsing_client)
    me = parsing_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=me["user"]["id"], code="kb-ocr-blocked")
    payload = upload_document(
        parsing_client,
        kb_id,
        admin_token,
        "scan.pdf",
        create_blank_pdf_bytes(),
        "application/pdf",
    )

    fake_result = OcrResult(
        pages=[OcrPage(page_no=1, lines=[])],
        avg_confidence=0.5,
        low_conf_line_ratio=1.0,
        blank_page_ratio=1.0,
        sensitive_hit_count=0,
        sensitive_low_confidence_hits=0,
        risk_level=OCR_RISK_BLOCKED,
        blocked_reason="OCR confidence too low or blank-page ratio too high",
    )
    monkeypatch.setattr("app.documents.stage_handlers.run_pdf_ocr", lambda _path: fake_result)
    fake_client = _prepare_fake_milvus_pipeline(monkeypatch)

    handlers = _noop_handlers()
    handlers["PARSE_DOCUMENT"] = parse_document_stage
    handlers["OCR_RECOGNIZE"] = ocr_recognize_stage
    handlers["CONTENT_CLEAN"] = clean_content_stage
    handlers["SECTION_STRUCT"] = section_struct_stage

    with get_session_factory()() as db:
        result = run_next_index_job(
            db,
            worker_id="worker-ocr-blocked",
            stage_handlers=handlers,
            now=datetime(2026, 6, 24, 10, 5, 0),
        )
        assert result is not None
        assert result.status == JOB_STATUS_WAITING_REVIEW

    with get_session_factory()() as db:
        job = db.scalar(select(KnowledgeIndexJob).where(KnowledgeIndexJob.job_id == payload["job_id"]))
        version = db.get(KnowledgeDocumentVersion, payload["document_version_id"])
        ocr_stage = db.scalar(
            select(KnowledgeIndexJobStage).where(
                KnowledgeIndexJobStage.job_id == job.id,
                KnowledgeIndexJobStage.stage_name == "OCR_RECOGNIZE",
            )
        )
        content_clean_stage = db.scalar(
            select(KnowledgeIndexJobStage).where(
                KnowledgeIndexJobStage.job_id == job.id,
                KnowledgeIndexJobStage.stage_name == "CONTENT_CLEAN",
            )
        )
        report = db.scalar(
            select(KnowledgeOcrReport).where(KnowledgeOcrReport.document_version_id == payload["document_version_id"])
        )
        assert job is not None
        assert version is not None
        assert ocr_stage is not None
        assert content_clean_stage is not None
        assert report is not None
        assert job.status == JOB_STATUS_WAITING_REVIEW
        assert version.ocr_risk_level == OCR_RISK_BLOCKED
        assert version.review_status == "PENDING"
        assert ocr_stage.status == "FAILED"
        assert content_clean_stage.status == "PENDING"
        assert fake_client.inserted == []


def test_chunk_split_and_metadata_build_generate_parent_child_plan(parsing_client: TestClient) -> None:
    admin_token = login(parsing_client)
    me = parsing_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=me["user"]["id"], code="kb-chunk-plan")
    content = (
        "# 第一章 总则\n"
        "本制度适用于理财产品销售。客户适当性匹配、双录留痕、风险揭示、回访核验需要完整记录。\n"
        "产品风险等级、客户风险等级、冷静期要求、销售过程话术都需要纳入统一知识库。\n"
    ).encode("utf-8")
    payload = upload_document(
        parsing_client,
        kb_id,
        admin_token,
        "policy.md",
        content,
        "text/markdown",
    )

    with get_session_factory()() as db:
        job = db.scalar(select(KnowledgeIndexJob).where(KnowledgeIndexJob.job_id == payload["job_id"]))
        version = db.get(KnowledgeDocumentVersion, payload["document_version_id"])
        assert job is not None
        assert version is not None

        parse_document_stage(db, job, version)
        section_struct_stage(db, job, version)
        split_summary = chunk_split_stage(db, job, version)

        chunk_stage = next(stage for stage in job.stages if stage.stage_name == "CHUNK_SPLIT")
        chunk_stage.output_summary = json.dumps(split_summary, ensure_ascii=False)
        db.commit()

        metadata_summary = metadata_build_stage(db, job, version)

        plan_path = Path(get_settings().upload_root).parent / split_summary["plan_uri"]
        metadata_path = Path(get_settings().upload_root).parent / metadata_summary["metadata_uri"]
        plan_payload = json.loads(plan_path.read_text(encoding="utf-8"))
        metadata_payload = json.loads(metadata_path.read_text(encoding="utf-8"))

        assert split_summary["parent_chunk_count"] >= 1
        assert split_summary["child_chunk_count"] >= 2
        assert split_summary["total_chunk_count"] == split_summary["parent_chunk_count"] + split_summary["child_chunk_count"]
        assert plan_payload["parent_chunks"][0]["chunk_type"] == "PARENT"
        assert metadata_payload["child_chunks"][0]["chunk_type"] == "CHILD"
        assert metadata_payload["child_chunks"][0]["parent_chunk_index"] is not None
        assert metadata_payload["child_chunks"][0]["chunk_schema_version"] == "parent_child_test_v1"
        permission_scope = json.loads(metadata_payload["child_chunks"][0]["permission_scope_json"])
        assert permission_scope["tenant_id"] == "tenant-a"
        assert permission_scope["visibility_scope"] == "TENANT"


def test_run_next_index_job_with_chunk_handlers(parsing_client: TestClient) -> None:
    admin_token = login(parsing_client)
    me = parsing_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=me["user"]["id"], code="kb-chunk-worker")
    payload = upload_document(
        parsing_client,
        kb_id,
        admin_token,
        "policy.md",
        (
            "# 第一章 总则\n"
            "本制度适用于理财产品销售。客户适当性匹配、双录留痕、风险揭示、回访核验需要完整记录。\n"
            "## 第二章 销售要求\n"
            "销售人员需要核验客户身份、风险承受能力和产品风险等级一致性。\n"
        ).encode("utf-8"),
        "text/markdown",
    )

    handlers = _noop_handlers()
    handlers["PARSE_DOCUMENT"] = parse_document_stage
    handlers["CONTENT_CLEAN"] = clean_content_stage
    handlers["SECTION_STRUCT"] = section_struct_stage
    handlers["CHUNK_SPLIT"] = chunk_split_stage
    handlers["METADATA_BUILD"] = metadata_build_stage

    with get_session_factory()() as db:
        result = run_next_index_job(
            db,
            worker_id="worker-chunk-build",
            stage_handlers=handlers,
            now=datetime(2026, 6, 24, 11, 0, 0),
        )
        assert result is not None
        assert result.status == "SUCCEEDED"

    with get_session_factory()() as db:
        job = db.scalar(select(KnowledgeIndexJob).where(KnowledgeIndexJob.job_id == payload["job_id"]))
        metadata_stage = db.scalar(
            select(KnowledgeIndexJobStage).where(
                KnowledgeIndexJobStage.job_id == job.id,
                KnowledgeIndexJobStage.stage_name == "METADATA_BUILD",
            )
        )
        assert metadata_stage is not None
        payload_json = json.loads(metadata_stage.output_summary)
        metadata_path = Path(get_settings().upload_root).parent / payload_json["metadata_uri"]
        metadata_payload = json.loads(metadata_path.read_text(encoding="utf-8"))
        assert payload_json["total_chunk_count"] >= 3
        assert len(metadata_payload["parent_chunks"]) >= 1
        assert len(metadata_payload["child_chunks"]) >= 2


def test_metadata_build_applies_section_and_chunk_diff(parsing_client: TestClient) -> None:
    admin_token = login(parsing_client)
    me = parsing_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=me["user"]["id"], code="kb-diff")

    first_payload = upload_document(
        parsing_client,
        kb_id,
        admin_token,
        "policy.md",
        (
            "# 第一章 总则\n"
            "本制度适用于理财产品销售。客户适当性匹配、双录留痕、风险揭示、回访核验需要完整记录。\n"
            "## 第二章 销售要求\n"
            "销售人员需要核验客户身份、风险承受能力和产品风险等级一致性。\n"
        ).encode("utf-8"),
        "text/markdown",
    )

    with get_session_factory()() as db:
        job = db.scalar(select(KnowledgeIndexJob).where(KnowledgeIndexJob.job_id == first_payload["job_id"]))
        version = db.get(KnowledgeDocumentVersion, first_payload["document_version_id"])
        assert job is not None
        assert version is not None

        parse_document_stage(db, job, version)
        section_struct_stage(db, job, version)
        split_summary = chunk_split_stage(db, job, version)
        chunk_stage = next(stage for stage in job.stages if stage.stage_name == "CHUNK_SPLIT")
        chunk_stage.output_summary = json.dumps(split_summary, ensure_ascii=False)
        db.commit()

        metadata_summary = metadata_build_stage(db, job, version)
        metadata_path = Path(get_settings().upload_root).parent / metadata_summary["metadata_uri"]
        metadata_payload = json.loads(metadata_path.read_text(encoding="utf-8"))
        persist_chunk_manifests(db, version, metadata_payload)
        db.commit()

    second_payload = upload_document(
        parsing_client,
        kb_id,
        admin_token,
        "policy.md",
        (
            "# 第一章 总则\n"
            "本制度适用于理财产品销售。客户适当性匹配、双录留痕、风险揭示、回访核验需要完整记录。\n"
            "新增要求：销售前必须再次确认客户风险等级是否发生变化。\n"
            "## 第二章 销售要求\n"
            "销售人员需要核验客户身份、风险承受能力和产品风险等级一致性。\n"
        ).encode("utf-8"),
        "text/markdown",
    )

    with get_session_factory()() as db:
        job = db.scalar(select(KnowledgeIndexJob).where(KnowledgeIndexJob.job_id == second_payload["job_id"]))
        version = db.get(KnowledgeDocumentVersion, second_payload["document_version_id"])
        assert job is not None
        assert version is not None

        parse_document_stage(db, job, version)
        section_struct_stage(db, job, version)
        split_summary = chunk_split_stage(db, job, version)
        chunk_stage = next(stage for stage in job.stages if stage.stage_name == "CHUNK_SPLIT")
        chunk_stage.output_summary = json.dumps(split_summary, ensure_ascii=False)
        db.commit()

        metadata_summary = metadata_build_stage(db, job, version)
        metadata_path = Path(get_settings().upload_root).parent / metadata_summary["metadata_uri"]
        metadata_payload = json.loads(metadata_path.read_text(encoding="utf-8"))

        assert metadata_summary["previous_document_version_id"] == first_payload["document_version_id"]
        assert metadata_summary["section_diff_stats"]["UNCHANGED"] >= 1
        assert metadata_summary["section_diff_stats"]["MODIFIED"] >= 1
        assert metadata_summary["chunk_diff_stats"]["UNCHANGED"] >= 1
        assert metadata_summary["chunk_diff_stats"]["REUSED"] >= 1
        assert metadata_summary["chunk_diff_stats"]["REEMBED"] >= 1
        assert any(item["diff_status"] == "UNCHANGED" for item in metadata_payload["child_chunks"])
        assert any(item["diff_status"] in {"ADDED", "MODIFIED"} for item in metadata_payload["child_chunks"])


def test_embedding_stage_only_encodes_reembed_chunks(
    monkeypatch: pytest.MonkeyPatch, parsing_client: TestClient
) -> None:
    admin_token = login(parsing_client)
    me = parsing_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=me["user"]["id"], code="kb-embedding")

    first_payload = upload_document(
        parsing_client,
        kb_id,
        admin_token,
        "policy.md",
        (
            "# 第一章 总则\n"
            "本制度适用于理财产品销售。客户适当性匹配、双录留痕、风险揭示、回访核验需要完整记录。\n"
            "## 第二章 销售要求\n"
            "销售人员需要核验客户身份、风险承受能力和产品风险等级一致性。\n"
        ).encode("utf-8"),
        "text/markdown",
    )

    with get_session_factory()() as db:
        job = db.scalar(select(KnowledgeIndexJob).where(KnowledgeIndexJob.job_id == first_payload["job_id"]))
        version = db.get(KnowledgeDocumentVersion, first_payload["document_version_id"])
        assert job is not None
        assert version is not None
        parse_document_stage(db, job, version)
        section_struct_stage(db, job, version)
        split_summary = chunk_split_stage(db, job, version)
        chunk_stage = next(stage for stage in job.stages if stage.stage_name == "CHUNK_SPLIT")
        chunk_stage.output_summary = json.dumps(split_summary, ensure_ascii=False)
        db.commit()
        metadata_summary = metadata_build_stage(db, job, version)
        metadata_path = Path(get_settings().upload_root).parent / metadata_summary["metadata_uri"]
        metadata_payload = json.loads(metadata_path.read_text(encoding="utf-8"))
        persist_chunk_manifests(db, version, metadata_payload)
        db.commit()

    second_payload = upload_document(
        parsing_client,
        kb_id,
        admin_token,
        "policy.md",
        (
            "# 第一章 总则\n"
            "本制度适用于理财产品销售。客户适当性匹配、双录留痕、风险揭示、回访核验需要完整记录。\n"
            "新增要求：销售前必须再次确认客户风险等级是否发生变化。\n"
            "## 第二章 销售要求\n"
            "销售人员需要核验客户身份、风险承受能力和产品风险等级一致性。\n"
        ).encode("utf-8"),
        "text/markdown",
    )

    captured_texts: list[str] = []

    def fake_encode_texts(texts: list[str]) -> list[list[float]]:
        captured_texts.extend(texts)
        return [[float(index), float(index) + 0.5] for index, _ in enumerate(texts, start=1)]

    monkeypatch.setattr("app.documents.stage_handlers.encode_texts", fake_encode_texts)

    with get_session_factory()() as db:
        job = db.scalar(select(KnowledgeIndexJob).where(KnowledgeIndexJob.job_id == second_payload["job_id"]))
        version = db.get(KnowledgeDocumentVersion, second_payload["document_version_id"])
        assert job is not None
        assert version is not None
        parse_document_stage(db, job, version)
        section_struct_stage(db, job, version)
        split_summary = chunk_split_stage(db, job, version)
        chunk_stage = next(stage for stage in job.stages if stage.stage_name == "CHUNK_SPLIT")
        chunk_stage.output_summary = json.dumps(split_summary, ensure_ascii=False)
        db.commit()
        metadata_summary = metadata_build_stage(db, job, version)
        metadata_stage_row = next(stage for stage in job.stages if stage.stage_name == "METADATA_BUILD")
        metadata_stage_row.output_summary = json.dumps(metadata_summary, ensure_ascii=False)
        db.commit()

        embedding_summary = embedding_stage(db, job, version)
        embedding_path = Path(get_settings().upload_root).parent / embedding_summary["embedding_uri"]
        embedding_payload = json.loads(embedding_path.read_text(encoding="utf-8"))

        assert embedding_summary["embedded_chunk_count"] == len(captured_texts)
        assert embedding_summary["reused_chunk_count"] >= 1
        assert embedding_summary["embedded_chunk_count"] >= 1
        assert any(item.get("dense_vector") is None for item in embedding_payload["child_chunks"])
        assert any(item.get("dense_vector") for item in embedding_payload["child_chunks"])


def test_milvus_index_stage_creates_hybrid_schema_and_inserts_chunks(
    monkeypatch: pytest.MonkeyPatch, parsing_client: TestClient
) -> None:
    admin_token = login(parsing_client)
    me = parsing_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=me["user"]["id"], code="kb-milvus")

    first_payload = upload_document(
        parsing_client,
        kb_id,
        admin_token,
        "policy.md",
        (
            "# 第一章 总则\n"
            "本制度适用于理财产品销售。客户适当性匹配、双录留痕、风险揭示、回访核验需要完整记录。\n"
            "## 第二章 销售要求\n"
            "销售人员需要核验客户身份、风险承受能力和产品风险等级一致性。\n"
        ).encode("utf-8"),
        "text/markdown",
    )

    with get_session_factory()() as db:
        job = db.scalar(select(KnowledgeIndexJob).where(KnowledgeIndexJob.job_id == first_payload["job_id"]))
        version = db.get(KnowledgeDocumentVersion, first_payload["document_version_id"])
        assert job is not None
        assert version is not None
        parse_document_stage(db, job, version)
        section_struct_stage(db, job, version)
        split_summary = chunk_split_stage(db, job, version)
        chunk_stage = next(stage for stage in job.stages if stage.stage_name == "CHUNK_SPLIT")
        chunk_stage.output_summary = json.dumps(split_summary, ensure_ascii=False)
        db.commit()
        metadata_summary = metadata_build_stage(db, job, version)
        metadata_path = Path(get_settings().upload_root).parent / metadata_summary["metadata_uri"]
        metadata_payload = json.loads(metadata_path.read_text(encoding="utf-8"))
        persist_chunk_manifests(db, version, metadata_payload)
        db.commit()

    second_payload = upload_document(
        parsing_client,
        kb_id,
        admin_token,
        "policy.md",
        (
            "# 第一章 总则\n"
            "本制度适用于理财产品销售。客户适当性匹配、双录留痕、风险揭示、回访核验需要完整记录。\n"
            "新增要求：销售前必须再次确认客户风险等级是否发生变化。\n"
            "## 第二章 销售要求\n"
            "销售人员需要核验客户身份、风险承受能力和产品风险等级一致性。\n"
        ).encode("utf-8"),
        "text/markdown",
    )

    class FakeMilvusClient:
        def __init__(self):
            self.collections = {}
            self.partitions = set()
            self.inserted = []
            self.deleted = []

        def has_collection(self, collection_name):
            return collection_name in self.collections

        def create_collection(self, collection_name, schema, index_params):
            self.collections[collection_name] = {"schema": schema, "index_params": index_params}

        def has_partition(self, collection_name, partition_name):
            return (collection_name, partition_name) in self.partitions

        def create_partition(self, collection_name, partition_name):
            self.partitions.add((collection_name, partition_name))

        def insert(self, collection_name, data, partition_name=""):
            self.inserted.append((collection_name, partition_name, data))
            return {"insert_count": len(data)}

        def delete(self, collection_name, ids=None, timeout=None, filter=None, partition_name="", **kwargs):
            self.deleted.append((collection_name, partition_name, filter))
            return {"delete_count": 1}

    fake_client = FakeMilvusClient()

    monkeypatch.setattr(
        "app.documents.stage_handlers.encode_texts",
        lambda texts: [[float(index), float(index) + 0.1] for index, _ in enumerate(texts, start=1)],
    )
    monkeypatch.setattr(
        "app.documents.stage_handlers.encode_sparse_texts",
        lambda texts: [{index: 1.0} for index, _ in enumerate(texts, start=1)],
    )
    monkeypatch.setattr("app.documents.stage_handlers.get_milvus_client", lambda: fake_client)

    with get_session_factory()() as db:
        job = db.scalar(select(KnowledgeIndexJob).where(KnowledgeIndexJob.job_id == second_payload["job_id"]))
        version = db.get(KnowledgeDocumentVersion, second_payload["document_version_id"])
        assert job is not None
        assert version is not None
        parse_document_stage(db, job, version)
        section_struct_stage(db, job, version)
        split_summary = chunk_split_stage(db, job, version)
        chunk_stage = next(stage for stage in job.stages if stage.stage_name == "CHUNK_SPLIT")
        chunk_stage.output_summary = json.dumps(split_summary, ensure_ascii=False)
        db.commit()

        metadata_summary = metadata_build_stage(db, job, version)
        metadata_stage_row = next(stage for stage in job.stages if stage.stage_name == "METADATA_BUILD")
        metadata_stage_row.output_summary = json.dumps(metadata_summary, ensure_ascii=False)
        db.commit()

        embedding_summary = embedding_stage(db, job, version)
        embedding_stage_row = next(stage for stage in job.stages if stage.stage_name == "EMBEDDING")
        embedding_stage_row.output_summary = json.dumps(embedding_summary, ensure_ascii=False)
        db.commit()

        milvus_summary = milvus_index_stage(db, job, version)
        payload_path = Path(get_settings().upload_root).parent / milvus_summary["milvus_uri"]
        milvus_payload = json.loads(payload_path.read_text(encoding="utf-8"))

        assert milvus_summary["inserted_chunk_count"] >= 3
        assert milvus_summary["fallback_dense_count"] >= 1
        assert len(fake_client.collections) == 1
        collection = next(iter(fake_client.collections.values()))
        field_map = {field["name"]: field for field in collection["schema"].to_dict()["fields"]}
        field_names = list(field_map)
        assert "dense_vector" in field_names
        assert "sparse_vector" in field_names
        assert field_map["chunk_text"]["params"]["enable_analyzer"] is True
        assert field_map["chunk_text"]["params"]["analyzer_params"] == '{"tokenizer":"jieba"}'
        assert len(fake_client.inserted) == 1
        inserted_entities = fake_client.inserted[0][2]
        assert all("dense_vector" in item for item in inserted_entities)
        assert all("sparse_vector" in item for item in inserted_entities)
        assert all(item["tenant_id"] == "tenant-a" for item in inserted_entities)
        assert all(item["document_version_id"] == second_payload["document_version_id"] for item in inserted_entities)
        assert all("permission_scope" in item and item["permission_scope"]["tenant_id"] == "tenant-a" for item in inserted_entities)
        assert any(item.get("milvus_entity_id") for item in milvus_payload["child_chunks"])


def _prepare_fake_milvus_pipeline(monkeypatch: pytest.MonkeyPatch):
    class FakeMilvusClient:
        def __init__(self):
            self.collections = {}
            self.partitions = set()
            self.inserted = []
            self.deleted = []

        def has_collection(self, collection_name):
            return collection_name in self.collections

        def create_collection(self, collection_name, schema, index_params):
            self.collections[collection_name] = {"schema": schema, "index_params": index_params}

        def has_partition(self, collection_name, partition_name):
            return (collection_name, partition_name) in self.partitions

        def create_partition(self, collection_name, partition_name):
            self.partitions.add((collection_name, partition_name))

        def insert(self, collection_name, data, partition_name=""):
            self.inserted.append((collection_name, partition_name, data))
            return {"insert_count": len(data)}

        def delete(self, collection_name, ids=None, timeout=None, filter=None, partition_name="", **kwargs):
            self.deleted.append((collection_name, partition_name, filter))
            return {"delete_count": 1}

    fake_client = FakeMilvusClient()
    monkeypatch.setattr(
        "app.documents.stage_handlers.encode_texts",
        lambda texts: [[float(index), float(index) + 0.1] for index, _ in enumerate(texts, start=1)],
    )
    monkeypatch.setattr(
        "app.documents.stage_handlers.encode_sparse_texts",
        lambda texts: [{index: 1.0} for index, _ in enumerate(texts, start=1)],
    )
    monkeypatch.setattr("app.documents.stage_handlers.get_milvus_client", lambda: fake_client)
    return fake_client


def test_mysql_commit_stage_persists_chunk_manifest_and_updates_version(
    monkeypatch: pytest.MonkeyPatch, parsing_client: TestClient
) -> None:
    admin_token = login(parsing_client)
    me = parsing_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=me["user"]["id"], code="kb-mysql-commit")
    payload = upload_document(
        parsing_client,
        kb_id,
        admin_token,
        "policy.md",
        (
            "# 第一章 总则\n"
            "本制度适用于理财产品销售。客户适当性匹配、双录留痕、风险揭示、回访核验需要完整记录。\n"
            "## 第二章 销售要求\n"
            "销售人员需要核验客户身份、风险承受能力和产品风险等级一致性。\n"
        ).encode("utf-8"),
        "text/markdown",
    )

    _prepare_fake_milvus_pipeline(monkeypatch)

    with get_session_factory()() as db:
        job = db.scalar(select(KnowledgeIndexJob).where(KnowledgeIndexJob.job_id == payload["job_id"]))
        version = db.get(KnowledgeDocumentVersion, payload["document_version_id"])
        assert job is not None
        assert version is not None

        parse_document_stage(db, job, version)
        section_struct_stage(db, job, version)
        split_summary = chunk_split_stage(db, job, version)
        next(stage for stage in job.stages if stage.stage_name == "CHUNK_SPLIT").output_summary = json.dumps(
            split_summary, ensure_ascii=False
        )
        db.commit()

        metadata_summary = metadata_build_stage(db, job, version)
        next(stage for stage in job.stages if stage.stage_name == "METADATA_BUILD").output_summary = json.dumps(
            metadata_summary, ensure_ascii=False
        )
        db.commit()

        embedding_summary = embedding_stage(db, job, version)
        next(stage for stage in job.stages if stage.stage_name == "EMBEDDING").output_summary = json.dumps(
            embedding_summary, ensure_ascii=False
        )
        db.commit()

        milvus_summary = milvus_index_stage(db, job, version)
        next(stage for stage in job.stages if stage.stage_name == "MILVUS_INDEX").output_summary = json.dumps(
            milvus_summary, ensure_ascii=False
        )
        db.commit()

        mysql_summary = mysql_commit_stage(db, job, version)
        db.commit()

        manifests = list(
            db.scalars(
                select(KnowledgeChunkManifest)
                .where(KnowledgeChunkManifest.document_version_id == version.id)
                .order_by(KnowledgeChunkManifest.chunk_type.asc(), KnowledgeChunkManifest.chunk_index.asc())
            )
        )
        assert mysql_summary["manifest_chunk_count"] == len(manifests)
        assert mysql_summary["manifest_chunk_count"] >= 3
        assert version.chunk_count == len(manifests)
        assert version.indexed_at is not None
        assert any(item.parent_chunk_id is not None for item in manifests if item.chunk_type == "CHILD")
        assert all(item.milvus_entity_id for item in manifests)


def test_run_next_index_job_with_mysql_commit_stage(
    monkeypatch: pytest.MonkeyPatch, parsing_client: TestClient
) -> None:
    admin_token = login(parsing_client)
    me = parsing_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=me["user"]["id"], code="kb-worker-mysql-commit")
    payload = upload_document(
        parsing_client,
        kb_id,
        admin_token,
        "policy.md",
        (
            "# 第一章 总则\n"
            "本制度适用于理财产品销售。客户适当性匹配、双录留痕、风险揭示、回访核验需要完整记录。\n"
            "## 第二章 销售要求\n"
            "销售人员需要核验客户身份、风险承受能力和产品风险等级一致性。\n"
        ).encode("utf-8"),
        "text/markdown",
    )

    _prepare_fake_milvus_pipeline(monkeypatch)

    handlers = _noop_handlers()
    handlers["PARSE_DOCUMENT"] = parse_document_stage
    handlers["CONTENT_CLEAN"] = clean_content_stage
    handlers["SECTION_STRUCT"] = section_struct_stage
    handlers["CHUNK_SPLIT"] = chunk_split_stage
    handlers["METADATA_BUILD"] = metadata_build_stage
    handlers["EMBEDDING"] = embedding_stage
    handlers["MILVUS_INDEX"] = milvus_index_stage
    handlers["MYSQL_COMMIT"] = mysql_commit_stage

    with get_session_factory()() as db:
        result = run_next_index_job(
            db,
            worker_id="worker-mysql-commit",
            stage_handlers=handlers,
            now=datetime(2026, 6, 24, 12, 0, 0),
        )
        assert result is not None
        assert result.status == "SUCCEEDED"

    with get_session_factory()() as db:
        version = db.get(KnowledgeDocumentVersion, payload["document_version_id"])
        manifests = list(
            db.scalars(
                select(KnowledgeChunkManifest).where(KnowledgeChunkManifest.document_version_id == payload["document_version_id"])
            )
        )
        mysql_stage = db.scalar(
            select(KnowledgeIndexJobStage).where(
                KnowledgeIndexJobStage.document_version_id == payload["document_version_id"],
                KnowledgeIndexJobStage.stage_name == "MYSQL_COMMIT",
            )
        )
        assert version is not None
        assert version.chunk_count == len(manifests)
        assert version.indexed_at is not None
        assert len(manifests) >= 3
        assert mysql_stage is not None
        assert json.loads(mysql_stage.output_summary)["manifest_chunk_count"] == len(manifests)


def test_mysql_commit_failed_triggers_cleanup_and_retry(
    monkeypatch: pytest.MonkeyPatch, parsing_client: TestClient
) -> None:
    from sqlalchemy.orm import Session as SASession

    admin_token = login(parsing_client)
    me = parsing_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=me["user"]["id"], code="kb-mysql-compensation")
    payload = upload_document(
        parsing_client,
        kb_id,
        admin_token,
        "policy.md",
        (
            "# 第一章 总则\n"
            "本制度适用于理财产品销售。客户适当性匹配、双录留痕、风险揭示、回访核验需要完整记录。\n"
            "## 第二章 销售要求\n"
            "销售人员需要核验客户身份、风险承受能力和产品风险等级一致性。\n"
        ).encode("utf-8"),
        "text/markdown",
    )

    fake_client = _prepare_fake_milvus_pipeline(monkeypatch)
    original_commit = SASession.commit

    def flaky_commit(self):
        if self.info.get("fail_mysql_commit_once"):
            mysql_stage_ready = any(
                isinstance(obj, KnowledgeIndexJobStage)
                and obj.stage_name == "MYSQL_COMMIT"
                and obj.status == "SUCCEEDED"
                for obj in list(self.identity_map.values()) + list(self.new)
            )
            if mysql_stage_ready:
                self.info["fail_mysql_commit_once"] = False
                raise RuntimeError("simulated mysql commit failure")
        return original_commit(self)

    monkeypatch.setattr(SASession, "commit", flaky_commit)

    handlers = _noop_handlers()
    handlers["PARSE_DOCUMENT"] = parse_document_stage
    handlers["CONTENT_CLEAN"] = clean_content_stage
    handlers["SECTION_STRUCT"] = section_struct_stage
    handlers["CHUNK_SPLIT"] = chunk_split_stage
    handlers["METADATA_BUILD"] = metadata_build_stage
    handlers["EMBEDDING"] = embedding_stage
    handlers["MILVUS_INDEX"] = milvus_index_stage
    handlers["MYSQL_COMMIT"] = mysql_commit_stage

    with get_session_factory()() as db:
        db.info["fail_mysql_commit_once"] = True
        result = run_next_index_job(
            db,
            worker_id="worker-mysql-fail",
            stage_handlers=handlers,
            now=datetime(2026, 6, 24, 12, 30, 0),
        )
        assert result is not None
        assert result.status == "MYSQL_COMMIT_FAILED"

    with get_session_factory()() as db:
        job = db.scalar(select(KnowledgeIndexJob).where(KnowledgeIndexJob.job_id == payload["job_id"]))
        mysql_stage = db.scalar(
            select(KnowledgeIndexJobStage).where(
                KnowledgeIndexJobStage.job_id == job.id,
                KnowledgeIndexJobStage.stage_name == "MYSQL_COMMIT",
            )
        )
        manifests = list(
            db.scalars(
                select(KnowledgeChunkManifest).where(KnowledgeChunkManifest.document_version_id == payload["document_version_id"])
            )
        )
        assert job is not None
        assert mysql_stage is not None
        assert job.status == "MYSQL_COMMIT_FAILED"
        assert mysql_stage.status == "FAILED"
        assert len(manifests) == 0

    with get_session_factory()() as db:
        result = run_next_index_job(
            db,
            worker_id="worker-mysql-retry",
            stage_handlers=handlers,
            now=datetime(2026, 6, 24, 12, 35, 0),
        )
        assert result is not None
        assert result.status == "SUCCEEDED"

    with get_session_factory()() as db:
        job = db.scalar(select(KnowledgeIndexJob).where(KnowledgeIndexJob.job_id == payload["job_id"]))
        version = db.get(KnowledgeDocumentVersion, payload["document_version_id"])
        manifests = list(
            db.scalars(
                select(KnowledgeChunkManifest).where(KnowledgeChunkManifest.document_version_id == payload["document_version_id"])
            )
        )
        assert job is not None
        assert version is not None
        assert job.status == "SUCCEEDED"
        assert version.chunk_count == len(manifests)
        assert len(manifests) >= 3
        assert fake_client.deleted


def _build_indexing_handlers():
    handlers = _noop_handlers()
    handlers["PARSE_DOCUMENT"] = parse_document_stage
    handlers["OCR_RECOGNIZE"] = ocr_recognize_stage
    handlers["CONTENT_CLEAN"] = clean_content_stage
    handlers["SECTION_STRUCT"] = section_struct_stage
    handlers["CHUNK_SPLIT"] = chunk_split_stage
    handlers["METADATA_BUILD"] = metadata_build_stage
    handlers["EMBEDDING"] = embedding_stage
    handlers["MILVUS_INDEX"] = milvus_index_stage
    handlers["MYSQL_COMMIT"] = mysql_commit_stage
    handlers["HARNESS_EVAL"] = harness_eval_stage
    return handlers


def test_harness_eval_passes_and_marks_version_staged(
    monkeypatch: pytest.MonkeyPatch, parsing_client: TestClient
) -> None:
    admin_token = login(parsing_client)
    me = parsing_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=me["user"]["id"], code="kb-harness-pass")
    payload = upload_document(
        parsing_client,
        kb_id,
        admin_token,
        "policy.md",
        (
            "# 第一章 总则\n"
            "本制度适用于理财产品销售。客户适当性匹配、双录留痕、风险揭示、回访核验需要完整记录。"
            "销售前应核对客户风险等级、产品风险等级、冷静期和双录要求，避免误导销售。\n"
            "## 第二章 销售要求\n"
            "销售人员需要核验客户身份、风险承受能力、产品风险等级一致性，并保留回访和风险揭示记录。"
            "系统需要保存适当性匹配结论、关键日期、禁止销售场景和例外审批路径。\n"
        ).encode("utf-8"),
        "text/markdown",
    )

    _prepare_fake_milvus_pipeline(monkeypatch)
    monkeypatch.setattr("app.documents.stage_handlers._is_low_quality_chunk", lambda _chunk: False)
    handlers = _build_indexing_handlers()

    with get_session_factory()() as db:
        result = run_next_index_job(
            db,
            worker_id="worker-harness-pass",
            stage_handlers=handlers,
            now=datetime(2026, 6, 24, 13, 0, 0),
        )
        assert result is not None
        assert result.status == "SUCCEEDED"

    with get_session_factory()() as db:
        version = db.get(KnowledgeDocumentVersion, payload["document_version_id"])
        quality = db.scalar(
            select(KnowledgeQualityGateResult).where(
                KnowledgeQualityGateResult.document_version_id == payload["document_version_id"]
            )
        )
        diff_audit = db.scalar(
            select(KnowledgeDiffAudit).where(KnowledgeDiffAudit.document_version_id == payload["document_version_id"])
        )
        harness = db.scalar(
            select(KnowledgeHarnessRun).where(KnowledgeHarnessRun.document_version_id == payload["document_version_id"])
        )
        assert version is not None
        assert quality is not None
        assert diff_audit is not None
        assert harness is not None
        assert version.status == "STAGED"
        assert version.staged_at is not None
        assert version.quality_gate_result == "PASS"
        assert quality.gate_result == "PASS"
        assert harness.status == "PASSED"
        assert diff_audit.chunk_reused_count >= 0


def test_ocr_pdf_document_can_complete_indexing_pipeline(
    monkeypatch: pytest.MonkeyPatch, parsing_client: TestClient
) -> None:
    admin_token = login(parsing_client)
    me = parsing_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=me["user"]["id"], code="kb-ocr-pdf-pass")
    payload = upload_document(
        parsing_client,
        kb_id,
        admin_token,
        "scan.pdf",
        create_blank_pdf_bytes(),
        "application/pdf",
    )

    fake_result = OcrResult(
        pages=[
            OcrPage(
                page_no=1,
                lines=[
                    OcrLine(text="第一章 总则", confidence=0.99),
                    OcrLine(
                        text="本制度适用于理财产品销售，客户适当性、双录留痕、风险揭示和回访核验均应完整记录。",
                        confidence=0.99,
                    ),
                    OcrLine(text="第二章 销售要求", confidence=0.99),
                    OcrLine(
                        text="销售人员需要核验客户身份、风险承受能力、产品风险等级一致性，并保留回访和风险揭示记录。",
                        confidence=0.99,
                    ),
                ],
            )
        ],
        avg_confidence=0.99,
        low_conf_line_ratio=0.0,
        blank_page_ratio=0.0,
        sensitive_hit_count=0,
        sensitive_low_confidence_hits=0,
        risk_level=OCR_RISK_MEDIUM,
        blocked_reason="",
    )
    monkeypatch.setattr("app.documents.stage_handlers.run_pdf_ocr", lambda _path: fake_result)
    _prepare_fake_milvus_pipeline(monkeypatch)
    monkeypatch.setattr("app.documents.stage_handlers._is_low_quality_chunk", lambda _chunk: False)
    handlers = _build_indexing_handlers()

    with get_session_factory()() as db:
        result = run_next_index_job(
            db,
            worker_id="worker-ocr-pdf-pass",
            stage_handlers=handlers,
            now=datetime(2026, 6, 24, 13, 5, 0),
        )
        assert result is not None
        assert result.status == "SUCCEEDED"

    with get_session_factory()() as db:
        version = db.get(KnowledgeDocumentVersion, payload["document_version_id"])
        quality = db.scalar(
            select(KnowledgeQualityGateResult).where(
                KnowledgeQualityGateResult.document_version_id == payload["document_version_id"]
            )
        )
        job = db.scalar(select(KnowledgeIndexJob).where(KnowledgeIndexJob.job_id == payload["job_id"]))
        assert version is not None
        assert quality is not None
        assert job is not None
        assert version.parse_mode == "OCR"
        assert version.status == "STAGED"
        assert version.quality_gate_result == "PASS"
        assert quality.gate_result == "PASS"
        assert job.status == "SUCCEEDED"


def test_harness_eval_warns_and_waits_for_review(
    monkeypatch: pytest.MonkeyPatch, parsing_client: TestClient
) -> None:
    admin_token = login(parsing_client)
    me = parsing_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=me["user"]["id"], code="kb-harness-warn")
    payload = upload_document(
        parsing_client,
        kb_id,
        admin_token,
        "policy.md",
        (
            "# 第一章 总则\n"
            "短句。\n"
            "## 第二章 销售要求\n"
            "再短一点。\n"
        ).encode("utf-8"),
        "text/markdown",
    )

    _prepare_fake_milvus_pipeline(monkeypatch)
    handlers = _build_indexing_handlers()

    with get_session_factory()() as db:
        result = run_next_index_job(
            db,
            worker_id="worker-harness-warn",
            stage_handlers=handlers,
            now=datetime(2026, 6, 24, 13, 10, 0),
        )
        assert result is not None
        assert result.status == "WAITING_REVIEW"

    with get_session_factory()() as db:
        job = db.scalar(select(KnowledgeIndexJob).where(KnowledgeIndexJob.job_id == payload["job_id"]))
        version = db.get(KnowledgeDocumentVersion, payload["document_version_id"])
        quality = db.scalar(
            select(KnowledgeQualityGateResult).where(
                KnowledgeQualityGateResult.document_version_id == payload["document_version_id"]
            )
        )
        harness = db.scalar(
            select(KnowledgeHarnessRun).where(KnowledgeHarnessRun.document_version_id == payload["document_version_id"])
        )
        assert job is not None
        assert version is not None
        assert quality is not None
        assert harness is not None
        assert job.status == "WAITING_REVIEW"
        assert version.status == "INDEXING"
        assert version.staged_at is None
        assert version.review_status == "PENDING"
        assert version.quality_gate_result == "WARN"
        assert quality.gate_result == "WARN"
        assert harness.status == "PENDING"


def test_harness_eval_warns_on_faq_duplicate_ratio(
    monkeypatch: pytest.MonkeyPatch, parsing_client: TestClient
) -> None:
    admin_token = login(parsing_client)
    me = parsing_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=me["user"]["id"], code="kb-harness-faq-duplicate")
    payload = upload_document(
        parsing_client,
        kb_id,
        admin_token,
        "faq.md",
        (
            "# 第一章 总则\n"
            "产品风险等级为R3，仅允许风险承受能力匹配的客户购买。\n"
            "## FAQ\n"
            "Q: 产品风险等级是多少？\n"
            "A: R3。\n"
            "Q: 产品风险等级是多少？\n"
            "A: R3。\n"
        ).encode("utf-8"),
        "text/markdown",
    )

    _prepare_fake_milvus_pipeline(monkeypatch)
    monkeypatch.setattr("app.documents.stage_handlers._is_low_quality_chunk", lambda _chunk: False)
    handlers = _build_indexing_handlers()

    with get_session_factory()() as db:
        result = run_next_index_job(
            db,
            worker_id="worker-harness-faq-duplicate",
            stage_handlers=handlers,
            now=datetime(2026, 6, 24, 13, 15, 0),
        )
        assert result is not None
        assert result.status == "WAITING_REVIEW"

    with get_session_factory()() as db:
        job = db.scalar(select(KnowledgeIndexJob).where(KnowledgeIndexJob.job_id == payload["job_id"]))
        quality = db.scalar(
            select(KnowledgeQualityGateResult).where(
                KnowledgeQualityGateResult.document_version_id == payload["document_version_id"]
            )
        )
        assert job is not None
        assert quality is not None
        issue_summary = json.loads(quality.issue_summary_json)
        assert job.status == "WAITING_REVIEW"
        assert quality.gate_result == "WARN"
        assert float(quality.faq_duplicate_ratio) > 0.05
        assert float(quality.faq_empty_ratio) == 0.0
        assert "FAQ_DUPLICATE_RATIO_HIGH" in issue_summary["issue_codes"]


def test_harness_eval_blocks_on_faq_body_conflict_and_keeps_audit(
    monkeypatch: pytest.MonkeyPatch, parsing_client: TestClient
) -> None:
    admin_token = login(parsing_client)
    me = parsing_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=me["user"]["id"], code="kb-harness-faq-conflict")
    payload = upload_document(
        parsing_client,
        kb_id,
        admin_token,
        "faq-conflict.md",
        (
            "# 第一章 总则\n"
            "产品风险等级为R3，禁止向风险承受能力低于R3的客户销售。\n"
            "## FAQ\n"
            "Q: 产品风险等级是多少？\n"
            "A: R2，可以向R1客户销售。\n"
        ).encode("utf-8"),
        "text/markdown",
    )

    _prepare_fake_milvus_pipeline(monkeypatch)
    monkeypatch.setattr("app.documents.stage_handlers._is_low_quality_chunk", lambda _chunk: False)
    handlers = _build_indexing_handlers()

    with get_session_factory()() as db:
        result = run_next_index_job(
            db,
            worker_id="worker-harness-faq-conflict",
            stage_handlers=handlers,
            now=datetime(2026, 6, 24, 13, 18, 0),
        )
        assert result is not None
        assert result.status == JOB_STATUS_DEAD_LETTER

    with get_session_factory()() as db:
        job = db.scalar(select(KnowledgeIndexJob).where(KnowledgeIndexJob.job_id == payload["job_id"]))
        version = db.get(KnowledgeDocumentVersion, payload["document_version_id"])
        quality = db.scalar(
            select(KnowledgeQualityGateResult).where(
                KnowledgeQualityGateResult.document_version_id == payload["document_version_id"]
            )
        )
        diff_audit = db.scalar(
            select(KnowledgeDiffAudit).where(KnowledgeDiffAudit.document_version_id == payload["document_version_id"])
        )
        assert job is not None
        assert version is not None
        assert quality is not None
        assert diff_audit is not None
        issue_summary = json.loads(quality.issue_summary_json)
        assert job.status == JOB_STATUS_DEAD_LETTER
        assert version.status == "INDEX_FAILED"
        assert quality.gate_result == "BLOCK"
        assert int(quality.faq_body_conflict_count) >= 1
        assert "FAQ_BODY_CONFLICT_BLOCKED" in issue_summary["issue_codes"]
        assert diff_audit.reason_code == "INCREMENTAL_DIFF_APPLIED"


@pytest.mark.parametrize(
    ("filename", "content", "mime_type"),
    [
        (
            "policy.docx",
            create_docx_bytes(
                [
                    "第一章 总则",
                    "本制度适用于理财产品销售，系统需要保存客户风险等级、产品风险等级、冷静期要求和双录记录。",
                    "第二章 销售要求",
                    "销售人员需要核验客户身份、风险承受能力和禁止销售场景，并留存回访结果。",
                ]
            ),
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ),
        (
            "policy.txt",
            (
                "第一章 总则\n"
                "本制度适用于理财产品销售，系统需要保存客户风险等级、产品风险等级、冷静期要求和双录记录。\n"
                "第二章 销售要求\n"
                "销售人员需要核验客户身份、风险承受能力和禁止销售场景，并留存回访结果。\n"
            ).encode("utf-8"),
            "text/plain",
        ),
    ],
    ids=["docx", "txt"],
)
def test_word_and_text_documents_can_complete_indexing_pipeline(
    monkeypatch: pytest.MonkeyPatch,
    parsing_client: TestClient,
    filename: str,
    content: bytes,
    mime_type: str,
) -> None:
    admin_token = login(parsing_client)
    me = parsing_client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()["data"]
    kb_id = seed_kb(tenant_id="tenant-a", created_by=me["user"]["id"], code=f"kb-{Path(filename).suffix[1:]}-full")
    payload = upload_document(
        parsing_client,
        kb_id,
        admin_token,
        filename,
        content,
        mime_type,
    )

    _prepare_fake_milvus_pipeline(monkeypatch)
    monkeypatch.setattr("app.documents.stage_handlers._is_low_quality_chunk", lambda _chunk: False)
    handlers = _build_indexing_handlers()

    with get_session_factory()() as db:
        result = run_next_index_job(
            db,
            worker_id=f"worker-{filename}",
            stage_handlers=handlers,
            now=datetime(2026, 6, 24, 13, 20, 0),
        )
        assert result is not None
        assert result.status == "SUCCEEDED"

    with get_session_factory()() as db:
        version = db.get(KnowledgeDocumentVersion, payload["document_version_id"])
        quality = db.scalar(
            select(KnowledgeQualityGateResult).where(
                KnowledgeQualityGateResult.document_version_id == payload["document_version_id"]
            )
        )
        assert version is not None
        assert quality is not None
        assert version.status == "STAGED"
        assert version.staged_at is not None
        assert quality.gate_result == "PASS"
