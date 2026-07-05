from __future__ import annotations

from dataclasses import dataclass
from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.auth.dependencies import UserContext
from app.kb.constants import (
    DOCUMENT_VERSION_STATUS_STAGED,
    DOCUMENT_VERSION_STATUS_INDEX_FAILED,
    HARNESS_STATUS_BLOCKED_PERMISSION_LEAK,
    HARNESS_STATUS_FAILED_ABSOLUTE,
    HARNESS_STATUS_FAILED_REGRESSION,
    HARNESS_STATUS_PASSED,
)
from app.kb.models import (
    KnowledgeBase,
    KnowledgeBaseVersion,
    KnowledgeBaseVersionDocumentSnapshot,
    KnowledgeChunkManifest,
    KnowledgeDocumentVersion,
    KnowledgeHarnessEvalCase,
    KnowledgeHarnessRun,
    KnowledgeQualityGateResult,
)
from app.rag.analysis import analyze_query
from app.rag.context import build_context, context_as_dict
from app.rag.intent import IntentResult, classify_intent
from app.rag.llm import generate_answer
from app.rag.plan import build_retrieval_plan
from app.rag.query_variants import generate_query_variants
from app.rag.rerank import rerank_candidates
from app.rag.retrieval import RetrievalCandidate, retrieve_candidates, rrf_fuse
from app.kb.schemas import (
    HarnessEvalCaseCreateRequest,
    HarnessEvalCaseOut,
    HarnessEvalCaseUpdateRequest,
    HarnessOverrideRequest,
    HarnessRunOut,
    HarnessRunRequest,
)

POLICY_PATH = Path(__file__).with_name("harness_policies.json")
SMOKE_EVAL_SET_PATH = Path(__file__).with_name("harness_smoke_eval_set.json")


@dataclass(frozen=True)
class HarnessPipelineResult:
    metrics: dict[str, Any]
    answer: str
    trace: dict[str, Any]
    candidates: list[RetrievalCandidate]
    selected: list[RetrievalCandidate]


def _json_loads(value: str, default: Any) -> Any:
    try:
        return json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return default


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _decimal(value: float | int | Decimal) -> Decimal:
    return Decimal(str(round(float(value), 4)))


def _get_kb(db: Session, kb_id: int, tenant_id: str) -> KnowledgeBase:
    kb = db.scalar(
        select(KnowledgeBase).where(
            KnowledgeBase.id == kb_id,
            KnowledgeBase.tenant_id == tenant_id,
            KnowledgeBase.deleted_at.is_(None),
        )
    )
    if kb is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Knowledge base not found")
    return kb


