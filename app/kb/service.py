from __future__ import annotations

from collections import defaultdict
import json

from fastapi import HTTPException, status
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session, selectinload

from app.auth.dependencies import UserContext
from app.kb.constants import (
    AUDIT_OPERATION_ACTIVATE,
    AUDIT_OPERATION_DISABLE,
    AUDIT_OPERATION_ROLLBACK,
    CONTENT_TYPE_AUTO,
    CONTENT_TYPE_FAQ_DOCUMENT,
    CONTENT_TYPE_NORMAL_DOCUMENT,
    CONTENT_TYPE_RESUME_DOCUMENT,
    CONTENT_TYPE_TABLE_QA,
    DOCUMENT_STATUS_DISABLED,
    DOCUMENT_VERSION_STATUS_ACTIVE,
    DOCUMENT_VERSION_STATUS_ARCHIVED,
    DOCUMENT_VERSION_STATUS_STAGED,
    HARNESS_STATUS_PASSED,
    HARNESS_STATUS_FAILED_REGRESSION,
    KB_STATUS_DISABLED,
    KB_STATUS_ENABLED,
    KB_TYPE_DOCUMENT,
    KB_TYPE_FAQ,
    KB_TYPE_MIXED,
    VERSION_STATUS_ACTIVE,
    VERSION_STATUS_ARCHIVED,
    VERSION_STATUS_ROLLED_BACK,
    VISIBILITY_SCOPE_ROLE,
    VISIBILITY_SCOPE_TENANT,
    VISIBILITY_SCOPE_USER,
)
from app.kb.harness import harness_run_out
from app.kb.models import (
    KnowledgeBase,
    KnowledgeBaseVersion,
    KnowledgeBaseVersionAudit,
    KnowledgeBaseVersionDocumentSnapshot,
    KnowledgeDocument,
    KnowledgeDocumentVersion,
    KnowledgeHarnessRun,
)
from app.rag.models import KbAuditLog
from app.kb.schemas import (
    DocumentOut,
    DocumentVersionOut,
    HarnessRunOut,
    KnowledgeBaseCreateRequest,
    KnowledgeBaseDetailOut,
    KnowledgeBaseListItemOut,
    KnowledgeBaseUpdateRequest,
    KnowledgeBaseVersionOut,
    VersionActionRequest,
    VersionAuditOut,
    VersionSnapshotDocumentOut,
)


def _kb_base_query() -> Select[tuple[KnowledgeBase]]:
    return select(KnowledgeBase).where(KnowledgeBase.deleted_at.is_(None))


def _normalize_kb_type(value: str | None) -> str:
    candidate = str(value or KB_TYPE_DOCUMENT).upper()
    if candidate not in {KB_TYPE_DOCUMENT, KB_TYPE_FAQ, KB_TYPE_MIXED}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported kb_type")
    return candidate


def _normalize_content_type(value: str | None) -> str:
    candidate = str(value or CONTENT_TYPE_AUTO).upper()
    if candidate not in {
        CONTENT_TYPE_NORMAL_DOCUMENT,
        CONTENT_TYPE_FAQ_DOCUMENT,
        CONTENT_TYPE_TABLE_QA,
        CONTENT_TYPE_RESUME_DOCUMENT,
        CONTENT_TYPE_AUTO,
    }:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported content_type")
    return candidate


def _normalize_parse_profile(value: str | None) -> str:
    return _normalize_content_type(value)


def _get_knowledge_base(db: Session, kb_id: int, tenant_id: str) -> KnowledgeBase:
    kb = db.scalar(
        _kb_base_query()
        .options(
            selectinload(KnowledgeBase.documents).selectinload(KnowledgeDocument.versions).selectinload(
                KnowledgeDocumentVersion.harness_runs
            ),
            selectinload(KnowledgeBase.versions).selectinload(KnowledgeBaseVersion.document_snapshots).selectinload(
                KnowledgeBaseVersionDocumentSnapshot.document
            ),
        )
        .where(KnowledgeBase.id == kb_id, KnowledgeBase.tenant_id == tenant_id)
    )
    if kb is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Knowledge base not found")
    return kb


