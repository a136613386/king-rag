from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class KnowledgeBase(Base):
    __tablename__ = "kb_knowledge_base"
    __table_args__ = (UniqueConstraint("tenant_id", "code", name="uq_kb_knowledge_base_tenant_code"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    code: Mapped[str] = mapped_column(String(128), nullable=False)
    business_domain: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    visibility_scope: Mapped[str] = mapped_column(String(32), nullable=False, default="TENANT")
    kb_type: Mapped[str] = mapped_column(String(32), nullable=False, default="DOCUMENT")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ENABLED", index=True)
    active_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    previous_active_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("sys_user.id"), nullable=False)
    updated_by: Mapped[int] = mapped_column(ForeignKey("sys_user.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), onupdate=func.now()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    documents: Mapped[list["KnowledgeDocument"]] = relationship(
        back_populates="knowledge_base",
        lazy="selectin",
    )
    versions: Mapped[list["KnowledgeBaseVersion"]] = relationship(
        back_populates="knowledge_base",
        lazy="selectin",
    )
    harness_eval_cases: Mapped[list["KnowledgeHarnessEvalCase"]] = relationship(
        back_populates="knowledge_base",
        lazy="selectin",
        order_by="KnowledgeHarnessEvalCase.case_id.asc()",
    )
    harness_runs: Mapped[list["KnowledgeHarnessRun"]] = relationship(
        back_populates="knowledge_base",
        lazy="selectin",
        order_by="KnowledgeHarnessRun.created_at.desc()",
    )


class KnowledgeDocument(Base):
    __tablename__ = "kb_document"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    kb_id: Mapped[int] = mapped_column(ForeignKey("kb_knowledge_base.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, default="UPLOAD")
    content_type: Mapped[str] = mapped_column(String(32), nullable=False, default="AUTO")
    latest_version_id: Mapped[int | None] = mapped_column(ForeignKey("kb_document_version.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ENABLED", index=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("sys_user.id"), nullable=False)
    updated_by: Mapped[int] = mapped_column(ForeignKey("sys_user.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), onupdate=func.now()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    knowledge_base: Mapped[KnowledgeBase] = relationship(back_populates="documents", lazy="selectin")
    versions: Mapped[list["KnowledgeDocumentVersion"]] = relationship(
        back_populates="document",
        foreign_keys="KnowledgeDocumentVersion.document_id",
        lazy="selectin",
        order_by="KnowledgeDocumentVersion.version_no.desc()",
    )
    latest_version: Mapped["KnowledgeDocumentVersion | None"] = relationship(
        foreign_keys=[latest_version_id],
        lazy="selectin",
    )


class KnowledgeDocumentVersion(Base):
    __tablename__ = "kb_document_version"
    __table_args__ = (UniqueConstraint("document_id", "version_no", name="uq_kb_document_version_doc_version"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    kb_id: Mapped[int] = mapped_column(ForeignKey("kb_knowledge_base.id"), nullable=False, index=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("kb_document.id"), nullable=False, index=True)
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    original_file_name: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    safe_file_name: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False, default="application/octet-stream")
    file_size: Mapped[int] = mapped_column(nullable=False, default=0)
    file_hash: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    storage_uri: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    duplicate_of_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("kb_document_version.id"), nullable=True
    )
    last_job_id: Mapped[int | None] = mapped_column(nullable=True, index=True)
    parse_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="DIRECT_TEXT")
    parser_name: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    parser_version: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    ocr_risk_level: Mapped[str] = mapped_column(String(32), nullable=False, default="N_A")
    quality_gate_result: Mapped[str] = mapped_column(String(32), nullable=False, default="N_A")
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="NOT_REQUIRED")
    parse_profile: Mapped[str] = mapped_column(String(32), nullable=False, default="AUTO")
    faq_pair_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    valid_faq_pair_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    faq_summary: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    indexed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    staged_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    chunk_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_by: Mapped[int] = mapped_column(ForeignKey("sys_user.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), onupdate=func.now()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    document: Mapped[KnowledgeDocument] = relationship(
        back_populates="versions",
        foreign_keys=[document_id],
        lazy="selectin",
    )
    harness_runs: Mapped[list["KnowledgeHarnessRun"]] = relationship(
        back_populates="document_version",
        lazy="selectin",
        order_by="KnowledgeHarnessRun.created_at.desc()",
    )
    duplicate_of_version: Mapped["KnowledgeDocumentVersion | None"] = relationship(
        remote_side=[id],
        lazy="selectin",
    )


class KnowledgeSectionManifest(Base):
    __tablename__ = "kb_section_manifest"
    __table_args__ = (
        UniqueConstraint(
            "document_version_id",
            "section_key",
            name="uq_kb_section_manifest_doc_version_key",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    kb_id: Mapped[int] = mapped_column(ForeignKey("kb_knowledge_base.id"), nullable=False, index=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("kb_document.id"), nullable=False, index=True)
    document_version_id: Mapped[int] = mapped_column(
        ForeignKey("kb_document_version.id"), nullable=False, index=True
    )
    section_key: Mapped[str] = mapped_column(String(128), nullable=False)
    parent_section_id: Mapped[int | None] = mapped_column(ForeignKey("kb_section_manifest.id"), nullable=True)
    previous_section_id: Mapped[int | None] = mapped_column(
        ForeignKey("kb_section_manifest.id"), nullable=True
    )
    level: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    order_no: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    title: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    section_path: Mapped[str] = mapped_column(String(1024), nullable=False, default="")
    page_start: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    page_end: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    char_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    token_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    section_hash: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    section_diff_status: Mapped[str] = mapped_column(String(32), nullable=False, default="ADDED")
    source_locator_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), onupdate=func.now()
    )


class KnowledgeChunkManifest(Base):
    __tablename__ = "kb_chunk_manifest"
    __table_args__ = (
        UniqueConstraint(
            "document_version_id",
            "chunk_type",
            "chunk_index",
            name="uq_kb_chunk_manifest_doc_version_type_index",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    kb_id: Mapped[int] = mapped_column(ForeignKey("kb_knowledge_base.id"), nullable=False, index=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("kb_document.id"), nullable=False, index=True)
    document_version_id: Mapped[int] = mapped_column(
        ForeignKey("kb_document_version.id"), nullable=False, index=True
    )
    section_id: Mapped[int] = mapped_column(ForeignKey("kb_section_manifest.id"), nullable=False, index=True)
    parent_chunk_id: Mapped[int | None] = mapped_column(ForeignKey("kb_chunk_manifest.id"), nullable=True)
    reused_from_chunk_id: Mapped[int | None] = mapped_column(
        ForeignKey("kb_chunk_manifest.id"), nullable=True
    )
    chunk_type: Mapped[str] = mapped_column(String(16), nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    chunk_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    chunk_hash: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    char_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    token_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    page_start: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    page_end: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    source_start_offset: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    source_end_offset: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    diff_status: Mapped[str] = mapped_column(String(32), nullable=False, default="ADDED")
    embedding_model_version: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    chunk_schema_version: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    milvus_collection: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    milvus_partition: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    milvus_entity_id: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    permission_scope_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    source_locator_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), onupdate=func.now()
    )


class KnowledgeOcrReport(Base):
    __tablename__ = "kb_ocr_report"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    kb_id: Mapped[int] = mapped_column(ForeignKey("kb_knowledge_base.id"), nullable=False, index=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("kb_document.id"), nullable=False, index=True)
    document_version_id: Mapped[int] = mapped_column(
        ForeignKey("kb_document_version.id"), nullable=False, index=True
    )
    job_id: Mapped[int] = mapped_column(ForeignKey("kb_index_job.id"), nullable=False, index=True)
    engine_name: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    engine_version: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    recognized_page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    avg_confidence: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False, default=0)
    low_conf_line_ratio: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False, default=0)
    risk_level: Mapped[str] = mapped_column(String(32), nullable=False, default="N_A")
    sensitive_hit_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    blocked_reason: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    report_uri: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    page_metrics_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), onupdate=func.now()
    )


class KnowledgeQualityGateResult(Base):
    __tablename__ = "kb_quality_gate_result"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    kb_id: Mapped[int] = mapped_column(ForeignKey("kb_knowledge_base.id"), nullable=False, index=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("kb_document.id"), nullable=False, index=True)
    document_version_id: Mapped[int] = mapped_column(
        ForeignKey("kb_document_version.id"), nullable=False, index=True
    )
    job_id: Mapped[int] = mapped_column(ForeignKey("kb_index_job.id"), nullable=False, index=True)
    parse_success_rate: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False, default=0)
    low_quality_chunk_ratio: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False, default=0)
    empty_chunk_ratio: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False, default=0)
    duplicate_chunk_ratio: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False, default=0)
    faq_empty_ratio: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    faq_duplicate_ratio: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    faq_body_conflict_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    gate_result: Mapped[str] = mapped_column(String(16), nullable=False, default="N_A")
    issue_summary_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    sampled_chunk_ids_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="NOT_REQUIRED")
    review_reason: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("sys_user.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), onupdate=func.now()
    )