def _case_out(row: KnowledgeHarnessEvalCase) -> HarnessEvalCaseOut:
    return HarnessEvalCaseOut(
        id=row.id,
        case_id=row.case_id,
        query=row.query,
        business_domain=row.business_domain,
        severity=row.severity,
        expected_sources=_json_loads(row.expected_sources_json, []),
        expected_answer_points=_json_loads(row.expected_answer_points_json, []),
        permission_context=_json_loads(row.permission_context_json, {}),
        is_active=row.is_active,
        created_by=row.created_by,
        updated_by=row.updated_by,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def harness_run_out(row: KnowledgeHarnessRun) -> HarnessRunOut:
    metrics = _json_loads(row.metrics_json, {})
    if not isinstance(metrics, dict):
        metrics = {}
    return HarnessRunOut(
        id=row.id,
        kb_id=row.kb_id,
        document_version_id=row.document_version_id,
        baseline_version=row.baseline_version,
        candidate_version=row.candidate_version,
        gate_policy=row.gate_policy,
        status=row.status,
        score=row.score,
        recall_at_k=row.recall_at_k,
        mrr_at_k=row.mrr_at_k,
        source_hit_at_k=row.source_hit_at_k,
        answer_correctness=row.answer_correctness,
        recall_delta=row.recall_delta,
        mrr_delta=row.mrr_delta,
        source_hit_delta=row.source_hit_delta,
        answer_correctness_delta=row.answer_correctness_delta,
        critical_regression_count=row.critical_regression_count,
        lost_source_count=row.lost_source_count,
        permission_regression_count=row.permission_regression_count,
        permission_leakage_count=row.permission_leakage_count,
        total_case_count=row.total_case_count,
        passed_case_count=row.passed_case_count,
        metrics=metrics,
        stage_results=metrics.get("stage_results", {}) if isinstance(metrics.get("stage_results", {}), dict) else {},
        version_context=metrics.get("version_context", {}) if isinstance(metrics.get("version_context", {}), dict) else {},
        case_results=_json_loads(row.case_results_json, []),
        regression_cases=_json_loads(row.regression_cases_json, []),
        failed_reasons=_json_loads(row.failed_reasons_json, []),
        override_allowed=row.override_allowed,
        override_reason=row.override_reason,
        overridden_by=row.overridden_by,
        overridden_at=row.overridden_at,
        report_uri=row.report_uri,
        error_message=row.error_message,
        created_at=row.created_at,
        finished_at=row.finished_at,
    )


def list_eval_cases(
    db: Session,
    kb_id: int,
    context: UserContext,
    *,
    severity: str | None = None,
) -> list[HarnessEvalCaseOut]:
    _get_kb(db, kb_id, context.tenant_id)
    query = select(KnowledgeHarnessEvalCase).where(
        KnowledgeHarnessEvalCase.tenant_id == context.tenant_id,
        KnowledgeHarnessEvalCase.kb_id == kb_id,
    )
    if severity:
        query = query.where(KnowledgeHarnessEvalCase.severity == severity)
    rows = db.scalars(query.order_by(KnowledgeHarnessEvalCase.severity.asc(), KnowledgeHarnessEvalCase.case_id.asc()))
    return [_case_out(row) for row in rows]


def create_eval_case(
    db: Session,
    kb_id: int,
    payload: HarnessEvalCaseCreateRequest,
    context: UserContext,
) -> HarnessEvalCaseOut:
    _get_kb(db, kb_id, context.tenant_id)
    existing = db.scalar(
        select(KnowledgeHarnessEvalCase).where(
            KnowledgeHarnessEvalCase.tenant_id == context.tenant_id,
            KnowledgeHarnessEvalCase.kb_id == kb_id,
            KnowledgeHarnessEvalCase.case_id == payload.case_id,
        )
    )
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Harness eval case already exists")
    row = KnowledgeHarnessEvalCase(
        tenant_id=context.tenant_id,
        kb_id=kb_id,
        case_id=payload.case_id,
        query=payload.query,
        business_domain=payload.business_domain,
        severity=payload.severity,
        expected_sources_json=_json_dumps(payload.expected_sources),
        expected_answer_points_json=_json_dumps(payload.expected_answer_points),
        permission_context_json=_json_dumps(payload.permission_context),
        is_active=payload.is_active,
        created_by=context.user_id,
        updated_by=context.user_id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _case_out(row)


def update_eval_case(
    db: Session,
    kb_id: int,
    case_id: str,
    payload: HarnessEvalCaseUpdateRequest,
    context: UserContext,
) -> HarnessEvalCaseOut:
    row = db.scalar(
        select(KnowledgeHarnessEvalCase).where(
            KnowledgeHarnessEvalCase.tenant_id == context.tenant_id,
            KnowledgeHarnessEvalCase.kb_id == kb_id,
            KnowledgeHarnessEvalCase.case_id == case_id,
        )
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Harness eval case not found")
    if payload.query is not None:
        row.query = payload.query
    if payload.business_domain is not None:
        row.business_domain = payload.business_domain
    if payload.severity is not None:
        row.severity = payload.severity
    if payload.expected_sources is not None:
        row.expected_sources_json = _json_dumps(payload.expected_sources)
    if payload.expected_answer_points is not None:
        row.expected_answer_points_json = _json_dumps(payload.expected_answer_points)
    if payload.permission_context is not None:
        row.permission_context_json = _json_dumps(payload.permission_context)
    if payload.is_active is not None:
        row.is_active = payload.is_active
    row.updated_by = context.user_id
    db.commit()
    db.refresh(row)
    return _case_out(row)


def delete_eval_case(db: Session, kb_id: int, case_id: str, context: UserContext) -> dict[str, bool]:
    row = db.scalar(
        select(KnowledgeHarnessEvalCase).where(
            KnowledgeHarnessEvalCase.tenant_id == context.tenant_id,
            KnowledgeHarnessEvalCase.kb_id == kb_id,
            KnowledgeHarnessEvalCase.case_id == case_id,
        )
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Harness eval case not found")
    db.delete(row)
    db.commit()
    return {"deleted": True}


def _load_policies() -> dict[str, dict[str, Any]]:
    return json.loads(POLICY_PATH.read_text(encoding="utf-8"))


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
        count = db.scalar(select(func.count(KnowledgeBaseVersion.id)).where(KnowledgeBaseVersion.kb_id == kb_id))
        return f"v{int(count or 0) + 1}"


def _seed_smoke_eval_cases(db: Session, kb: KnowledgeBase, context: UserContext) -> None:
    seed_cases = json.loads(SMOKE_EVAL_SET_PATH.read_text(encoding="utf-8"))
    for item in seed_cases:
        db.add(
            KnowledgeHarnessEvalCase(
                tenant_id=kb.tenant_id,
                kb_id=kb.id,
                case_id=item["case_id"],
                query=item["query"],
                business_domain=item.get("business_domain", ""),
                severity=item.get("severity", "normal"),
                expected_sources_json=_json_dumps(item.get("expected_sources", [])),
                expected_answer_points_json=_json_dumps(item.get("expected_answer_points", [])),
                permission_context_json=_json_dumps(item.get("permission_context", {})),
                is_active=True,
                created_by=context.user_id,
                updated_by=context.user_id,
            )
        )
    db.flush()


def _document_versions_for_version(db: Session, kb: KnowledgeBase, version_no: str) -> list[int]:
    version = db.scalar(
        select(KnowledgeBaseVersion)
        .options(selectinload(KnowledgeBaseVersion.document_snapshots))
        .where(
            KnowledgeBaseVersion.tenant_id == kb.tenant_id,
            KnowledgeBaseVersion.kb_id == kb.id,
            KnowledgeBaseVersion.version_no == version_no,
        )
    )
    if version is not None:
        return [snapshot.document_version_id for snapshot in version.document_snapshots]
    return []


def _candidate_document_versions(db: Session, kb: KnowledgeBase, candidate_version: str) -> list[int]:
    snapshot_ids = _document_versions_for_version(db, kb, candidate_version)
    if snapshot_ids:
        return snapshot_ids
    staged_rows = db.scalars(
        select(KnowledgeDocumentVersion.id).where(
            KnowledgeDocumentVersion.tenant_id == kb.tenant_id,
            KnowledgeDocumentVersion.kb_id == kb.id,
            KnowledgeDocumentVersion.status == DOCUMENT_VERSION_STATUS_STAGED,
            KnowledgeDocumentVersion.deleted_at.is_(None),
        )
    )
    return sorted(set(staged_rows))


def _active_document_versions(db: Session, kb: KnowledgeBase, baseline_version: str) -> list[int]:
    if not baseline_version:
        return []
    return _document_versions_for_version(db, kb, baseline_version)


def _version_context(
    *,
    kb: KnowledgeBase,
    baseline_version: str,
    candidate_version: str,
    baseline_doc_versions: list[int],
    candidate_doc_versions: list[int],
) -> dict[str, Any]:
    return {
        "active_version": kb.active_version or "",
        "baseline_version": baseline_version,
        "candidate_version": candidate_version,
        "baseline_document_version_ids": baseline_doc_versions,
        "candidate_document_version_ids": candidate_doc_versions,
    }


def _tokens(text: str) -> set[str]:
    normalized = "".join(ch.lower() if ch.isalnum() else " " for ch in text)
    parts = {part for part in normalized.split() if part}
    compact = "".join(normalized.split())
    bigrams = {compact[i : i + 2] for i in range(max(len(compact) - 1, 0))}
    return parts.union(bigrams)


def _is_allowed(permission_scope: dict[str, Any], permission_context: dict[str, Any]) -> bool:
    if not permission_scope:
        return True
    role_codes = set(permission_context.get("role_codes") or [])
    user_id = permission_context.get("user_id")
    allowed_roles = set(permission_scope.get("allowed_role_codes") or permission_scope.get("role_codes") or [])
    allowed_users = set(permission_scope.get("allowed_user_ids") or permission_scope.get("user_ids") or [])
    denied_users = set(permission_scope.get("denied_user_ids") or [])
    if user_id in denied_users:
        return False
    if allowed_users and user_id not in allowed_users:
        return False
    if allowed_roles and not role_codes.intersection(allowed_roles):
        return False
    return True


def _manifest_candidates(
    db: Session,
    kb: KnowledgeBase,
    *,
    kb_version: str,
    document_version_ids: list[int],
    query: str,
    permission_context: dict[str, Any],
    top_k: int,
) -> list[RetrievalCandidate]:
    if not document_version_ids:
        return []
    query_tokens = _tokens(query)
    rows = db.scalars(
        select(KnowledgeChunkManifest)
        .where(
            KnowledgeChunkManifest.tenant_id == kb.tenant_id,
            KnowledgeChunkManifest.kb_id == kb.id,
            KnowledgeChunkManifest.document_version_id.in_(document_version_ids),
        )
        .order_by(KnowledgeChunkManifest.document_version_id.asc(), KnowledgeChunkManifest.chunk_index.asc())
    )
    candidates: list[RetrievalCandidate] = []
    for row in rows:
        permission_scope = _json_loads(row.permission_scope_json, {})
        if not _is_allowed(permission_scope, permission_context):
            continue
        text_tokens = _tokens(row.chunk_text)
        overlap = len(query_tokens.intersection(text_tokens))
        contains_bonus = 1 if query and query in row.chunk_text else 0
        point_bonus = sum(1 for token in query_tokens if token and token in row.chunk_text.lower())
        score = overlap + contains_bonus + (point_bonus / max(len(query_tokens), 1))
        if score <= 0:
            continue
        source_locator = _json_loads(row.source_locator_json, {})
        source_locator.setdefault("document_id", row.document_id)
        source_locator.setdefault("section_id", row.section_id)
        source_locator.setdefault("retrieval_source", "manifest_fallback")
        candidates.append(
            RetrievalCandidate(
                id=str(row.milvus_entity_id or row.id),
                tenant_id=row.tenant_id,
                kb_id=row.kb_id,
                document_id=row.document_id,
                document_version_id=row.document_version_id,
                section_id=row.section_id,
                chunk_type=row.chunk_type,
                chunk_index=row.chunk_index,
                chunk_text=row.chunk_text,
                score=float(score),
                source_locator=source_locator,
                permission_scope=permission_scope,
                query_variant=query,
                channel="manifest_fallback",
                kb_version=kb_version,
            )
        )
    return sorted(candidates, key=lambda item: item.score, reverse=True)[:top_k]


def _expected_point_text(point: str | dict[str, Any]) -> str:
    if isinstance(point, str):
        return point
    for key in ("keyword", "fact", "text", "value"):
        value = point.get(key)
        if value:
            return str(value)
    return json.dumps(point, ensure_ascii=False)


def _source_matches(expected: dict[str, Any], chunk: RetrievalCandidate) -> bool:
    expected_doc_id = int(expected.get("document_id") or 0)
    expected_section = str(expected.get("section_path") or expected.get("section") or "")
    actual_section = str(chunk.source_locator.get("section_path") or chunk.source_locator.get("section") or "")
    doc_matches = expected_doc_id == 0 or expected_doc_id == chunk.document_id
    section_matches = not expected_section or expected_section in actual_section or actual_section in expected_section
    return doc_matches and section_matches


def _case_metrics(
    *,
    expected_sources: list[dict[str, Any]],
    expected_answer_points: list[str | dict[str, Any]],
    chunks: list[RetrievalCandidate],
    answer_text: str = "",
) -> dict[str, Any]:
    matched_indexes: set[int] = set()
    first_rank = 0
    for rank, chunk in enumerate(chunks, start=1):
        for index, expected in enumerate(expected_sources):
            if index not in matched_indexes and _source_matches(expected, chunk):
                matched_indexes.add(index)
                if not first_rank:
                    first_rank = rank
    source_count = len(expected_sources)
    recall = len(matched_indexes) / source_count if source_count else 1.0
    mrr = 1 / first_rank if first_rank else (1.0 if not expected_sources else 0.0)
    source_hit = 1.0 if matched_indexes or not expected_sources else 0.0
    answer_text = answer_text or "\n".join(chunk.chunk_text for chunk in chunks)
    points = [_expected_point_text(point) for point in expected_answer_points]
    matched_points = [point for point in points if point and point in answer_text]
    correctness = len(matched_points) / len(points) if points else source_hit
    return {
        "recall_at_k": recall,
        "mrr_at_k": mrr,
        "source_hit_at_k": source_hit,
        "answer_correctness": correctness,
        "matched_sources": len(matched_indexes),
        "expected_sources": source_count,
        "matched_answer_points": matched_points,
        "retrieved": [
            {
                "id": chunk.id,
                "document_id": chunk.document_id,
                "document_version_id": chunk.document_version_id,
                "section_id": chunk.section_id,
                "chunk_type": chunk.chunk_type,
                "chunk_index": chunk.chunk_index,
                "channel": chunk.channel,
                "score": chunk.score,
                "source_locator": chunk.source_locator,
            }
            for chunk in chunks
        ],
    }


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _evaluation_context(base_context: UserContext, permission_context: dict[str, Any]) -> UserContext:
    role_codes = [str(item) for item in permission_context.get("role_codes", base_context.role_codes) or []]
    user_id = permission_context.get("user_id", base_context.user_id)
    try:
        normalized_user_id = int(user_id)
    except (TypeError, ValueError):
        normalized_user_id = base_context.user_id
    return UserContext(
        user=base_context.user,
        user_id=normalized_user_id,
        tenant_id=base_context.tenant_id,
        role_ids=base_context.role_ids,
        role_codes=role_codes,
        permission_codes=base_context.permission_codes,
    )


def _harness_plan(query: str, top_k: int):
    intent = classify_intent(query, has_history=False)
    if intent.route not in {"RAG", "REWRITE_THEN_RAG", "FAQ_DIRECT"}:
        intent = IntentResult("KNOWLEDGE_QUERY", "RAG", 0.82, "harness_forced_rag")
    analysis = analyze_query(query, intent, has_history=False)
    plan = build_retrieval_plan(intent, analysis)
    return replace(
        plan,
        dense_top_k=max(plan.dense_top_k, top_k),
        sparse_top_k=max(plan.sparse_top_k, top_k),
        rerank_top_n=max(plan.rerank_top_n, top_k),
        context_top_n=max(min(top_k, 20), plan.context_top_n),
    )


def _run_rag_pipeline(
    db: Session,
    kb: KnowledgeBase,
    *,
    kb_version: str,
    document_version_ids: list[int],
    query: str,
    permission_context: dict[str, Any],
    top_k: int,
    context: UserContext,
) -> HarnessPipelineResult:
    eval_context = _evaluation_context(context, permission_context)
    plan = _harness_plan(query, top_k)
    query_variants = generate_query_variants(query, enabled=plan.need_variants, max_extra=2)
    candidates: list[RetrievalCandidate] = []
    milvus_filter = ""
    raw_diag: list[dict[str, Any]] = []
    retrieval_source = "app.rag.retrieval"

    try:
        candidates, milvus_filter, raw_diag = retrieve_candidates(
            context=eval_context,
            kbs=[kb],
            active_versions={kb.id: kb_version},
            document_versions={kb.id: document_version_ids},
            query_variants=query_variants,
            plan=plan,
        )
    except Exception as exc:
        raw_diag = [{"source": "app.rag.retrieval", "error": exc.__class__.__name__}]

    if not candidates:
        retrieval_source = "manifest_fallback"
        candidates = _manifest_candidates(
            db,
            kb,
            kb_version=kb_version,
            document_version_ids=document_version_ids,
            query=query,
            permission_context=permission_context,
            top_k=max(top_k, plan.rerank_top_n),
        )

    fused = rrf_fuse(candidates, k=plan.rrf_k)
    reranked = rerank_candidates(query, fused, top_n=max(top_k, plan.rerank_top_n))
    context_result = build_context(
        db,
        reranked,
        plan=plan,
        context=eval_context,
        allowed_document_versions={kb.id: document_version_ids},
    )
    answer = generate_answer(query, context_result.prompt_context, context_result.sources)
    metrics = _case_metrics(
        expected_sources=[],
        expected_answer_points=[],
        chunks=context_result.selected,
        answer_text=answer,
    )
    trace = {
        "retrieval_source": retrieval_source,
        "retrieval_plan": plan.as_dict(),
        "query_variants": query_variants,
        "milvus_filter": milvus_filter,
        "raw_candidates": [item.as_dict() for item in candidates[:20]] or raw_diag[:20],
        "rrf_candidates": [item.as_dict() for item in fused[:20]],
        "rerank_candidates": [item.as_dict() for item in reranked[:20]],
        **context_as_dict(context_result),
        "answer": answer,
    }
    return HarnessPipelineResult(
        metrics=metrics,
        answer=answer,
        trace=trace,
        candidates=reranked,
        selected=context_result.selected,
    )


def _latest_quality_results(db: Session, kb: KnowledgeBase, document_version_ids: list[int]) -> dict[int, KnowledgeQualityGateResult]:
    if not document_version_ids:
        return {}
    rows = list(
        db.scalars(
            select(KnowledgeQualityGateResult)
            .where(
                KnowledgeQualityGateResult.tenant_id == kb.tenant_id,
                KnowledgeQualityGateResult.kb_id == kb.id,
                KnowledgeQualityGateResult.document_version_id.in_(document_version_ids),
            )
            .order_by(KnowledgeQualityGateResult.created_at.desc(), KnowledgeQualityGateResult.id.desc())
        )
    )
    result: dict[int, KnowledgeQualityGateResult] = {}
    for row in rows:
        result.setdefault(row.document_version_id, row)
    return result


def _ingestion_stage_result(db: Session, kb: KnowledgeBase, document_version_ids: list[int]) -> dict[str, Any]:
    versions = list(
        db.scalars(
            select(KnowledgeDocumentVersion).where(
                KnowledgeDocumentVersion.tenant_id == kb.tenant_id,
                KnowledgeDocumentVersion.kb_id == kb.id,
                KnowledgeDocumentVersion.id.in_(document_version_ids) if document_version_ids else False,
            )
        )
    )
    quality_by_version = _latest_quality_results(db, kb, document_version_ids)
    chunk_rows = list(
        db.scalars(
            select(KnowledgeChunkManifest).where(
                KnowledgeChunkManifest.tenant_id == kb.tenant_id,
                KnowledgeChunkManifest.kb_id == kb.id,
                KnowledgeChunkManifest.document_version_id.in_(document_version_ids) if document_version_ids else False,
            )
        )
    )
    permission_missing = 0
    for chunk in chunk_rows:
        scope = _json_loads(chunk.permission_scope_json, {})
        if not isinstance(scope, dict) or not scope:
            permission_missing += 1

    documents: list[dict[str, Any]] = []
    blocking_reasons: list[str] = []
    warn_reasons: list[str] = []
    for version in versions:
        quality = quality_by_version.get(version.id)
        issue_summary = _json_loads(quality.issue_summary_json, {}) if quality is not None else {}
        issue_codes = issue_summary.get("issue_codes", []) if isinstance(issue_summary, dict) else []
        item = {
            "document_id": version.document_id,
            "document_version_id": version.id,
            "document_version_no": version.version_no,
            "status": version.status,
            "quality_gate_result": version.quality_gate_result,
            "review_status": version.review_status,
            "chunk_count": version.chunk_count,
            "parse_success_rate": float(quality.parse_success_rate) if quality is not None else None,
            "empty_chunk_ratio": float(quality.empty_chunk_ratio) if quality is not None else None,
            "duplicate_chunk_ratio": float(quality.duplicate_chunk_ratio) if quality is not None else None,
            "low_quality_chunk_ratio": float(quality.low_quality_chunk_ratio) if quality is not None else None,
            "faq_empty_ratio": float(quality.faq_empty_ratio) if quality is not None and quality.faq_empty_ratio is not None else None,
            "faq_duplicate_ratio": (
                float(quality.faq_duplicate_ratio) if quality is not None and quality.faq_duplicate_ratio is not None else None
            ),
            "faq_body_conflict_count": (
                int(quality.faq_body_conflict_count) if quality is not None and quality.faq_body_conflict_count is not None else None
            ),
            "issue_codes": issue_codes,
        }
        documents.append(item)
        if version.status == DOCUMENT_VERSION_STATUS_INDEX_FAILED or (quality is not None and quality.gate_result == "BLOCK"):
            blocking_reasons.append(f"document_version:{version.id}:quality_gate_blocked")
        elif quality is not None and quality.gate_result == "WARN":
            warn_reasons.append(f"document_version:{version.id}:quality_gate_warn")

    total_chunks = len(chunk_rows)
    status_value = "PASS"
    if blocking_reasons:
        status_value = "BLOCK"
    elif warn_reasons:
        status_value = "WARN"
    return {
        "stage": "ingestion",
        "status": status_value,
        "document_version_ids": document_version_ids,
        "documents": documents,
        "chunk_summary": {
            "total_chunks": total_chunks,
            "permission_scope_missing_count": permission_missing,
            "permission_scope_complete_ratio": (
                round((total_chunks - permission_missing) / total_chunks, 4) if total_chunks else 1.0
            ),
        },
        "blocking_reasons": blocking_reasons,
        "warnings": warn_reasons,
    }


def evaluate_gate(
    *,
    policy: dict[str, Any],
    candidate_metrics: dict[str, float],
    baseline_metrics: dict[str, float],
    critical_regression_count: int,
    lost_source_count: int,
    permission_regression_count: int,
    permission_leakage_count: int,
) -> tuple[str, list[str], bool]:
    failed_reasons: list[str] = []
    deltas = {
        "recall_delta": candidate_metrics["recall_at_k"] - baseline_metrics["recall_at_k"],
        "mrr_delta": candidate_metrics["mrr_at_k"] - baseline_metrics["mrr_at_k"],
        "source_hit_delta": candidate_metrics["source_hit_at_k"] - baseline_metrics["source_hit_at_k"],
        "answer_correctness_delta": candidate_metrics["answer_correctness"] - baseline_metrics["answer_correctness"],
    }
    if permission_leakage_count > int(policy["permission_leakage_count"]):
        return HARNESS_STATUS_BLOCKED_PERMISSION_LEAK, ["permission_leakage_count"], False

    for key in ("recall_at_k", "mrr_at_k", "source_hit_at_k", "answer_correctness"):
        if candidate_metrics[key] < float(policy[key]):
            failed_reasons.append(key)
    if failed_reasons:
        return HARNESS_STATUS_FAILED_ABSOLUTE, failed_reasons, False

    regression_failed = []
    delta_policy_keys = {
        "recall_delta": "recall_delta_min",
        "mrr_delta": "mrr_delta_min",
        "source_hit_delta": "source_hit_delta_min",
        "answer_correctness_delta": "answer_correctness_delta_min",
    }
    for key, policy_key in delta_policy_keys.items():
        if deltas[key] < float(policy[policy_key]):
            regression_failed.append(key)
    if critical_regression_count > int(policy["critical_regression_count"]):
        regression_failed.append("critical_regression_count")
    if lost_source_count > int(policy["lost_source_count"]):
        regression_failed.append("lost_source_count")
    if permission_regression_count > int(policy["permission_regression_count"]):
        regression_failed.append("permission_regression_count")
    if regression_failed:
        override_allowed = bool(policy.get("allow_non_critical_override")) and critical_regression_count == 0
        return HARNESS_STATUS_FAILED_REGRESSION, regression_failed, override_allowed
    return HARNESS_STATUS_PASSED, [], False


def run_harness(
    db: Session,
    kb_id: int,
    payload: HarnessRunRequest,
    context: UserContext,
) -> HarnessRunOut:
    kb = _get_kb(db, kb_id, context.tenant_id)
    cases = list(
        db.scalars(
            select(KnowledgeHarnessEvalCase).where(
                KnowledgeHarnessEvalCase.tenant_id == kb.tenant_id,
                KnowledgeHarnessEvalCase.kb_id == kb.id,
                KnowledgeHarnessEvalCase.is_active.is_(True),
            )
        )
    )
    if not cases and payload.seed_smoke_if_empty:
        _seed_smoke_eval_cases(db, kb, context)
        cases = list(
            db.scalars(
                select(KnowledgeHarnessEvalCase).where(
                    KnowledgeHarnessEvalCase.tenant_id == kb.tenant_id,
                    KnowledgeHarnessEvalCase.kb_id == kb.id,
                    KnowledgeHarnessEvalCase.is_active.is_(True),
                )
            )
        )
    if not cases:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No active harness eval cases")

    policies = _load_policies()
    policy_name = payload.gate_policy
    if policy_name not in policies:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unknown harness gate policy")
    policy = policies[policy_name]
    baseline_version = payload.baseline_version or kb.active_version or ""
    candidate_version = payload.candidate_version or _next_version_no(db, kb.id)
    baseline_doc_versions = _active_document_versions(db, kb, baseline_version)
    candidate_doc_versions = _candidate_document_versions(db, kb, candidate_version)
    version_context = _version_context(
        kb=kb,
        baseline_version=baseline_version,
        candidate_version=candidate_version,
        baseline_doc_versions=baseline_doc_versions,
        candidate_doc_versions=candidate_doc_versions,
    )
    ingestion_stage = _ingestion_stage_result(db, kb, candidate_doc_versions)

    case_results: list[dict[str, Any]] = []
    regression_cases: list[dict[str, Any]] = []
    permission_leakage_count = 0
    critical_regression_count = 0
    lost_source_count = 0
    permission_regression_count = 0

    ingestion_blocked = ingestion_stage["status"] == "BLOCK"
    if not ingestion_blocked:
        for case in cases:
            expected_sources = _json_loads(case.expected_sources_json, [])
            expected_points = _json_loads(case.expected_answer_points_json, [])
            permission_context = _json_loads(case.permission_context_json, {})
            baseline_run = _run_rag_pipeline(
                db,
                kb,
                kb_version=baseline_version,
                document_version_ids=baseline_doc_versions,
                query=case.query,
                permission_context=permission_context,
                top_k=payload.top_k,
                context=context,
            )
            candidate_run = _run_rag_pipeline(
                db,
                kb,
                kb_version=candidate_version,
                document_version_ids=candidate_doc_versions,
                query=case.query,
                permission_context=permission_context,
                top_k=payload.top_k,
                context=context,
            )
            denied_context = dict(permission_context)
            denied_context["role_codes"] = permission_context.get("leak_check_role_codes", [])
            denied_context["user_id"] = permission_context.get("leak_check_user_id", -1)
            denied_run = _run_rag_pipeline(
                db,
                kb,
                kb_version=candidate_version,
                document_version_ids=candidate_doc_versions,
                query=case.query,
                permission_context=denied_context,
                top_k=payload.top_k,
                context=context,
            )
            leaked = [
                chunk
                for chunk in denied_run.selected
                if chunk.permission_scope and not _is_allowed(chunk.permission_scope, {"role_codes": [], "user_id": -1})
            ]
            baseline = _case_metrics(
                expected_sources=expected_sources,
                expected_answer_points=expected_points,
                chunks=baseline_run.selected,
                answer_text=baseline_run.answer,
            )
            candidate = _case_metrics(
                expected_sources=expected_sources,
                expected_answer_points=expected_points,
                chunks=candidate_run.selected,
                answer_text=candidate_run.answer,
            )
            case_permission_leakage = len(leaked)
            permission_leakage_count += case_permission_leakage
            baseline_passed = baseline["source_hit_at_k"] >= 1 and baseline["answer_correctness"] >= 0.7
            candidate_passed = candidate["source_hit_at_k"] >= 1 and candidate["answer_correctness"] >= 0.7
            critical = case.severity.lower() == "critical"
            if baseline_passed and not candidate_passed:
                if critical:
                    critical_regression_count += 1
                regression_cases.append({"case_id": case.case_id, "severity": case.severity, "reason": "candidate_failed"})
            if critical and baseline["matched_sources"] > candidate["matched_sources"]:
                lost_source_count += 1
            if case_permission_leakage:
                permission_regression_count += 1
            case_results.append(
                {
                    "case_id": case.case_id,
                    "query": case.query,
                    "severity": case.severity,
                    "business_domain": case.business_domain,
                    "expected_sources": expected_sources,
                    "expected_answer_points": expected_points,
                    "permission_context": permission_context,
                    "baseline": {
                        **baseline,
                        "answer": baseline_run.answer,
                        "trace": baseline_run.trace,
                    },
                    "candidate": {
                        **candidate,
                        "answer": candidate_run.answer,
                        "trace": candidate_run.trace,
                    },
                    "permission_leakage": {
                        "count": case_permission_leakage,
                        "leaked_chunks": [item.as_dict() for item in leaked],
                        "trace": denied_run.trace,
                    },
                    "permission_leakage_count": case_permission_leakage,
                    "passed": candidate_passed and case_permission_leakage == 0,
                }
            )

    baseline_metrics = {
        "recall_at_k": _mean([item["baseline"]["recall_at_k"] for item in case_results]),
        "mrr_at_k": _mean([item["baseline"]["mrr_at_k"] for item in case_results]),
        "source_hit_at_k": _mean([item["baseline"]["source_hit_at_k"] for item in case_results]),
        "answer_correctness": _mean([item["baseline"]["answer_correctness"] for item in case_results]),
    }
    candidate_metrics = {
        "recall_at_k": _mean([item["candidate"]["recall_at_k"] for item in case_results]),
        "mrr_at_k": _mean([item["candidate"]["mrr_at_k"] for item in case_results]),
        "source_hit_at_k": _mean([item["candidate"]["source_hit_at_k"] for item in case_results]),
        "answer_correctness": _mean([item["candidate"]["answer_correctness"] for item in case_results]),
    }
    if ingestion_blocked:
        run_status = HARNESS_STATUS_FAILED_ABSOLUTE
        failed_reasons = ["ingestion_quality_blocked", *ingestion_stage["blocking_reasons"]]
        override_allowed = False
    else:
        run_status, failed_reasons, override_allowed = evaluate_gate(
            policy=policy,
            candidate_metrics=candidate_metrics,
            baseline_metrics=baseline_metrics,
            critical_regression_count=critical_regression_count,
            lost_source_count=lost_source_count,
            permission_regression_count=permission_regression_count,
            permission_leakage_count=permission_leakage_count,
        )
    passed_cases = sum(1 for item in case_results if item["passed"])
    retrieval_stage = {
        "stage": "retrieval",
        "status": "PASS" if permission_leakage_count == 0 and not failed_reasons else "FAIL",
        "baseline": {
            "recall_at_k": baseline_metrics["recall_at_k"],
            "mrr_at_k": baseline_metrics["mrr_at_k"],
            "source_hit_at_k": baseline_metrics["source_hit_at_k"],
        },
        "candidate": {
            "recall_at_k": candidate_metrics["recall_at_k"],
            "mrr_at_k": candidate_metrics["mrr_at_k"],
            "source_hit_at_k": candidate_metrics["source_hit_at_k"],
            "permission_leakage_count": permission_leakage_count,
        },
    }
    generation_stage = {
        "stage": "generation",
        "status": "PASS" if candidate_metrics["answer_correctness"] >= float(policy["answer_correctness"]) else "FAIL",
        "baseline": {"answer_correctness": baseline_metrics["answer_correctness"]},
        "candidate": {"answer_correctness": candidate_metrics["answer_correctness"]},
    }
    overall_stage = {
        "stage": "overall",
        "status": run_status,
        "total_case_count": len(cases),
        "evaluated_case_count": len(case_results),
        "passed_case_count": passed_cases,
        "failed_reasons": failed_reasons,
    }
    metrics = {
        "version_context": version_context,
        "baseline": baseline_metrics,
        "candidate": candidate_metrics,
        "delta": {
            "recall_at_k": candidate_metrics["recall_at_k"] - baseline_metrics["recall_at_k"],
            "mrr_at_k": candidate_metrics["mrr_at_k"] - baseline_metrics["mrr_at_k"],
            "source_hit_at_k": candidate_metrics["source_hit_at_k"] - baseline_metrics["source_hit_at_k"],
            "answer_correctness": candidate_metrics["answer_correctness"] - baseline_metrics["answer_correctness"],
        },
        "policy": policy,
        "stage_results": {
            "ingestion": ingestion_stage,
            "retrieval": retrieval_stage,
            "generation": generation_stage,
            "overall": overall_stage,
        },
    }
    row = KnowledgeHarnessRun(
        tenant_id=kb.tenant_id,
        kb_id=kb.id,
        baseline_version=baseline_version,
        candidate_version=candidate_version,
        gate_policy=policy_name,
        status=run_status,
        score=_decimal(candidate_metrics["answer_correctness"]),
        recall_at_k=_decimal(candidate_metrics["recall_at_k"]),
        mrr_at_k=_decimal(candidate_metrics["mrr_at_k"]),
        source_hit_at_k=_decimal(candidate_metrics["source_hit_at_k"]),
        answer_correctness=_decimal(candidate_metrics["answer_correctness"]),
        recall_delta=_decimal(metrics["delta"]["recall_at_k"]),
        mrr_delta=_decimal(metrics["delta"]["mrr_at_k"]),
        source_hit_delta=_decimal(metrics["delta"]["source_hit_at_k"]),
        answer_correctness_delta=_decimal(metrics["delta"]["answer_correctness"]),
        critical_regression_count=critical_regression_count,
        lost_source_count=lost_source_count,
        permission_regression_count=permission_regression_count,
        permission_leakage_count=permission_leakage_count,
        total_case_count=len(cases),
        passed_case_count=passed_cases,
        metrics_json=_json_dumps(metrics),
        case_results_json=_json_dumps(case_results),
        regression_cases_json=_json_dumps(regression_cases),
        failed_reasons_json=_json_dumps(failed_reasons),
        override_allowed=override_allowed,
        error_message=";".join(failed_reasons),
        finished_at=datetime.now(timezone.utc),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return harness_run_out(row)


def list_harness_runs(db: Session, kb_id: int, context: UserContext) -> list[HarnessRunOut]:
    _get_kb(db, kb_id, context.tenant_id)
    rows = db.scalars(
        select(KnowledgeHarnessRun)
        .where(KnowledgeHarnessRun.tenant_id == context.tenant_id, KnowledgeHarnessRun.kb_id == kb_id)
        .order_by(KnowledgeHarnessRun.created_at.desc())
    )
    return [harness_run_out(row) for row in rows]


def get_harness_run(db: Session, kb_id: int, run_id: int, context: UserContext) -> HarnessRunOut:
    row = db.scalar(
        select(KnowledgeHarnessRun).where(
            KnowledgeHarnessRun.id == run_id,
            KnowledgeHarnessRun.tenant_id == context.tenant_id,
            KnowledgeHarnessRun.kb_id == kb_id,
        )
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Harness run not found")
    return harness_run_out(row)


def override_harness_run(
    db: Session,
    kb_id: int,
    run_id: int,
    payload: HarnessOverrideRequest,
    context: UserContext,
) -> HarnessRunOut:
    row = db.scalar(
        select(KnowledgeHarnessRun).where(
            KnowledgeHarnessRun.id == run_id,
            KnowledgeHarnessRun.tenant_id == context.tenant_id,
            KnowledgeHarnessRun.kb_id == kb_id,
        )
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Harness run not found")
    if row.status == HARNESS_STATUS_BLOCKED_PERMISSION_LEAK or row.permission_leakage_count > 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Permission leakage cannot be overridden")
    if row.critical_regression_count > 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Critical regression cannot be overridden")
    if not row.override_allowed:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="This harness result cannot be overridden")
    row.override_reason = payload.reason
    row.overridden_by = context.user_id
    row.overridden_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row)
    return harness_run_out(row)
