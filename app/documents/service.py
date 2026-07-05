from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
from typing import BinaryIO
from uuid import uuid4

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session, selectinload

from app.auth.dependencies import UserContext
from app.core.config import get_settings
from app.documents.constants import (
    ALLOWED_EXTENSIONS,
    ALLOWED_MIME_TYPES,
    DOCUMENT_VERSION_STATUS_INDEXING,
    INDEX_JOB_STAGES,
    JOB_STATUS_PENDING,
    STAGE_FILE_VALIDATE,
    STAGE_PARSE_DOCUMENT,
    STAGE_STATUS_PENDING,
    STAGE_STATUS_SUCCEEDED,
    STAGE_STORE_RAW_FILE,
)
from app.documents.models import KnowledgeIndexJob, KnowledgeIndexJobStage
from app.documents.schemas import IndexJobListItemOut, IndexJobOut, IndexJobStageOut, UploadDocumentResponse
from app.kb.models import KnowledgeBase, KnowledgeDocument, KnowledgeDocumentVersion
from app.kb.constants import (
    CONTENT_TYPE_AUTO,
    CONTENT_TYPE_FAQ_DOCUMENT,
    CONTENT_TYPE_NORMAL_DOCUMENT,
    CONTENT_TYPE_RESUME_DOCUMENT,
    CONTENT_TYPE_TABLE_QA,
    CONTENT_TYPES,
    KB_TYPE_DOCUMENT,
    KB_TYPE_FAQ,
    KB_TYPE_MIXED,
)