def _latest_harness_run(version: KnowledgeDocumentVersion) -> KnowledgeHarnessRun | None:
    if not version.harness_runs:
        return None
    return sorted(version.harness_runs, key=lambda item: item.created_at, reverse=True)[0]


def _to_harness_out(harness: KnowledgeHarnessRun | None) -> HarnessRunOut | None:
    if harness is None:
        return None
    return harness_run_out(harness)


def _to_document_version_out(version: KnowledgeDocumentVersion) -> DocumentVersionOut:
    return DocumentVersionOut(
        id=version.id,
        version_no=version.version_no,
        file_name=version.file_name,
        file_size=version.file_size,
        file_hash=version.file_hash,
        storage_uri=version.storage_uri,
        status=version.status,
        chunk_count=version.chunk_count,
        parse_mode=version.parse_mode,
        parser_name=version.parser_name,
        parser_version=version.parser_version,
        parse_profile=version.parse_profile,
        faq_pair_count=version.faq_pair_count,
        valid_faq_pair_count=version.valid_faq_pair_count,
        faq_summary=json.loads(version.faq_summary or "{}"),
        created_by=version.created_by,
        created_at=version.created_at,
        updated_at=version.updated_at,
        latest_harness_run=_to_harness_out(_latest_harness_run(version)),
    )


def _to_document_out(document: KnowledgeDocument) -> DocumentOut:
    versions = sorted(document.versions, key=lambda item: item.version_no, reverse=True)
    return DocumentOut(
        id=document.id,
        name=document.name,
        source_type=document.source_type,
        content_type=document.content_type,
        latest_version_id=document.latest_version_id,
        status=document.status,
        created_by=document.created_by,
        created_at=document.created_at,
        updated_at=document.updated_at,
        versions=[_to_document_version_out(version) for version in versions],
    )


def _to_version_out(version: KnowledgeBaseVersion) -> KnowledgeBaseVersionOut:
    documents = [
        VersionSnapshotDocumentOut(
            document_id=snapshot.document_id,
            document_name=snapshot.document.name,
            document_version_id=snapshot.document_version_id,
            document_version_no=snapshot.document_version_no,
        )
        for snapshot in sorted(version.document_snapshots, key=lambda item: item.document_id)
    ]
    return KnowledgeBaseVersionOut(
        id=version.id,
        version_no=version.version_no,
        status=version.status,
        snapshot_document_count=version.snapshot_document_count,
        activated_by=version.activated_by,
        activated_at=version.activated_at,
        previous_version_no=version.previous_version_no,
        remark=version.remark,
        documents=documents,
    )


def _add_kb_audit_log(
    db: Session,
    *,
    context: UserContext,
    action: str,
    target_type: str,
    target_id: str,
    detail: dict[str, object],
) -> None:
    import json

    db.add(
        KbAuditLog(
            tenant_id=context.tenant_id,
            user_id=context.user_id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            detail_json=json.dumps(detail, ensure_ascii=False),
        )
    )


def list_knowledge_bases(db: Session, context: UserContext) -> list[KnowledgeBaseListItemOut]:
    rows = db.execute(
        select(KnowledgeBase, func.count(KnowledgeDocument.id))
        .outerjoin(
            KnowledgeDocument,
            (KnowledgeDocument.kb_id == KnowledgeBase.id) & (KnowledgeDocument.deleted_at.is_(None)),
        )
        .where(KnowledgeBase.tenant_id == context.tenant_id, KnowledgeBase.deleted_at.is_(None))
        .group_by(KnowledgeBase.id)
        .order_by(KnowledgeBase.updated_at.desc())
    ).all()
    return [
        KnowledgeBaseListItemOut(
            id=kb.id,
            tenant_id=kb.tenant_id,
            name=kb.name,
            code=kb.code,
            business_domain=kb.business_domain,
            description=kb.description,
            visibility_scope=kb.visibility_scope,
            kb_type=kb.kb_type,
            status=kb.status,
            active_version=kb.active_version,
            previous_active_version=kb.previous_active_version,
            document_count=document_count,
            created_by=kb.created_by,
            created_at=kb.created_at,
            updated_at=kb.updated_at,
        )
        for kb, document_count in rows
    ]


