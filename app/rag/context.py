from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.dependencies import UserContext
from app.kb.models import KnowledgeChunkManifest, KnowledgeDocument
from app.rag.plan import RetrievalPlan
from app.rag.retrieval import RetrievalCandidate
from app.rag.schemas import ChatSource


@dataclass
class ContextResult:
    selected: list[RetrievalCandidate]
    rejected: list[dict[str, Any]]
    sources: list[ChatSource]
    prompt_context: str

    def selected_dicts(self) -> list[dict[str, Any]]:
        return [asdict(item) for item in self.selected]


def build_context(
    db: Session,
    candidates: list[RetrievalCandidate],
    *,
    plan: RetrievalPlan,
    context: UserContext,
    allowed_document_versions: dict[int, list[int]],
) -> ContextResult:
    selected: list[RetrievalCandidate] = []
    rejected: list[dict[str, Any]] = []
    seen: set[str] = set()
    total_chars = 0
    ordered_candidates = _order_candidates(candidates, prefer_table=plan.prefer_table)

    for candidate in ordered_candidates:
        reason = _reject_reason(candidate, plan=plan, context=context, allowed_document_versions=allowed_document_versions)
        if reason:
            rejected.append({"chunk_id": candidate.id, "reason": reason, "score": candidate.score})
            continue
        if candidate.id in seen:
            rejected.append({"chunk_id": candidate.id, "reason": "duplicate_chunk", "score": candidate.score})
            continue
        text = _content_for_candidate(db, candidate)
        if not text:
            rejected.append({"chunk_id": candidate.id, "reason": "empty_content", "score": candidate.score})
            continue
        candidate.chunk_text = text[: plan.max_single_context_chars]
        if total_chars + len(candidate.chunk_text) > plan.max_context_chars:
            rejected.append({"chunk_id": candidate.id, "reason": "context_length_limit", "score": candidate.score})
            continue
        selected.append(candidate)
        seen.add(candidate.id)
        total_chars += len(candidate.chunk_text)
        if len(selected) >= plan.context_top_n:
            break

    selected = _merge_adjacent_chunks(selected, max_single_context_chars=plan.max_single_context_chars)
    sources = [_source_for_candidate(db, item) for item in selected]
    prompt_context = _format_prompt_context(sources)
    return ContextResult(selected=selected, rejected=rejected, sources=sources, prompt_context=prompt_context)


def apply_faq_context_policy(candidates: list[RetrievalCandidate], *, direct_threshold: float) -> list[RetrievalCandidate]:
    faq_candidates = [item for item in candidates if item.chunk_type.upper() == "FAQ"]
    body_candidates = [item for item in candidates if item.chunk_type.upper() != "FAQ"]
    if not faq_candidates:
        return candidates

    faq_candidates = sorted(faq_candidates, key=lambda item: item.score, reverse=True)
    high = [item for item in faq_candidates if item.score >= direct_threshold]
    medium = [item for item in faq_candidates if direct_threshold > item.score >= max(0.55, direct_threshold - 0.2)]
    low = [item for item in faq_candidates if item.score < max(0.55, direct_threshold - 0.2)]
    if high:
        return high[:1] + body_candidates + medium[:1]
    return medium[:2] + body_candidates + low


def is_high_confidence_faq_source(source: ChatSource, *, direct_threshold: float) -> bool:
    return source.chunk_type.upper() == "FAQ" and source.score >= direct_threshold


def has_conflicting_context(selected: list[RetrievalCandidate]) -> bool:
    for candidate in selected:
        locator = candidate.source_locator or {}
        scope = candidate.permission_scope or {}
        flags = _as_string_set(locator.get("quality_flags")) | _as_string_set(scope.get("quality_flags"))
        if locator.get("conflict") is True or scope.get("conflict") is True:
            return True
        if {"FAQ_BODY_CONFLICT_BLOCKED", "CONFLICTING_CONTEXT", "BODY_CONFLICT"}.intersection(flags):
            return True
    return False


def has_low_quality_context(selected: list[RetrievalCandidate]) -> bool:
    return any(
        str((candidate.source_locator or {}).get("quality_level", "")).upper() == "LOW"
        or str((candidate.permission_scope or {}).get("quality_level", "")).upper() == "LOW"
        for candidate in selected
    )


def _as_string_set(value: Any) -> set[str]:
    if isinstance(value, str):
        return {value.upper()}
    if isinstance(value, list):
        return {str(item).upper() for item in value}
    return set()


def _order_candidates(candidates: list[RetrievalCandidate], *, prefer_table: bool) -> list[RetrievalCandidate]:
    if not prefer_table:
        return candidates
    return sorted(candidates, key=lambda item: (item.chunk_type.upper() != "TABLE", -item.score))


def _merge_adjacent_chunks(candidates: list[RetrievalCandidate], *, max_single_context_chars: int) -> list[RetrievalCandidate]:
    merged: list[RetrievalCandidate] = []
    for candidate in candidates:
        if merged and _is_adjacent_chunk(merged[-1], candidate):
            previous = merged[-1]
            previous.chunk_text = f"{previous.chunk_text}\n{candidate.chunk_text}"[:max_single_context_chars]
            previous.score = max(previous.score, candidate.score)
            continue
        merged.append(candidate)
    return merged


