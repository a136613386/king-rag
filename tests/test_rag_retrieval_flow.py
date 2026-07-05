from types import SimpleNamespace

from app.auth.dependencies import UserContext
from app.core.config import get_settings
from app.rag.analysis import analyze_query
from app.rag.context import (
    _merge_adjacent_chunks,
    _reject_reason,
    apply_faq_context_policy,
    build_context,
    has_conflicting_context,
    has_low_quality_context,
)
from app.rag.intent import IntentResult
from app.rag.plan import build_retrieval_plan
from app.rag.query_variants import _safe_variant, generate_query_variants
from app.rag.rerank import rerank_candidates
from app.rag import rerank
from app.rag.retrieval import RetrievalCandidate, _can_access_kb, build_milvus_filter, rrf_fuse


def make_intent(intent: str, route: str) -> IntentResult:
    return IntentResult(intent=intent, route=route, confidence=0.9, reason="test")


def make_context() -> UserContext:
    return UserContext(
        user=None,
        user_id=7,
        tenant_id="tenant-a",
        role_ids=[1],
        role_codes=["business_user"],
        permission_codes=["chat:ask"],
    )


def make_candidate(**kwargs) -> RetrievalCandidate:
    data = {
        "id": "chunk-1",
        "tenant_id": "tenant-a",
        "kb_id": 10,
        "document_id": 20,
        "document_version_id": 30,
        "section_id": 40,
        "chunk_type": "CHILD",
        "chunk_index": 1,
        "chunk_text": "chunk text",
        "score": 0.8,
        "source_locator": {},
        "permission_scope": {"visibility_scope": "TENANT"},
        "query_variant": "KYC 要求",
        "channel": "dense",
        "kb_version": "v1",
    }
    data.update(kwargs)
    return RetrievalCandidate(**data)


def test_active_scope_access_policy_filters_kb_visibility() -> None:
    context = make_context()
    tenant_kb = SimpleNamespace(visibility_scope="TENANT", created_by=1, updated_by=1)
    role_kb = SimpleNamespace(visibility_scope="ROLE", created_by=1, updated_by=1)
    own_user_kb = SimpleNamespace(visibility_scope="USER", created_by=7, updated_by=1)
    other_user_kb = SimpleNamespace(visibility_scope="USER", created_by=8, updated_by=8)

    assert _can_access_kb(tenant_kb, context) is True
    assert _can_access_kb(role_kb, context) is True
    assert _can_access_kb(own_user_kb, context) is True
    assert _can_access_kb(other_user_kb, context) is False


def test_query_analysis_independently_decides_rewrite_variants_and_table_preference() -> None:
    intent = make_intent("FOLLOW_UP", "REWRITE_THEN_RAG")

    result = analyze_query("继续看 KYC 材料清单", intent, has_history=True)

    assert result.need_rewrite is True
    assert result.need_variants is True
    assert result.prefer_table is True
    assert result.question_category == "compliance"


def test_retrieval_plan_contains_explicit_limits() -> None:
    analysis = analyze_query("请总结 KYC 合规条款清单", make_intent("KNOWLEDGE_QUERY", "RAG"), has_history=False)

    plan = build_retrieval_plan(make_intent("KNOWLEDGE_QUERY", "RAG"), analysis)

    assert plan.run_retrieval is True
    assert plan.dense_top_k >= 32
    assert plan.sparse_top_k >= 32
    assert plan.rrf_k == 60
    assert plan.rerank_top_n == 10
    assert plan.context_top_n == 8
    assert plan.max_context_chars == 8000
    assert plan.max_single_context_chars == 1600
    assert plan.need_variants is True
    assert plan.prefer_table is True


def test_query_variants_are_limited_and_keep_original_query() -> None:
    variants = generate_query_variants("KYC 流程有哪些要求？", enabled=True, max_extra=2)

    assert variants[0] == "KYC 流程有哪些要求？"
    assert len(variants) <= 3
    assert len(variants) > 1
    assert all("赎回" not in item for item in variants)


def test_query_variant_boundary_rejects_new_customer_scope_and_action() -> None:
    assert _safe_variant("客户A的KYC要求", "客户B的KYC要求") is False
    assert _safe_variant("开户流程", "开户和赎回流程") is False


def test_milvus_filter_uses_active_snapshot_document_versions() -> None:
    expr = build_milvus_filter(
        tenant_id="tenant-a",
        kb_id=10,
        document_version_ids=[30, 31, 30],
        role_codes=["business_user"],
        user_id=7,
    )

    assert 'tenant_id == "tenant-a"' in expr
    assert "kb_id == 10" in expr
    assert "document_version_id in [30, 31]" in expr


def test_rrf_fuses_duplicate_candidates() -> None:
    first = make_candidate(id="chunk-1", score=0.9, query_variant="KYC")
    second = make_candidate(id="chunk-1", score=0.7, query_variant="客户尽职调查")
    third = make_candidate(id="chunk-2", score=0.8, query_variant="KYC")

    fused = rrf_fuse([first, second, third], k=60)

    assert [item.id for item in fused].count("chunk-1") == 1
    assert len(fused) == 2
    assert fused[0].score > 0