def create_knowledge_base(
    db: Session, payload: KnowledgeBaseCreateRequest, context: UserContext
) -> KnowledgeBaseDetailOut:
    existing = db.scalar(
        _kb_base_query().where(
            KnowledgeBase.tenant_id == context.tenant_id,
            KnowledgeBase.code == payload.code,
        )
    )
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Knowledge base code already exists")

    kb = KnowledgeBase(
        tenant_id=context.tenant_id,
        name=payload.name,
        code=payload.code,
        business_domain=payload.business_domain,
        description=payload.description,
        visibility_scope=payload.visibility_scope,
        kb_type=_normalize_kb_type(payload.kb_type),
        status=KB_STATUS_ENABLED,
        created_by=context.user_id,
        updated_by=context.user_id,
    )
    db.add(kb)
    db.commit()
    db.refresh(kb)
    return get_knowledge_base_detail(db, kb.id, context)


def update_knowledge_base(
    db: Session, kb_id: int, payload: KnowledgeBaseUpdateRequest, context: UserContext
) -> KnowledgeBaseDetailOut:
    kb = _get_knowledge_base(db, kb_id, context.tenant_id)
    if payload.name is not None:
        kb.name = payload.name
    if payload.business_domain is not None:
        kb.business_domain = payload.business_domain
    if payload.description is not None:
        kb.description = payload.description
    if payload.visibility_scope is not None:
        previous_visibility_scope = kb.visibility_scope
        kb.visibility_scope = payload.visibility_scope
        _add_kb_audit_log(
            db,
            context=context,
            action="PERMISSION_CHANGE",
            target_type="KNOWLEDGE_BASE",
            target_id=str(kb.id),
            detail={"from_visibility_scope": previous_visibility_scope, "to_visibility_scope": kb.visibility_scope},
        )
    if payload.kb_type is not None:
        kb.kb_type = _normalize_kb_type(payload.kb_type)
    kb.updated_by = context.user_id
    db.commit()
    db.refresh(kb)
    return get_knowledge_base_detail(db, kb_id, context)


def disable_knowledge_base(db: Session, kb_id: int, context: UserContext, reason: str = "") -> dict[str, bool]:
    kb = _get_knowledge_base(db, kb_id, context.tenant_id)
    kb.status = KB_STATUS_DISABLED
    kb.updated_by = context.user_id
    audit = KnowledgeBaseVersionAudit(
        tenant_id=context.tenant_id,
        kb_id=kb.id,
        operation=AUDIT_OPERATION_DISABLE,
        from_version=kb.active_version,
        to_version=kb.active_version,
        operator_id=context.user_id,
        reason=reason,
    )
    db.add(audit)
    _add_kb_audit_log(
        db,
        context=context,
        action=AUDIT_OPERATION_DISABLE,
        target_type="KNOWLEDGE_BASE",
        target_id=str(kb.id),
        detail={"active_version": kb.active_version, "reason": reason},
    )
    db.commit()
    return {"disabled": True}


