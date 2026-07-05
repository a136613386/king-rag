from datetime import datetime
from decimal import Decimal

from typing import Any

from pydantic import BaseModel, Field


class KnowledgeBaseCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    code: str = Field(min_length=1, max_length=128)
    business_domain: str = Field(min_length=1, max_length=128)
    description: str = Field(default="", max_length=512)
    visibility_scope: str = Field(default="TENANT", max_length=32)
    kb_type: str = Field(default="DOCUMENT", max_length=32)


class KnowledgeBaseUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    business_domain: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=512)
    visibility_scope: str | None = Field(default=None, max_length=32)
    kb_type: str | None = Field(default=None, max_length=32)


class VersionActionRequest(BaseModel):
    reason: str = Field(default="", max_length=512)


class HarnessRunOut(BaseModel):
    id: int
    kb_id: int
    document_version_id: int | None = None
    baseline_version: str = ""
    candidate_version: str = ""
    gate_policy: str = "standard"
    status: str
    score: Decimal
    recall_at_k: Decimal = Decimal("0")
    mrr_at_k: Decimal = Decimal("0")
    source_hit_at_k: Decimal = Decimal("0")
    answer_correctness: Decimal = Decimal("0")
    recall_delta: Decimal = Decimal("0")
    mrr_delta: Decimal = Decimal("0")
    source_hit_delta: Decimal = Decimal("0")
    answer_correctness_delta: Decimal = Decimal("0")
    critical_regression_count: int = 0
    lost_source_count: int = 0
    permission_regression_count: int = 0
    permission_leakage_count: int = 0
    total_case_count: int = 0
    passed_case_count: int = 0
    metrics: dict[str, Any] = Field(default_factory=dict)
    stage_results: dict[str, Any] = Field(default_factory=dict)
    version_context: dict[str, Any] = Field(default_factory=dict)
    case_results: list[dict[str, Any]] = Field(default_factory=list)
    regression_cases: list[dict[str, Any]] = Field(default_factory=list)
    failed_reasons: list[str] = []
    override_allowed: bool = False
    override_reason: str = ""
    overridden_by: int | None = None
    overridden_at: datetime | None = None
    report_uri: str
    error_message: str
    created_at: datetime
    finished_at: datetime | None

    model_config = {"from_attributes": True}


class HarnessEvalCaseCreateRequest(BaseModel):
    case_id: str = Field(min_length=1, max_length=128)
    query: str = Field(min_length=1)
    business_domain: str = Field(default="", max_length=64)
    severity: str = Field(default="normal", max_length=32)
    expected_sources: list[dict] = []
    expected_answer_points: list[str | dict] = []
    permission_context: dict = {}
    is_active: bool = True


class HarnessEvalCaseUpdateRequest(BaseModel):
    query: str | None = Field(default=None, min_length=1)
    business_domain: str | None = Field(default=None, max_length=64)
    severity: str | None = Field(default=None, max_length=32)
    expected_sources: list[dict] | None = None
    expected_answer_points: list[str | dict] | None = None
    permission_context: dict | None = None
    is_active: bool | None = None


class HarnessEvalCaseOut(BaseModel):
    id: int
    case_id: str
    query: str
    business_domain: str
    severity: str
    expected_sources: list[dict]
    expected_answer_points: list[str | dict]
    permission_context: dict
    is_active: bool
    created_by: int
    updated_by: int
    created_at: datetime
    updated_at: datetime


class HarnessRunRequest(BaseModel):
    candidate_version: str | None = Field(default=None, max_length=64)
    baseline_version: str | None = Field(default=None, max_length=64)
    gate_policy: str = Field(default="standard", max_length=64)
    top_k: int = Field(default=5, ge=1, le=20)
    seed_smoke_if_empty: bool = True


class HarnessOverrideRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=512)


class DocumentVersionOut(BaseModel):
    id: int
    version_no: int
    file_name: str
    file_size: int
    file_hash: str
    storage_uri: str
    status: str
    chunk_count: int
    parse_mode: str = ""
    parser_name: str = ""
    parser_version: str = ""
    parse_profile: str = ""
    faq_pair_count: int = 0
    valid_faq_pair_count: int = 0
    faq_summary: dict = {}
    created_by: int
    created_at: datetime
    updated_at: datetime
    latest_harness_run: HarnessRunOut | None = None


class DocumentOut(BaseModel):
    id: int
    name: str
    source_type: str
    content_type: str
    latest_version_id: int | None
    status: str
    created_by: int
    created_at: datetime
    updated_at: datetime
    versions: list[DocumentVersionOut] = []


class VersionSnapshotDocumentOut(BaseModel):
    document_id: int
    document_name: str
    document_version_id: int
    document_version_no: int


class KnowledgeBaseVersionOut(BaseModel):
    id: int
    version_no: str
    status: str
    snapshot_document_count: int
    activated_by: int
    activated_at: datetime
    previous_version_no: str | None
    remark: str
    documents: list[VersionSnapshotDocumentOut] = []


class VersionAuditOut(BaseModel):
    id: int
    operation: str
    from_version: str | None
    to_version: str | None
    operator_id: int
    reason: str
    created_at: datetime

    model_config = {"from_attributes": True}


class KnowledgeBaseListItemOut(BaseModel):
    id: int
    tenant_id: str
    name: str
    code: str
    business_domain: str
    description: str
    visibility_scope: str
    kb_type: str
    status: str
    active_version: str | None
    previous_active_version: str | None
    document_count: int
    created_by: int
    created_at: datetime
    updated_at: datetime


class KnowledgeBaseDetailOut(BaseModel):
    id: int
    tenant_id: str
    name: str
    code: str
    business_domain: str
    description: str
    visibility_scope: str
    kb_type: str
    status: str
    active_version: str | None
    previous_active_version: str | None
    created_by: int
    updated_by: int
    created_at: datetime
    updated_at: datetime
    documents: list[DocumentOut]
    versions: list[KnowledgeBaseVersionOut]
    audits: list[VersionAuditOut]
