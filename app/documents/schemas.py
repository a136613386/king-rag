from datetime import datetime

from pydantic import BaseModel


class UploadDocumentResponse(BaseModel):
    document_id: int
    document_version_id: int
    job_id: str
    status: str
    current_stage: str
    content_type: str
    parse_profile: str


class IndexJobStageOut(BaseModel):
    stage_name: str
    status: str
    retry_count: int
    error_code: str
    error_message: str
    started_at: datetime | None
    finished_at: datetime | None

    model_config = {"from_attributes": True}


class IndexJobOut(BaseModel):
    job_id: str
    kb_id: int
    document_id: int
    document_version_id: int
    document_name: str
    file_name: str
    mime_type: str
    content_type: str
    parse_profile: str
    faq_pair_count: int
    valid_faq_pair_count: int
    faq_summary: dict
    status: str
    current_stage: str
    retry_count: int
    max_retry: int
    error_code: str
    error_message: str
    created_at: datetime
    updated_at: datetime
    stages: list[IndexJobStageOut]


class IndexJobListItemOut(BaseModel):
    job_id: str
    kb_id: int
    document_id: int
    document_version_id: int
    document_name: str
    file_name: str
    mime_type: str
    content_type: str
    parse_profile: str
    faq_pair_count: int
    valid_faq_pair_count: int
    status: str
    current_stage: str
    error_code: str
    error_message: str
    created_at: datetime
    updated_at: datetime