CHUNK_SIZE = 1024 * 1024
TEXT_EXTENSIONS = {".txt", ".md", ".csv"}
ZIP_EXTENSIONS = {".docx", ".xlsx"}
OLE_EXTENSIONS = {".doc", ".xls"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg"}


@dataclass
class SavedFileMeta:
    original_file_name: str
    safe_file_name: str
    extension: str
    mime_type: str
    file_size: int
    file_hash: str
    storage_uri: str


def _business_error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


def _kb_query() -> Select[tuple[KnowledgeBase]]:
    return select(KnowledgeBase).where(KnowledgeBase.deleted_at.is_(None))


def _get_kb(db: Session, kb_id: int, tenant_id: str) -> KnowledgeBase:
    kb = db.scalar(_kb_query().where(KnowledgeBase.id == kb_id, KnowledgeBase.tenant_id == tenant_id))
    if kb is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Knowledge base not found")
    return kb


def _job_query() -> Select[tuple[KnowledgeIndexJob]]:
    return select(KnowledgeIndexJob).options(selectinload(KnowledgeIndexJob.stages))


def _sanitize_filename(filename: str) -> str:
    name = Path(filename or "").name.strip()
    if not name:
        raise _business_error(status.HTTP_400_BAD_REQUEST, "INVALID_FILE_NAME", "File name is required")
    if any(ord(char) < 32 for char in name):
        raise _business_error(status.HTTP_400_BAD_REQUEST, "INVALID_FILE_NAME", "File name contains control characters")
    stem = Path(name).stem
    suffix = Path(name).suffix.lower()
    safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._")
    if not safe_stem:
        safe_stem = "document"
    return f"{safe_stem[:120]}{suffix}"


def _validate_file_signature(extension: str, head: bytes) -> None:
    if extension == ".pdf" and not head.startswith(b"%PDF"):
        raise _business_error(status.HTTP_400_BAD_REQUEST, "UNSUPPORTED_FILE_TYPE", "Invalid PDF file signature")
    if extension in IMAGE_EXTENSIONS:
        if extension == ".png" and not head.startswith(b"\x89PNG\r\n\x1a\n"):
            raise _business_error(status.HTTP_400_BAD_REQUEST, "UNSUPPORTED_FILE_TYPE", "Invalid PNG file signature")
        if extension in {".jpg", ".jpeg"} and not head.startswith(b"\xff\xd8\xff"):
            raise _business_error(status.HTTP_400_BAD_REQUEST, "UNSUPPORTED_FILE_TYPE", "Invalid JPEG file signature")
    if extension in ZIP_EXTENSIONS and not head.startswith(b"PK\x03\x04"):
        raise _business_error(
            status.HTTP_400_BAD_REQUEST, "UNSUPPORTED_FILE_TYPE", "Invalid Office Open XML file signature"
        )
    if extension in OLE_EXTENSIONS and not head.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        raise _business_error(status.HTTP_400_BAD_REQUEST, "UNSUPPORTED_FILE_TYPE", "Invalid legacy Office file signature")
    if extension in TEXT_EXTENSIONS and b"\x00" in head:
        raise _business_error(status.HTTP_400_BAD_REQUEST, "UNSUPPORTED_FILE_TYPE", "Binary content is not allowed")


def _validate_mime_type(extension: str, mime_type: str) -> None:
    allowed = ALLOWED_MIME_TYPES[extension]
    if mime_type and mime_type.lower() not in allowed:
        raise _business_error(
            status.HTTP_400_BAD_REQUEST,
            "UNSUPPORTED_FILE_TYPE",
            f"MIME type {mime_type} is not allowed for {extension}",
        )


def _store_file(upload_file: UploadFile, kb_id: int, tenant_id: str) -> SavedFileMeta:
    settings = get_settings()
    original_file_name = Path(upload_file.filename or "").name
    safe_file_name = _sanitize_filename(original_file_name)
    extension = Path(safe_file_name).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise _business_error(status.HTTP_400_BAD_REQUEST, "UNSUPPORTED_FILE_TYPE", "File type is not supported")

    mime_type = (upload_file.content_type or "application/octet-stream").lower()
    _validate_mime_type(extension, mime_type)

    root = Path(settings.upload_root)
    relative_dir = Path(tenant_id) / str(kb_id)
    relative_path = relative_dir / f"{uuid4().hex}_{safe_file_name}"
    absolute_dir = root / relative_dir
    absolute_dir.mkdir(parents=True, exist_ok=True)
    absolute_path = root / relative_path

    hasher = sha256()
    file_size = 0
    head = b""

    upload_file.file.seek(0)
    with absolute_path.open("wb") as output:
        while True:
            chunk = upload_file.file.read(CHUNK_SIZE)
            if not chunk:
                break
            if not head:
                head = chunk[:64]
                _validate_file_signature(extension, head)
            file_size += len(chunk)
            if file_size > settings.max_upload_size_mb * 1024 * 1024:
                output.close()
                absolute_path.unlink(missing_ok=True)
                raise _business_error(status.HTTP_400_BAD_REQUEST, "FILE_TOO_LARGE", "File exceeds size limit")
            hasher.update(chunk)
            output.write(chunk)

    if file_size == 0:
        absolute_path.unlink(missing_ok=True)
        raise _business_error(status.HTTP_400_BAD_REQUEST, "EMPTY_FILE", "Empty file is not allowed")

    return SavedFileMeta(
        original_file_name=original_file_name,
        safe_file_name=safe_file_name,
        extension=extension,
        mime_type=mime_type,
        file_size=file_size,
        file_hash=hasher.hexdigest(),
        storage_uri=relative_path.as_posix(),
    )


def _document_name(input_name: str | None, original_file_name: str) -> str:
    candidate = (input_name or Path(original_file_name).stem).strip()
    if not candidate:
        return "document"
    return candidate[:255]


def _next_document_version(db: Session, document_id: int) -> int:
    latest = db.scalar(
        select(func.max(KnowledgeDocumentVersion.version_no)).where(KnowledgeDocumentVersion.document_id == document_id)
    )
    return int(latest or 0) + 1


def _normalize_content_type(value: str | None) -> str:
    candidate = str(value or CONTENT_TYPE_AUTO).strip().upper()
    if candidate not in CONTENT_TYPES:
        raise _business_error(status.HTTP_400_BAD_REQUEST, "UNSUPPORTED_CONTENT_TYPE", "Unsupported content_type")
    return candidate


def _default_content_type(kb: KnowledgeBase, requested: str | None) -> str:
    candidate = _normalize_content_type(requested)
    kb_type = str(kb.kb_type or KB_TYPE_DOCUMENT).upper()
    if candidate == CONTENT_TYPE_AUTO and kb_type == KB_TYPE_FAQ:
        return CONTENT_TYPE_FAQ_DOCUMENT
    return candidate


def _validate_content_type_for_kb(kb: KnowledgeBase, content_type: str) -> None:
    kb_type = str(kb.kb_type or KB_TYPE_DOCUMENT).upper()
    if kb_type == KB_TYPE_MIXED or content_type == CONTENT_TYPE_AUTO:
        return
    if kb_type == KB_TYPE_FAQ and content_type in {CONTENT_TYPE_NORMAL_DOCUMENT, CONTENT_TYPE_RESUME_DOCUMENT}:
        raise _business_error(
            status.HTTP_400_BAD_REQUEST,
            "CONTENT_TYPE_KB_TYPE_CONFLICT",
            "FAQ knowledge bases only accept FAQ_DOCUMENT, TABLE_QA, or AUTO uploads.",
        )
    if kb_type == KB_TYPE_DOCUMENT and content_type in {CONTENT_TYPE_FAQ_DOCUMENT, CONTENT_TYPE_TABLE_QA}:
        raise _business_error(
            status.HTTP_400_BAD_REQUEST,
            "CONTENT_TYPE_KB_TYPE_CONFLICT",
            "DOCUMENT knowledge bases only accept NORMAL_DOCUMENT, RESUME_DOCUMENT, or AUTO uploads.",
        )


def _build_stage_summary(payload: dict[str, object]) -> str:
    return json.dumps(payload, ensure_ascii=False)


def upload_document(
    db: Session,
    *,
    kb_id: int,
    document_name: str | None,
    content_type: str | None,
    upload_file: UploadFile,
    context: UserContext,
) -> UploadDocumentResponse:
    kb = _get_kb(db, kb_id, context.tenant_id)
    resolved_content_type = _default_content_type(kb, content_type)
    _validate_content_type_for_kb(kb, resolved_content_type)
    saved = _store_file(upload_file, kb.id, context.tenant_id)
    resolved_document_name = _document_name(document_name, saved.original_file_name)

    document = db.scalar(
        select(KnowledgeDocument).where(
            KnowledgeDocument.tenant_id == context.tenant_id,
            KnowledgeDocument.kb_id == kb.id,
            KnowledgeDocument.name == resolved_document_name,
            KnowledgeDocument.deleted_at.is_(None),
        )
    )
    if document is None:
        document = KnowledgeDocument(
            tenant_id=context.tenant_id,
            kb_id=kb.id,
            name=resolved_document_name,
            source_type="UPLOAD",
            content_type=resolved_content_type,
            status="ENABLED",
            created_by=context.user_id,
            updated_by=context.user_id,
        )
        db.add(document)
        db.flush()
    else:
        document.content_type = resolved_content_type

    duplicate_of_version_id = db.scalar(
        select(KnowledgeDocumentVersion.id)
        .where(
            KnowledgeDocumentVersion.tenant_id == context.tenant_id,
            KnowledgeDocumentVersion.kb_id == kb.id,
            KnowledgeDocumentVersion.file_hash == saved.file_hash,
            KnowledgeDocumentVersion.deleted_at.is_(None),
        )
        .order_by(KnowledgeDocumentVersion.id.desc())
        .limit(1)
    )

    version = KnowledgeDocumentVersion(
        tenant_id=context.tenant_id,
        kb_id=kb.id,
        document_id=document.id,
        version_no=_next_document_version(db, document.id),
        file_name=saved.safe_file_name,
        original_file_name=saved.original_file_name,
        safe_file_name=saved.safe_file_name,
        mime_type=saved.mime_type,
        file_size=saved.file_size,
        file_hash=saved.file_hash,
        storage_uri=saved.storage_uri,
        duplicate_of_version_id=duplicate_of_version_id,
        parse_profile=resolved_content_type,
        status=DOCUMENT_VERSION_STATUS_INDEXING,
        chunk_count=0,
        created_by=context.user_id,
    )
    db.add(version)
    db.flush()

    document.latest_version_id = version.id
    document.updated_by = context.user_id

    job = KnowledgeIndexJob(
        tenant_id=context.tenant_id,
        kb_id=kb.id,
        document_id=document.id,
        document_version_id=version.id,
        job_id=uuid4().hex,
        job_type="UPLOAD",
        status=JOB_STATUS_PENDING,
        current_stage=STAGE_PARSE_DOCUMENT,
        priority=100,
        retry_count=0,
        max_retry=3,
        created_by=context.user_id,
    )
    db.add(job)
    db.flush()

    version.last_job_id = job.id

    for stage_name in INDEX_JOB_STAGES:
        stage_status = STAGE_STATUS_PENDING
        started_at = None
        finished_at = None
        input_summary = "{}"
        output_summary = "{}"

        if stage_name == STAGE_FILE_VALIDATE:
            stage_status = STAGE_STATUS_SUCCEEDED
            input_summary = _build_stage_summary({"file_name": saved.original_file_name, "mime_type": saved.mime_type})
            output_summary = _build_stage_summary({"validated": True, "extension": saved.extension})
        elif stage_name == STAGE_STORE_RAW_FILE:
            stage_status = STAGE_STATUS_SUCCEEDED
            input_summary = _build_stage_summary({"safe_file_name": saved.safe_file_name})
            output_summary = _build_stage_summary({"storage_uri": saved.storage_uri, "sha256": saved.file_hash})

        db.add(
            KnowledgeIndexJobStage(
                tenant_id=context.tenant_id,
                job_id=job.id,
                document_version_id=version.id,
                stage_name=stage_name,
                status=stage_status,
                retry_count=0,
                input_summary=input_summary,
                output_summary=output_summary,
                started_at=started_at,
                finished_at=finished_at,
            )
        )

    db.commit()
    return UploadDocumentResponse(
        document_id=document.id,
        document_version_id=version.id,
        job_id=job.job_id,
        status=job.status,
        current_stage=job.current_stage,
        content_type=resolved_content_type,
        parse_profile=version.parse_profile,
    )


def _to_job_out(job: KnowledgeIndexJob, db: Session) -> IndexJobOut:
    document = db.get(KnowledgeDocument, job.document_id)
    version = db.get(KnowledgeDocumentVersion, job.document_version_id)
    assert document is not None and version is not None
    return IndexJobOut(
        job_id=job.job_id,
        kb_id=job.kb_id,
        document_id=job.document_id,
        document_version_id=job.document_version_id,
        document_name=document.name,
        file_name=version.original_file_name or version.file_name,
        mime_type=version.mime_type,
        content_type=document.content_type,
        parse_profile=version.parse_profile,
        faq_pair_count=version.faq_pair_count,
        valid_faq_pair_count=version.valid_faq_pair_count,
        faq_summary=json.loads(version.faq_summary or "{}"),
        status=job.status,
        current_stage=job.current_stage,
        retry_count=job.retry_count,
        max_retry=job.max_retry,
        error_code=job.error_code,
        error_message=job.error_message,
        created_at=job.created_at,
        updated_at=job.updated_at,
        stages=[IndexJobStageOut.model_validate(item) for item in job.stages],
    )


def _to_job_list_item(job: KnowledgeIndexJob, db: Session) -> IndexJobListItemOut:
    document = db.get(KnowledgeDocument, job.document_id)
    version = db.get(KnowledgeDocumentVersion, job.document_version_id)
    assert document is not None and version is not None
    return IndexJobListItemOut(
        job_id=job.job_id,
        kb_id=job.kb_id,
        document_id=job.document_id,
        document_version_id=job.document_version_id,
        document_name=document.name,
        file_name=version.original_file_name or version.file_name,
        mime_type=version.mime_type,
        content_type=document.content_type,
        parse_profile=version.parse_profile,
        faq_pair_count=version.faq_pair_count,
        valid_faq_pair_count=version.valid_faq_pair_count,
        status=job.status,
        current_stage=job.current_stage,
        error_code=job.error_code,
        error_message=job.error_message,
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


def get_index_job(db: Session, job_id: str, context: UserContext) -> IndexJobOut:
    job = db.scalar(
        _job_query().where(
            KnowledgeIndexJob.job_id == job_id,
            KnowledgeIndexJob.tenant_id == context.tenant_id,
        )
    )
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Index job not found")
    return _to_job_out(job, db)


def list_index_jobs(db: Session, context: UserContext, kb_id: int | None = None) -> list[IndexJobListItemOut]:
    query = _job_query().where(KnowledgeIndexJob.tenant_id == context.tenant_id)
    if kb_id is not None:
        _get_kb(db, kb_id, context.tenant_id)
        query = query.where(KnowledgeIndexJob.kb_id == kb_id)
    jobs = list(db.scalars(query.order_by(KnowledgeIndexJob.id.desc())))
    return [_to_job_list_item(job, db) for job in jobs]
