from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from pymilvus import AnnSearchRequest, RRFRanker
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.dependencies import UserContext
from app.documents.embedding import encode_sparse_texts, encode_texts
from app.documents.milvus import collection_name_for, get_milvus_client
from app.kb.constants import KB_STATUS_ENABLED
from app.kb.models import KnowledgeBase, KnowledgeBaseVersion, KnowledgeBaseVersionDocumentSnapshot
from app.rag.plan import RetrievalPlan


@dataclass
class RetrievalCandidate:
    id: str
    tenant_id: str
    kb_id: int
    document_id: int
    document_version_id: int
    section_id: int
    chunk_type: str
    chunk_index: int
    chunk_text: str
    score: float
    source_locator: dict[str, Any]
    permission_scope: dict[str, Any]
    query_variant: str
    channel: str
    kb_version: str = ""

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def resolve_active_scope(
    db: Session,
    context: UserContext,
    kb_ids: list[int] | None,
) -> tuple[list[KnowledgeBase], dict[int, str], dict[int, list[int]]]:
    query = select(KnowledgeBase).where(
        KnowledgeBase.tenant_id == context.tenant_id,
        KnowledgeBase.status == KB_STATUS_ENABLED,
        KnowledgeBase.deleted_at.is_(None),
        KnowledgeBase.active_version.is_not(None),
    )
    if kb_ids:
        query = query.where(KnowledgeBase.id.in_(kb_ids))
    kbs = [kb for kb in db.scalars(query) if _can_access_kb(kb, context)]
    active_versions: dict[int, str] = {}
    document_versions: dict[int, list[int]] = {}
    for kb in kbs:
        active_versions[kb.id] = str(kb.active_version)
        version = db.scalar(
            select(KnowledgeBaseVersion).where(
                KnowledgeBaseVersion.tenant_id == context.tenant_id,
                KnowledgeBaseVersion.kb_id == kb.id,
                KnowledgeBaseVersion.version_no == kb.active_version,
            )
        )
        if version is None:
            document_versions[kb.id] = []
            continue
        rows = list(
            db.scalars(
                select(KnowledgeBaseVersionDocumentSnapshot).where(
                    KnowledgeBaseVersionDocumentSnapshot.tenant_id == context.tenant_id,
                    KnowledgeBaseVersionDocumentSnapshot.kb_id == kb.id,
                    KnowledgeBaseVersionDocumentSnapshot.kb_version_id == version.id,
                )
            )
        )
        document_versions[kb.id] = [row.document_version_id for row in rows]
    return kbs, active_versions, document_versions


def _can_access_kb(kb: KnowledgeBase, context: UserContext) -> bool:
    visibility_scope = str(kb.visibility_scope or "TENANT").upper()
    if visibility_scope == "TENANT":
        return True
    if visibility_scope == "USER":
        return kb.created_by == context.user_id or kb.updated_by == context.user_id
    if visibility_scope == "ROLE":
        # 当前知识库表尚未持久化 allowed_role_codes；ROLE 先要求用户至少具备业务角色，
        # chunk 级 allowed_role_codes 会在 Milvus 召回后再次强校验。
        return bool(context.role_codes)
    return False


def build_milvus_filter(
    *,
    tenant_id: str,
    kb_id: int,
    document_version_ids: list[int],
    role_codes: list[str],
    user_id: int,
) -> str:
    if not document_version_ids:
        return "id == \"__none__\""
    doc_ids = ", ".join(str(item) for item in sorted(set(document_version_ids)))
    clauses = [
        f'tenant_id == "{tenant_id}"',
        f"kb_id == {kb_id}",
        f"document_version_id in [{doc_ids}]",
    ]
    # JSON permission filtering in Milvus is kept conservative here; final permission is rechecked in context governance.
    _ = role_codes, user_id
    return " and ".join(clauses)