def get_knowledge_base_detail(db: Session, kb_id: int, context: UserContext) -> KnowledgeBaseDetailOut:
    kb = _get_knowledge_base(db, kb_id, context.tenant_id)
    audits = list(
        db.scalars(
            select(KnowledgeBaseVersionAudit)
            .where(
                KnowledgeBaseVersionAudit.kb_id == kb.id,
                KnowledgeBaseVersionAudit.tenant_id == context.tenant_id,
            )
            .order_by(KnowledgeBaseVersionAudit.created_at.desc())
        )
    )
    documents = sorted(kb.documents, key=lambda item: item.id)
    versions = sorted(kb.versions, key=lambda item: item.activated_at, reverse=True)
    return KnowledgeBaseDetailOut(
        id=kb.id,
        tenant_id=kb.tenant_id,
        name=kb.name,
        code=kb.code,
        business_domain=kb.business_domain,
        description=kb.description,
        visibility_scope=kb.visibility_scope,
        kb_type=kb.kb_type,
        status=kb.status,
        active_version=kb.active_version,
        previous_active_version=kb.previous_active_version,
        created_by=kb.created_by,
        updated_by=kb.updated_by,
        created_at=kb.created_at,
        updated_at=kb.updated_at,
        documents=[_to_document_out(document) for document in documents],
        versions=[_to_version_out(version) for version in versions],
        audits=[VersionAuditOut.model_validate(item) for item in audits],
    )


def list_kb_versions(db: Session, kb_id: int, context: UserContext) -> list[KnowledgeBaseVersionOut]:
    kb = _get_knowledge_base(db, kb_id, context.tenant_id)
    versions = sorted(kb.versions, key=lambda item: item.activated_at, reverse=True)
    return [_to_version_out(version) for version in versions]


def _next_version_no(db: Session, kb_id: int) -> str:
    latest = db.scalar(
        select(KnowledgeBaseVersion.version_no)
        .where(KnowledgeBaseVersion.kb_id == kb_id)
        .order_by(KnowledgeBaseVersion.id.desc())
        .limit(1)
    )
    if latest is None:
        return "v1"
    try:
        return f"v{int(str(latest).lstrip('v')) + 1}"
    except ValueError:
        return f"v{db.scalar(select(func.count(KnowledgeBaseVersion.id)).where(KnowledgeBaseVersion.kb_id == kb_id)) + 1}"


def _eligible_staged_versions(db: Session, kb: KnowledgeBase) -> list[KnowledgeDocumentVersion]:
    candidates = list(
        db.scalars(
            select(KnowledgeDocumentVersion)
            .options(selectinload(KnowledgeDocumentVersion.document), selectinload(KnowledgeDocumentVersion.harness_runs))
            .where(
                KnowledgeDocumentVersion.kb_id == kb.id,
                KnowledgeDocumentVersion.tenant_id == kb.tenant_id,
                KnowledgeDocumentVersion.deleted_at.is_(None),
                KnowledgeDocumentVersion.status == DOCUMENT_VERSION_STATUS_STAGED,
            )
        )
    )
    eligible: list[KnowledgeDocumentVersion] = []
    for version in candidates:
        harness = _latest_harness_run(version)
        if harness is not None and harness.status == HARNESS_STATUS_PASSED:
            eligible.append(version)
    return eligible


def _all_staged_versions(db: Session, kb: KnowledgeBase) -> list[KnowledgeDocumentVersion]:
    return list(
        db.scalars(
            select(KnowledgeDocumentVersion)
            .options(selectinload(KnowledgeDocumentVersion.document), selectinload(KnowledgeDocumentVersion.harness_runs))
            .where(
                KnowledgeDocumentVersion.kb_id == kb.id,
                KnowledgeDocumentVersion.tenant_id == kb.tenant_id,
                KnowledgeDocumentVersion.deleted_at.is_(None),
                KnowledgeDocumentVersion.status == DOCUMENT_VERSION_STATUS_STAGED,
            )
        )
    )


def _latest_kb_harness_run(
    db: Session,
    *,
    kb: KnowledgeBase,
    candidate_version: str,
) -> KnowledgeHarnessRun | None:
    return db.scalar(
        select(KnowledgeHarnessRun)
        .where(
            KnowledgeHarnessRun.tenant_id == kb.tenant_id,
            KnowledgeHarnessRun.kb_id == kb.id,
            KnowledgeHarnessRun.candidate_version == candidate_version,
            KnowledgeHarnessRun.document_version_id.is_(None),
        )
        .order_by(KnowledgeHarnessRun.created_at.desc())
        .limit(1)
    )