class KnowledgeDiffAudit(Base):
    __tablename__ = "kb_diff_audit"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    kb_id: Mapped[int] = mapped_column(ForeignKey("kb_knowledge_base.id"), nullable=False, index=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("kb_document.id"), nullable=False, index=True)
    document_version_id: Mapped[int] = mapped_column(
        ForeignKey("kb_document_version.id"), nullable=False, index=True
    )
    previous_document_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("kb_document_version.id"), nullable=True
    )
    job_id: Mapped[int] = mapped_column(ForeignKey("kb_index_job.id"), nullable=False, index=True)
    section_added_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    section_modified_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    section_deleted_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    section_moved_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    section_unchanged_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    chunk_added_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    chunk_modified_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    chunk_deleted_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    chunk_reused_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    full_rebuild_required: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reason_code: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    detail_uri: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), onupdate=func.now()
    )


class KnowledgeBaseVersion(Base):
    __tablename__ = "kb_version"
    __table_args__ = (UniqueConstraint("kb_id", "version_no", name="uq_kb_version_kb_version_no"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    kb_id: Mapped[int] = mapped_column(ForeignKey("kb_knowledge_base.id"), nullable=False, index=True)
    version_no: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ACTIVE", index=True)
    snapshot_document_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    activated_by: Mapped[int] = mapped_column(ForeignKey("sys_user.id"), nullable=False)
    activated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    previous_version_no: Mapped[str | None] = mapped_column(String(64), nullable=True)
    remark: Mapped[str] = mapped_column(String(512), nullable=False, default="")

    knowledge_base: Mapped[KnowledgeBase] = relationship(back_populates="versions", lazy="selectin")
    document_snapshots: Mapped[list["KnowledgeBaseVersionDocumentSnapshot"]] = relationship(
        back_populates="knowledge_base_version",
        lazy="selectin",
        order_by="KnowledgeBaseVersionDocumentSnapshot.document_id.asc()",
    )


class KnowledgeBaseVersionDocumentSnapshot(Base):
    __tablename__ = "kb_version_document_snapshot"
    __table_args__ = (UniqueConstraint("kb_version_id", "document_id", name="uq_kb_version_document_snapshot"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    kb_id: Mapped[int] = mapped_column(ForeignKey("kb_knowledge_base.id"), nullable=False, index=True)
    kb_version_id: Mapped[int] = mapped_column(ForeignKey("kb_version.id"), nullable=False)
    kb_version_no: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("kb_document.id"), nullable=False)
    document_version_id: Mapped[int] = mapped_column(ForeignKey("kb_document_version.id"), nullable=False)
    document_version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())

    knowledge_base_version: Mapped[KnowledgeBaseVersion] = relationship(
        back_populates="document_snapshots", lazy="selectin"
    )
    document: Mapped[KnowledgeDocument] = relationship(lazy="selectin")
    document_version: Mapped[KnowledgeDocumentVersion] = relationship(lazy="selectin")


class KnowledgeHarnessRun(Base):
    __tablename__ = "kb_harness_run"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    kb_id: Mapped[int] = mapped_column(ForeignKey("kb_knowledge_base.id"), nullable=False, index=True)
    document_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("kb_document_version.id"), nullable=True, index=True
    )
    baseline_version: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    candidate_version: Mapped[str] = mapped_column(String(64), nullable=False, default="", index=True)
    gate_policy: Mapped[str] = mapped_column(String(64), nullable=False, default="standard")
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    score: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False, default=0)
    recall_at_k: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False, default=0)
    mrr_at_k: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False, default=0)
    source_hit_at_k: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False, default=0)
    answer_correctness: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False, default=0)
    recall_delta: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False, default=0)
    mrr_delta: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False, default=0)
    source_hit_delta: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False, default=0)
    answer_correctness_delta: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False, default=0)
    critical_regression_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lost_source_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    permission_regression_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    permission_leakage_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_case_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    passed_case_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    metrics_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    case_results_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    regression_cases_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    failed_reasons_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    override_allowed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    override_reason: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    overridden_by: Mapped[int | None] = mapped_column(ForeignKey("sys_user.id"), nullable=True)
    overridden_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    report_uri: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    error_message: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    knowledge_base: Mapped[KnowledgeBase] = relationship(
        back_populates="harness_runs", lazy="selectin"
    )
    document_version: Mapped[KnowledgeDocumentVersion | None] = relationship(
        back_populates="harness_runs", lazy="selectin"
    )