def test_context_rejects_inactive_document_version_and_role_mismatch() -> None:
    plan = build_retrieval_plan(make_intent("KNOWLEDGE_QUERY", "RAG"), analyze_query("KYC 要求", make_intent("KNOWLEDGE_QUERY", "RAG"), has_history=False))
    context = make_context()

    inactive = make_candidate(document_version_id=999)
    role_limited = make_candidate(permission_scope={"visibility_scope": "ROLE", "allowed_role_codes": ["admin"]})

    assert _reject_reason(inactive, plan=plan, context=context, allowed_document_versions={10: [30]}) == "document_version_not_active"
    assert _reject_reason(role_limited, plan=plan, context=context, allowed_document_versions={10: [30]}) == "role_not_allowed"


def test_permission_filtered_context_returns_zero_chunks_for_unauthorized_user() -> None:
    plan = build_retrieval_plan(make_intent("KNOWLEDGE_QUERY", "RAG"), analyze_query("KYC 要求", make_intent("KNOWLEDGE_QUERY", "RAG"), has_history=False))
    candidates = [
        make_candidate(id="role-only", permission_scope={"visibility_scope": "ROLE", "allowed_role_codes": ["admin"]}),
        make_candidate(id="user-only", permission_scope={"visibility_scope": "USER", "allowed_user_ids": [99]}),
    ]

    result = build_context(None, candidates, plan=plan, context=make_context(), allowed_document_versions={10: [30]})

    assert result.sources == []
    assert {item["reason"] for item in result.rejected} == {"role_not_allowed", "user_not_allowed"}


def test_context_merges_adjacent_chunks() -> None:
    first = make_candidate(id="chunk-1", chunk_index=1, chunk_text="第一段")
    second = make_candidate(id="chunk-2", chunk_index=2, chunk_text="第二段")
    non_adjacent = make_candidate(id="chunk-8", chunk_index=8, chunk_text="第八段")

    result = _merge_adjacent_chunks([first, second, non_adjacent], max_single_context_chars=100)

    assert len(result) == 2
    assert result[0].chunk_text == "第一段\n第二段"
    assert result[1].chunk_text == "第八段"


def test_faq_context_policy_prioritizes_high_and_limits_medium_faq() -> None:
    high_faq = make_candidate(id="faq-high", chunk_type="FAQ", score=0.93)
    medium_faq_1 = make_candidate(id="faq-mid-1", chunk_type="FAQ", score=0.75)
    medium_faq_2 = make_candidate(id="faq-mid-2", chunk_type="FAQ", score=0.73)
    low_faq = make_candidate(id="faq-low", chunk_type="FAQ", score=0.2)
    body = make_candidate(id="body", chunk_type="CHILD", score=0.8)

    high_result = apply_faq_context_policy([body, medium_faq_1, high_faq], direct_threshold=0.9)
    medium_result = apply_faq_context_policy([body, low_faq, medium_faq_1, medium_faq_2], direct_threshold=0.9)

    assert high_result[0].id == "faq-high"
    assert [item.id for item in medium_result[:2]] == ["faq-mid-1", "faq-mid-2"]
    assert medium_result.index(low_faq) > medium_result.index(body)


def test_context_quality_flags_are_detected() -> None:
    conflict = make_candidate(source_locator={"quality_flags": ["FAQ_BODY_CONFLICT_BLOCKED"]})
    low_quality = make_candidate(source_locator={"quality_level": "LOW"})

    assert has_conflicting_context([conflict]) is True
    assert has_low_quality_context([low_quality]) is True


def test_rerank_can_be_disabled(monkeypatch) -> None:
    monkeypatch.setenv("LOAD_DOTENV", "false")
    monkeypatch.setenv("RERANKER_ENABLED", "false")
    get_settings.cache_clear()
    rerank._get_reranker.cache_clear()
    candidates = [make_candidate(id=f"chunk-{index}", score=score) for index, score in enumerate([0.7, 0.6, 0.5], start=1)]

    result = rerank_candidates("KYC 要求", candidates, top_n=2)

    assert [item.id for item in result] == ["chunk-1", "chunk-2"]
    get_settings.cache_clear()
    rerank._get_reranker.cache_clear()


def test_rerank_uses_cross_encoder_scores(monkeypatch) -> None:
    class FakeReranker:
        def predict(self, pairs):
            return [0.1, 0.9, 0.3]

    monkeypatch.setattr(rerank, "_get_reranker", lambda: FakeReranker())
    candidates = [make_candidate(id=f"chunk-{index}", score=score) for index, score in enumerate([0.7, 0.6, 0.5], start=1)]

    result = rerank_candidates("KYC 要求", candidates, top_n=2)

    assert [item.id for item in result] == ["chunk-2", "chunk-3"]
    assert result[0].score == 0.9