def retrieve_candidates(
    *,
    context: UserContext,
    kbs: list[KnowledgeBase],
    active_versions: dict[int, str],
    document_versions: dict[int, list[int]],
    query_variants: list[str],
    plan: RetrievalPlan,
) -> tuple[list[RetrievalCandidate], str, list[dict[str, Any]]]:
    if not plan.run_retrieval or not query_variants:
        return [], "", []

    dense_vectors = encode_texts(query_variants)
    sparse_vectors = encode_sparse_texts(query_variants)
    client = get_milvus_client()
    all_candidates: list[RetrievalCandidate] = []
    diagnostics: list[dict[str, Any]] = []
    filter_exprs: list[str] = []

    for kb in kbs:
        collection = collection_name_for(context.tenant_id, kb.id)
        if not client.has_collection(collection):
            continue
        expr = build_milvus_filter(
            tenant_id=context.tenant_id,
            kb_id=kb.id,
            document_version_ids=document_versions.get(kb.id, []),
            role_codes=context.role_codes,
            user_id=context.user_id,
        )
        filter_exprs.append(f"{collection}: {expr}")
        for index, query in enumerate(query_variants):
            dense = dense_vectors[index] if index < len(dense_vectors) else []
            sparse = sparse_vectors[index] if index < len(sparse_vectors) else {}
            if not dense:
                continue
            candidates = _hybrid_search_collection(
                client=client,
                collection=collection,
                expr=expr,
                dense_vector=dense,
                sparse_vector=sparse,
                query_variant=query,
                plan=plan,
                kb_version=active_versions.get(kb.id, ""),
            )
            for candidate in candidates:
                candidate.source_locator = dict(candidate.source_locator or {})
                candidate.source_locator.setdefault("kb_type", str(kb.kb_type or "DOCUMENT"))
            diagnostics.extend(item.as_dict() for item in candidates)
            all_candidates.extend(candidates)
    return all_candidates, " | ".join(filter_exprs), diagnostics


def _hybrid_search_collection(
    *,
    client,
    collection: str,
    expr: str,
    dense_vector: list[float],
    sparse_vector: dict[int, float],
    query_variant: str,
    plan: RetrievalPlan,
    kb_version: str,
) -> list[RetrievalCandidate]:
    output_fields = [
        "tenant_id",
        "kb_id",
        "document_id",
        "document_version_id",
        "section_id",
        "chunk_type",
        "chunk_index",
        "chunk_text",
        "source_locator",
        "permission_scope",
    ]
    try:
        requests = [
            AnnSearchRequest(
                data=[dense_vector],
                anns_field="dense_vector",
                param={"metric_type": "COSINE", "params": {}},
                limit=plan.dense_top_k,
                expr=expr,
            )
        ]
        if sparse_vector:
            requests.append(
                AnnSearchRequest(
                    data=[sparse_vector],
                    anns_field="sparse_vector",
                    param={"metric_type": "IP", "params": {}},
                    limit=plan.sparse_top_k,
                    expr=expr,
                )
            )
        raw_results = client.hybrid_search(
            collection_name=collection,
            reqs=requests,
            ranker=RRFRanker(plan.rrf_k),
            limit=max(plan.dense_top_k, plan.sparse_top_k),
            output_fields=output_fields,
        )
    except Exception:
        return []

    candidates: list[RetrievalCandidate] = []
    for hits in raw_results:
        for hit in hits:
            entity = getattr(hit, "entity", {}) or {}
            getter = entity.get if hasattr(entity, "get") else lambda key, default=None: getattr(entity, key, default)
            candidates.append(
                RetrievalCandidate(
                    id=str(getattr(hit, "id", getter("id", ""))),
                    tenant_id=str(getter("tenant_id", "")),
                    kb_id=int(getter("kb_id", 0)),
                    document_id=int(getter("document_id", 0)),
                    document_version_id=int(getter("document_version_id", 0)),
                    section_id=int(getter("section_id", 0)),
                    chunk_type=str(getter("chunk_type", "")),
                    chunk_index=int(getter("chunk_index", 0)),
                    chunk_text=str(getter("chunk_text", "")),
                    score=float(getattr(hit, "score", 0.0) or getattr(hit, "distance", 0.0) or 0.0),
                    source_locator=getter("source_locator", {}) or {},
                    permission_scope=getter("permission_scope", {}) or {},
                    query_variant=query_variant,
                    channel="hybrid",
                    kb_version=kb_version,
                )
            )
    return candidates


def rrf_fuse(candidates: list[RetrievalCandidate], *, k: int = 60) -> list[RetrievalCandidate]:
    grouped: dict[str, tuple[RetrievalCandidate, float]] = {}
    ranked = sorted(candidates, key=lambda item: item.score, reverse=True)
    for rank, candidate in enumerate(ranked, start=1):
        score = 1 / (k + rank)
        current = grouped.get(candidate.id)
        if current is None:
            grouped[candidate.id] = (candidate, score)
        else:
            best, total = current
            if candidate.score > best.score:
                best = candidate
            grouped[candidate.id] = (best, total + score)
    fused: list[RetrievalCandidate] = []
    for candidate, score in grouped.values():
        candidate.source_locator = dict(candidate.source_locator or {})
        candidate.source_locator.setdefault("retrieval_score", candidate.score)
        candidate.score = score
        fused.append(candidate)
    return sorted(fused, key=lambda item: item.score, reverse=True)