class KnowledgeHarnessEvalCase(Base):
    __tablename__ = "kb_harness_eval_case"
    __table_args__ = (UniqueConstraint("tenant_id", "kb_id", "case_id", name="uq_kb_harness_eval_case"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    kb_id: Mapped[int] = mapped_column(ForeignKey("kb_knowledge_base.id"), nullable=False, index=True)
    case_id: Mapped[str] = mapped_column(String(128), nullable=False)
    query: Mapped[str] = mapped_column(Text, nullable=False)
    business_domain: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    severity: Mapped[str] = mapped_column(String(32), nullable=False, default="normal", index=True)
    expected_sources_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    expected_answer_points_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    permission_context_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("sys_user.id"), nullable=False)
    updated_by: Mapped[int] = mapped_column(ForeignKey("sys_user.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), onupdate=func.now()
    )

    knowledge_base: Mapped[KnowledgeBase] = relationship(
        back_populates="harness_eval_cases", lazy="selectin"
    )


class KnowledgeBaseVersionAudit(Base):
    __tablename__ = "kb_version_audit"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    kb_id: Mapped[int] = mapped_column(ForeignKey("kb_knowledge_base.id"), nullable=False, index=True)
    operation: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    from_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    to_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    operator_id: Mapped[int] = mapped_column(ForeignKey("sys_user.id"), nullable=False)
    reason: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
