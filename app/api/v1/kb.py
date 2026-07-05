from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.auth.dependencies import require_permission
from app.core.responses import ApiResponse, success
from app.db.session import get_db
from app.kb.schemas import (
    HarnessEvalCaseCreateRequest,
    HarnessEvalCaseOut,
    HarnessEvalCaseUpdateRequest,
    HarnessOverrideRequest,
    HarnessRunOut,
    HarnessRunRequest,
    KnowledgeBaseCreateRequest,
    KnowledgeBaseDetailOut,
    KnowledgeBaseListItemOut,
    KnowledgeBaseUpdateRequest,
    KnowledgeBaseVersionOut,
    VersionActionRequest,
)
from app.kb.service import (
    activate_kb_version,
    create_knowledge_base,
    disable_knowledge_base,
    get_knowledge_base_detail,
    list_kb_versions,
    list_knowledge_bases,
    rollback_kb_version,
    update_knowledge_base,
)
from app.kb.harness import (
    create_eval_case,
    delete_eval_case,
    get_harness_run,
    list_eval_cases,
    list_harness_runs,
    override_harness_run,
    run_harness,
    update_eval_case,
)

router = APIRouter(prefix="/kb", tags=["kb"])


@router.get("", response_model=ApiResponse[list[KnowledgeBaseListItemOut]])
def kb_list(
    db: Annotated[Session, Depends(get_db)],
    context=Depends(require_permission("kb:view")),
) -> ApiResponse[list[KnowledgeBaseListItemOut]]:
    return success(list_knowledge_bases(db, context))


@router.post("", response_model=ApiResponse[KnowledgeBaseDetailOut])
def kb_create(
    payload: KnowledgeBaseCreateRequest,
    db: Annotated[Session, Depends(get_db)],
    context=Depends(require_permission("kb:manage")),
) -> ApiResponse[KnowledgeBaseDetailOut]:
    return success(create_knowledge_base(db, payload, context))


@router.get("/{kb_id}", response_model=ApiResponse[KnowledgeBaseDetailOut])
def kb_detail(
    kb_id: int,
    db: Annotated[Session, Depends(get_db)],
    context=Depends(require_permission("kb:view")),
) -> ApiResponse[KnowledgeBaseDetailOut]:
    return success(get_knowledge_base_detail(db, kb_id, context))


@router.patch("/{kb_id}", response_model=ApiResponse[KnowledgeBaseDetailOut])
def kb_update(
    kb_id: int,
    payload: KnowledgeBaseUpdateRequest,
    db: Annotated[Session, Depends(get_db)],
    context=Depends(require_permission("kb:manage")),
) -> ApiResponse[KnowledgeBaseDetailOut]:
    return success(update_knowledge_base(db, kb_id, payload, context))


@router.post("/{kb_id}/disable", response_model=ApiResponse[dict[str, bool]])
def kb_disable(
    kb_id: int,
    payload: VersionActionRequest,
    db: Annotated[Session, Depends(get_db)],
    context=Depends(require_permission("kb:manage")),
) -> ApiResponse[dict[str, bool]]:
    return success(disable_knowledge_base(db, kb_id, context, payload.reason))


@router.get("/{kb_id}/versions", response_model=ApiResponse[list[KnowledgeBaseVersionOut]])
def kb_versions(
    kb_id: int,
    db: Annotated[Session, Depends(get_db)],
    context=Depends(require_permission("kb:view")),
) -> ApiResponse[list[KnowledgeBaseVersionOut]]:
    return success(list_kb_versions(db, kb_id, context))


@router.get("/{kb_id}/harness-eval-cases", response_model=ApiResponse[list[HarnessEvalCaseOut]])
def harness_eval_cases(
    kb_id: int,
    db: Annotated[Session, Depends(get_db)],
    severity: str | None = None,
    context=Depends(require_permission("kb:view")),
) -> ApiResponse[list[HarnessEvalCaseOut]]:
    return success(list_eval_cases(db, kb_id, context, severity=severity))


