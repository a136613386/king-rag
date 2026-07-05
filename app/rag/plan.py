from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from app.rag.analysis import QueryAnalysis
from app.rag.intent import IntentResult


@dataclass(frozen=True)
class RetrievalPlan:
    run_retrieval: bool
    dense_top_k: int
    sparse_top_k: int
    rrf_k: int
    rerank_top_n: int
    min_context_score: float
    context_top_n: int
    max_context_chars: int
    max_single_context_chars: int
    need_variants: bool
    prefer_table: bool
    faq_direct_threshold: float
    faq_direct_exact_only: bool
    reason: str

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def build_retrieval_plan(intent: IntentResult, analysis: QueryAnalysis) -> RetrievalPlan:
    run_retrieval = intent.route in {"RAG", "REWRITE_THEN_RAG", "FAQ_DIRECT"}
    dense_top_k = 20
    sparse_top_k = 20
    context_top_n = 5
    min_context_score = 0.0
    faq_direct_threshold = 0.82
    faq_direct_exact_only = False
    reason = intent.intent.lower()

    if intent.intent == "FAQ_QUERY":
        dense_top_k = sparse_top_k = 16
        faq_direct_threshold = 0.86
        reason = "faq_first"
    if intent.intent == "KNOWLEDGE_QUERY":
        dense_top_k = sparse_top_k = 30
        reason = "knowledge_balanced"
    if intent.intent == "FOLLOW_UP":
        dense_top_k = sparse_top_k = 30
        faq_direct_threshold = 0.88
        reason = "history_follow_up"
    if analysis.question_category in {"pricing", "compliance"}:
        dense_top_k = sparse_top_k = max(dense_top_k, 32)
        context_top_n = 6
        faq_direct_threshold = max(faq_direct_threshold, 0.9)
        reason += f"_{analysis.question_category}_guard"
    if analysis.question_category == "summary":
        context_top_n = 8
        dense_top_k = sparse_top_k = max(dense_top_k, 36)
        reason += "_summary_expanded"
    if analysis.prefer_table:
        context_top_n = 8
        faq_direct_exact_only = True
        reason += "_table_preferred"

    return RetrievalPlan(
        run_retrieval=run_retrieval,
        dense_top_k=dense_top_k,
        sparse_top_k=sparse_top_k,
        rrf_k=60,
        rerank_top_n=10,
        min_context_score=min_context_score,
        context_top_n=context_top_n,
        max_context_chars=8000,
        max_single_context_chars=1600,
        need_variants=analysis.need_variants,
        prefer_table=analysis.prefer_table,
        faq_direct_threshold=faq_direct_threshold,
        faq_direct_exact_only=faq_direct_exact_only,
        reason=reason,
    )

