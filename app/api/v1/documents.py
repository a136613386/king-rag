from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy.orm import Session

from app.auth.dependencies import require_permission
from app.core.responses import ApiResponse, success
from app.db.session import get_db
from app.documents.schemas import IndexJobListItemOut, IndexJobOut, UploadDocumentResponse
from app.documents.service import get_index_job, list_index_jobs, upload_document

router = APIRouter(tags=["documents"])


@router.post("/documents/upload", response_model=ApiResponse[UploadDocumentResponse])
def upload_document_endpoint(
    kb_id: Annotated[int, Form(...)],
    file: Annotated[UploadFile, File(...)],
    db: Annotated[Session, Depends(get_db)],
    document_name: Annotated[str | None, Form()] = None,
    content_type: Annotated[str | None, Form()] = None,
    context=Depends(require_permission("document:upload")),
) -> ApiResponse[UploadDocumentResponse]:
    return success(
        upload_document(
            db,
            kb_id=kb_id,
            document_name=document_name,
            content_type=content_type,
            upload_file=file,
            context=context,
        )
    )


@router.get("/index-jobs/{job_id}", response_model=ApiResponse[IndexJobOut])
def index_job_detail(
    job_id: str,
    db: Annotated[Session, Depends(get_db)],
    context=Depends(require_permission("document:upload")),
) -> ApiResponse[IndexJobOut]:
    return success(get_index_job(db, job_id, context))


@router.get("/index-jobs", response_model=ApiResponse[list[IndexJobListItemOut]])
def index_job_list(
    db: Annotated[Session, Depends(get_db)],
    kb_id: int | None = None,
    context=Depends(require_permission("document:upload")),
) -> ApiResponse[list[IndexJobListItemOut]]:
    return success(list_index_jobs(db, context, kb_id))