@router.post("/{kb_id}/harness-eval-cases", response_model=ApiResponse[HarnessEvalCaseOut])
def harness_eval_case_create(
    kb_id: int,
    payload: HarnessEvalCaseCreateRequest,
    db: Annotated[Session, Depends(get_db)],
    context=Depends(require_permission("kb:manage")),
) -> ApiResponse[HarnessEvalCaseOut]:
    return success(create_eval_case(db, kb_id, payload, context))


@router.patch("/{kb_id}/harness-eval-cases/{case_id}", response_model=ApiResponse[HarnessEvalCaseOut])
def harness_eval_case_update(
    kb_id: int,
    case_id: str,
    payload: HarnessEvalCaseUpdateRequest,
    db: Annotated[Session, Depends(get_db)],
    context=Depends(require_permission("kb:manage")),
) -> ApiResponse[HarnessEvalCaseOut]:
    return success(update_eval_case(db, kb_id, case_id, payload, context))


@router.delete("/{kb_id}/harness-eval-cases/{case_id}", response_model=ApiResponse[dict[str, bool]])
def harness_eval_case_delete(
    kb_id: int,
    case_id: str,
    db: Annotated[Session, Depends(get_db)],
    context=Depends(require_permission("kb:manage")),
) -> ApiResponse[dict[str, bool]]:
    return success(delete_eval_case(db, kb_id, case_id, context))


@router.post("/{kb_id}/harness-runs", response_model=ApiResponse[HarnessRunOut])
def harness_run_create(
    kb_id: int,
    payload: HarnessRunRequest,
    db: Annotated[Session, Depends(get_db)],
    context=Depends(require_permission("version:activate")),
) -> ApiResponse[HarnessRunOut]:
    return success(run_harness(db, kb_id, payload, context))


@router.get("/{kb_id}/harness-runs", response_model=ApiResponse[list[HarnessRunOut]])
def harness_run_list(
    kb_id: int,
    db: Annotated[Session, Depends(get_db)],
    context=Depends(require_permission("kb:view")),
) -> ApiResponse[list[HarnessRunOut]]:
    return success(list_harness_runs(db, kb_id, context))


@router.get("/{kb_id}/harness-runs/{run_id}", response_model=ApiResponse[HarnessRunOut])
def harness_run_detail(
    kb_id: int,
    run_id: int,
    db: Annotated[Session, Depends(get_db)],
    context=Depends(require_permission("kb:view")),
) -> ApiResponse[HarnessRunOut]:
    return success(get_harness_run(db, kb_id, run_id, context))


@router.post("/{kb_id}/harness-runs/{run_id}/override", response_model=ApiResponse[HarnessRunOut])
def harness_run_override(
    kb_id: int,
    run_id: int,
    payload: HarnessOverrideRequest,
    db: Annotated[Session, Depends(get_db)],
    context=Depends(require_permission("version:activate")),
) -> ApiResponse[HarnessRunOut]:
    return success(override_harness_run(db, kb_id, run_id, payload, context))


@router.post("/{kb_id}/versions/activate", response_model=ApiResponse[KnowledgeBaseVersionOut])
def kb_activate(
    kb_id: int,
    payload: VersionActionRequest,
    db: Annotated[Session, Depends(get_db)],
    context=Depends(require_permission("version:activate")),
) -> ApiResponse[KnowledgeBaseVersionOut]:
    return success(activate_kb_version(db, kb_id, payload, context))


@router.post("/{kb_id}/versions/rollback", response_model=ApiResponse[KnowledgeBaseVersionOut])
def kb_rollback(
    kb_id: int,
    payload: VersionActionRequest,
    db: Annotated[Session, Depends(get_db)],
    context=Depends(require_permission("version:activate")),
) -> ApiResponse[KnowledgeBaseVersionOut]:
    return success(rollback_kb_version(db, kb_id, payload, context))