def _harness_run_allows_activation(run: KnowledgeHarnessRun | None) -> bool | None:
    if run is None:
        return None
    if run.status == HARNESS_STATUS_PASSED:
        return True
    if (
        run.status == HARNESS_STATUS_FAILED_REGRESSION
        and run.override_allowed
        and run.override_reason
        and run.critical_regression_count == 0
        and run.permission_leakage_count == 0
    ):
        return True
    return False


def activate_kb_version(
    db: Session, kb_id: int, payload: VersionActionRequest, context: UserContext
) -> KnowledgeBaseVersionOut:
    kb = _get_knowledge_base(db, kb_id, context.tenant_id)
    version_no = _next_version_no(db, kb.id)
    kb_harness_decision = _harness_run_allows_activation(
        _latest_kb_harness_run(db, kb=kb, candidate_version=version_no)
    )
    if kb_harness_decision is False:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Latest harness result for candidate version did not pass",
        )
    staged_versions = _all_staged_versions(db, kb) if kb_harness_decision is True else _eligible_staged_versions(db, kb)
    if not staged_versions:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No STAGED document versions with PASSED harness result are available",
        )

    existing_active_map: dict[int, KnowledgeBaseVersionDocumentSnapshot] = {}
    if kb.active_version:
        active_snapshot_rows = list(
            db.scalars(
                select(KnowledgeBaseVersionDocumentSnapshot)
                .where(
                    KnowledgeBaseVersionDocumentSnapshot.kb_id == kb.id,
                    KnowledgeBaseVersionDocumentSnapshot.kb_version_no == kb.active_version,
                )
            )
        )
        existing_active_map = {row.document_id: row for row in active_snapshot_rows}

    replacement_map = {version.document_id: version for version in staged_versions}
    snapshot_versions: dict[int, KnowledgeDocumentVersion] = {}
    snapshot_versions.update({doc_id: row.document_version for doc_id, row in existing_active_map.items()})
    snapshot_versions.update(replacement_map)

    if not snapshot_versions:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No document versions available to activate")

    previous_active_version = kb.active_version
    new_version = KnowledgeBaseVersion(
        tenant_id=kb.tenant_id,
        kb_id=kb.id,
        version_no=version_no,
        status=VERSION_STATUS_ACTIVE,
        snapshot_document_count=len(snapshot_versions),
        activated_by=context.user_id,
        previous_version_no=previous_active_version,
        remark=payload.reason,
    )
    db.add(new_version)
    db.flush()

    for document_id, document_version in sorted(snapshot_versions.items()):
        db.add(
            KnowledgeBaseVersionDocumentSnapshot(
                tenant_id=kb.tenant_id,
                kb_id=kb.id,
                kb_version_id=new_version.id,
                kb_version_no=version_no,
                document_id=document_id,
                document_version_id=document_version.id,
                document_version_no=document_version.version_no,
            )
        )

    for version in staged_versions:
        version.status = DOCUMENT_VERSION_STATUS_ACTIVE

    if previous_active_version:
        previous_version = db.scalar(
            select(KnowledgeBaseVersion).where(
                KnowledgeBaseVersion.kb_id == kb.id,
                KnowledgeBaseVersion.version_no == previous_active_version,
            )
        )
        if previous_version is not None:
            previous_version.status = VERSION_STATUS_ARCHIVED
        current_doc_ids = set(snapshot_versions)
        for row in existing_active_map.values():
            if row.document_id not in current_doc_ids or row.document_version_id != snapshot_versions[row.document_id].id:
                row.document_version.status = DOCUMENT_VERSION_STATUS_ARCHIVED

    kb.previous_active_version = previous_active_version
    kb.active_version = version_no
    kb.updated_by = context.user_id

    db.add(
        KnowledgeBaseVersionAudit(
            tenant_id=kb.tenant_id,
            kb_id=kb.id,
            operation=AUDIT_OPERATION_ACTIVATE,
            from_version=previous_active_version,
            to_version=version_no,
            operator_id=context.user_id,
            reason=payload.reason,
        )
    )
    _add_kb_audit_log(
        db,
        context=context,
        action=AUDIT_OPERATION_ACTIVATE,
        target_type="KB_VERSION",
        target_id=str(new_version.id),
        detail={
            "kb_id": kb.id,
            "from_version": previous_active_version,
            "to_version": version_no,
            "snapshot_document_version_ids": [version.id for version in snapshot_versions.values()],
            "reason": payload.reason,
        },
    )
    db.commit()

    version = db.scalar(
        select(KnowledgeBaseVersion)
        .options(selectinload(KnowledgeBaseVersion.document_snapshots).selectinload(KnowledgeBaseVersionDocumentSnapshot.document))
        .where(KnowledgeBaseVersion.id == new_version.id)
    )
    assert version is not None
    return _to_version_out(version)