def _is_adjacent_chunk(left: RetrievalCandidate, right: RetrievalCandidate) -> bool:
    return (
        left.tenant_id == right.tenant_id
        and left.kb_id == right.kb_id
        and left.document_id == right.document_id
        and left.document_version_id == right.document_version_id
        and left.chunk_type == right.chunk_type
        and abs(left.chunk_index - right.chunk_index) == 1
    )


def _reject_reason(
    candidate: RetrievalCandidate,
    *,
    plan: RetrievalPlan,
    context: UserContext,
    allowed_document_versions: dict[int, list[int]],
) -> str:
    if candidate.score < plan.min_context_score:
        return "below_min_context_score"
    if candidate.tenant_id != context.tenant_id:
        return "tenant_mismatch"
    if candidate.document_version_id not in allowed_document_versions.get(candidate.kb_id, []):
        return "document_version_not_active"
    return _permission_reject_reason(candidate, context)


def _permission_reject_reason(candidate: RetrievalCandidate, context: UserContext) -> str:
    scope = candidate.permission_scope or {}
    visibility_scope = str(scope.get("visibility_scope", "TENANT")).upper()
    if visibility_scope == "TENANT":
        return ""

    allowed_users = {int(item) for item in scope.get("allowed_user_ids", []) if str(item).isdigit()}
    if allowed_users and context.user_id not in allowed_users:
        return "user_not_allowed"

    allowed_roles = {str(item) for item in scope.get("allowed_role_codes", [])}
    if allowed_roles and not allowed_roles.intersection(context.role_codes):
        return "role_not_allowed"

    # 当前索引元数据尚未写入部门字段；后续有字段时在这里增加强校验。
    return ""


def _content_for_candidate(db: Session | None, candidate: RetrievalCandidate) -> str:
    if db is None:
        return candidate.chunk_text
    manifest = db.scalar(
        select(KnowledgeChunkManifest).where(
            KnowledgeChunkManifest.tenant_id == candidate.tenant_id,
            KnowledgeChunkManifest.kb_id == candidate.kb_id,
            KnowledgeChunkManifest.document_version_id == candidate.document_version_id,
            KnowledgeChunkManifest.milvus_entity_id == candidate.id,
        )
    )
    if manifest is not None and manifest.parent_chunk_id:
        parent = db.get(KnowledgeChunkManifest, manifest.parent_chunk_id)
        if parent is not None and parent.chunk_text:
            return parent.chunk_text
    if manifest is not None and manifest.source_locator_json and not candidate.source_locator:
        try:
            candidate.source_locator = json.loads(manifest.source_locator_json)
        except json.JSONDecodeError:
            pass
    return candidate.chunk_text


def _source_for_candidate(db: Session | None, candidate: RetrievalCandidate) -> ChatSource:
    document = db.get(KnowledgeDocument, candidate.document_id) if db is not None else None
    locator = candidate.source_locator or {}
    section = str(locator.get("section_path") or locator.get("section") or "")
    page_start = locator.get("page_start") or locator.get("page")
    page_end = locator.get("page_end") or page_start
    faq_tags = locator.get("faq_tags", [])
    if isinstance(faq_tags, str):
        faq_tags = [item.strip() for item in faq_tags.split(",") if item.strip()]
    if not isinstance(faq_tags, list):
        faq_tags = []
    faq_confidence = locator.get("faq_confidence")
    try:
        normalized_faq_confidence = float(faq_confidence) if faq_confidence is not None else None
    except (TypeError, ValueError):
        normalized_faq_confidence = None
    return ChatSource(
        chunk_id=candidate.id,
        document_id=candidate.document_id,
        document_version_id=candidate.document_version_id,
        document_name=document.name if document is not None else str(locator.get("document_name", "")),
        section=section,
        page_start=int(page_start) if page_start else None,
        page_end=int(page_end) if page_end else None,
        score=round(float(candidate.score), 6),
        excerpt=candidate.chunk_text[:240],
        chunk_type=candidate.chunk_type,
        kb_id=candidate.kb_id,
        kb_version=candidate.kb_version,
        faq_question=str(locator.get("faq_question", "")),
        faq_answer=str(locator.get("faq_answer", "")),
        faq_category=str(locator.get("faq_category", "")),
        faq_tags=[str(item) for item in faq_tags],
        faq_confidence=normalized_faq_confidence,
        faq_hit_type=str(locator.get("faq_hit_type", "")),
    )


def _format_prompt_context(sources: list[ChatSource]) -> str:
    blocks: list[str] = []
    for index, source in enumerate(sources, start=1):
        blocks.append(
            "\n".join(
                [
                    f"[来源{index}]",
                    f"document_name: {source.document_name}",
                    f"document_id: {source.document_id}",
                    f"document_version_id: {source.document_version_id}",
                    f"kb_id: {source.kb_id}",
                    f"kb_version: {source.kb_version}",
                    f"page: {source.page_start or ''}",
                    f"section: {source.section}",
                    f"score: {source.score}",
                    f"faq_question: {source.faq_question}",
                    f"faq_category: {source.faq_category}",
                    f"faq_hit_type: {source.faq_hit_type}",
                    f"content: {source.excerpt}",
                ]
            )
        )
    return "\n\n".join(blocks)


def context_as_dict(result: ContextResult) -> dict[str, Any]:
    return {
        "context_selected": result.selected_dicts(),
        "context_rejected": result.rejected,
        "sources": [item.model_dump() for item in result.sources],
    }