def rollback_kb_version(
    db: Session, kb_id: int, payload: VersionActionRequest, context: UserContext
) -> KnowledgeBaseVersionOut:
    kb = _get_knowledge_base(db, kb_id, context.tenant_id)
    if not kb.previous_active_version:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No previous active version to rollback")

    current_active_version = kb.active_version
    target_version_no = kb.previous_active_version

    target_version = db.scalar(
        select(KnowledgeBaseVersion)
        .options(
            selectinload(KnowledgeBaseVersion.document_snapshots).selectinload(
                KnowledgeBaseVersionDocumentSnapshot.document_version
            ),
            selectinload(KnowledgeBaseVersion.document_snapshots).selectinload(
                KnowledgeBaseVersionDocumentSnapshot.document
            ),
        )
        .where(KnowledgeBaseVersion.kb_id == kb.id, KnowledgeBaseVersion.version_no == target_version_no)
    )
    if target_version is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Previous active version not found")

    current_version = None
    current_snapshot_map: dict[int, KnowledgeBaseVersionDocumentSnapshot] = {}
    if current_active_version:
        current_version = db.scalar(
            select(KnowledgeBaseVersion)
            .options(
                selectinload(KnowledgeBaseVersion.document_snapshots).selectinload(
                    KnowledgeBaseVersionDocumentSnapshot.document_version
                )
            )
            .where(KnowledgeBaseVersion.kb_id == kb.id, KnowledgeBaseVersion.version_no == current_active_version)
        )
        if current_version is not None:
            current_snapshot_map = {row.document_id: row for row in current_version.document_snapshots}

    target_doc_map = {row.document_id: row for row in target_version.document_snapshots}
    for row in target_version.document_snapshots:
        row.document_version.status = DOCUMENT_VERSION_STATUS_ACTIVE

    for document_id, row in current_snapshot_map.items():
        target = target_doc_map.get(document_id)
        if target is None or target.document_version_id != row.document_version_id:
            row.document_version.status = DOCUMENT_VERSION_STATUS_ARCHIVED

    if current_version is not None:
        current_version.status = VERSION_STATUS_ROLLED_BACK
    target_version.status = VERSION_STATUS_ACTIVE

    kb.previous_active_version = current_active_version
    kb.active_version = target_version_no
    kb.updated_by = context.user_id

    db.add(
        KnowledgeBaseVersionAudit(
            tenant_id=kb.tenant_id,
            kb_id=kb.id,
            operation=AUDIT_OPERATION_ROLLBACK,
            from_version=current_active_version,
            to_version=target_version_no,
            operator_id=context.user_id,
            reason=payload.reason,
        )
    )
    _add_kb_audit_log(
        db,
        context=context,
        action=AUDIT_OPERATION_ROLLBACK,
        target_type="KB_VERSION",
        target_id=str(target_version.id),
        detail={
            "kb_id": kb.id,
            "from_version": current_active_version,
            "to_version": target_version_no,
            "reason": payload.reason,
        },
    )
    db.commit()
    db.refresh(target_version)
    return _to_version_out(target_version)
