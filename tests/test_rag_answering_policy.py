import pytest

from app.auth.dependencies import UserContext
from app.rag import llm, service
from app.rag.retrieval import RetrievalCandidate
from app.rag.schemas import ChatRequest, ChatSource, RetrievalDebugRequest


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
        "chunk_text": "开户需要完成 KYC 审核。",
        "score": 0.91,
        "source_locator": {"document_name": "开户制度.pdf", "page": 3},
        "permission_scope": {"visibility_scope": "TENANT"},
        "query_variant": "KYC 要求",
        "channel": "dense",
        "kb_version": "v1",
    }
    data.update(kwargs)
    return RetrievalCandidate(**data)


def patch_common(monkeypatch, candidates: list[RetrievalCandidate]) -> None:
    monkeypatch.setattr(service.memory, "load_turns", lambda tenant_id, user_id, session_id: [])
    monkeypatch.setattr(service.memory, "save_turn", lambda *args, **kwargs: None)
    monkeypatch.setattr(service, "_save_trace", lambda *args, **kwargs: None)
    monkeypatch.setattr(service, "resolve_active_scope", lambda db, context, kb_ids: ([object()], {10: "v1"}, {10: [30]}))
    monkeypatch.setattr(service, "retrieve_candidates", lambda **kwargs: (candidates, "tenant_id == \"tenant-a\"", [item.as_dict() for item in candidates]))


def test_no_context_refuses_without_calling_llm(monkeypatch) -> None:
    patch_common(monkeypatch, [])
    monkeypatch.setattr(service, "generate_answer", lambda *args, **kwargs: pytest.fail("LLM must not be called without context"))

    response = service.answer_chat(
        db=None,
        payload=ChatRequest(query="根据 KYC 制度说明开户要求", kb_ids=[1], debug=True),
        context=make_context(),
    )

    assert response.refusal_reason == "NO_VALID_CONTEXT"
    assert "未检索到可回答依据" in response.answer
    assert response.sources == []


def test_faq_high_confidence_direct_answer_does_not_call_llm(monkeypatch) -> None:
    faq = make_candidate(
        id="faq-1",
        chunk_type="FAQ",
        chunk_text="Question: 开户需要哪些材料？\nAnswer: 开户需要身份证明、风险测评和 KYC 审核。",
        score=0.95,
        source_locator={
            "document_name": "开户制度.pdf",
            "faq_question": "开户需要哪些材料？",
            "faq_answer": "开户需要身份证明、风险测评和 KYC 审核。",
            "faq_category": "account",
            "faq_tags": ["KYC"],
            "faq_confidence": 0.95,
            "faq_hit_type": "semantic",
        },
    )
    patch_common(monkeypatch, [faq])
    monkeypatch.setattr(service, "rerank_candidates", lambda query, candidates, top_n: candidates)
    monkeypatch.setattr(service, "generate_answer", lambda *args, **kwargs: pytest.fail("FAQ_DIRECT must not call LLM"))

    response = service.answer_chat(
        db=None,
        payload=ChatRequest(query="FAQ：开户需要哪些材料？", kb_ids=[10], debug=True),
        context=make_context(),
    )

    assert response.route == "FAQ_DIRECT"
    assert response.refusal_reason == ""
    assert "开户需要身份证明" in response.answer
    assert response.sources[0].chunk_type == "FAQ"
    assert response.sources[0].faq_question == "开户需要哪些材料？"
    assert response.sources[0].faq_category == "account"
    assert response.sources[0].faq_tags == ["KYC"]
    assert response.sources[0].faq_hit_type == "semantic"


def test_conflicting_context_refuses_without_calling_llm(monkeypatch) -> None:
    conflict = make_candidate(source_locator={"quality_flags": ["FAQ_BODY_CONFLICT_BLOCKED"]})
    patch_common(monkeypatch, [conflict])
    monkeypatch.setattr(service, "rerank_candidates", lambda query, candidates, top_n: candidates)
    monkeypatch.setattr(service, "generate_answer", lambda *args, **kwargs: pytest.fail("LLM must not be called with conflicting context"))

    response = service.answer_chat(
        db=None,
        payload=ChatRequest(query="根据 KYC 制度说明开户要求", kb_ids=[10], debug=True),
        context=make_context(),
    )

    assert response.refusal_reason == "CONFLICTING_CONTEXT"
    assert "依据存在冲突" in response.answer


def test_follow_up_rewrite_uses_history_and_retrieves_again(monkeypatch) -> None:
    calls = {}
    previous_turns = [
        {
            "query": "开户需要哪些材料？",
            "rewritten_query": "开户需要哪些材料？",
            "answer_summary": "开户需要身份证明、风险测评和 KYC 审核。",
            "source_refs": [{"chunk_id": "old-chunk"}],
        }
    ]
    new_candidate = make_candidate(id="new-chunk", chunk_text="开户材料需补充风险测评结果。")
    monkeypatch.setattr(service.memory, "load_turns", lambda tenant_id, user_id, session_id: previous_turns)
    monkeypatch.setattr(service.memory, "save_turn", lambda *args, **kwargs: None)
    monkeypatch.setattr(service, "_save_trace", lambda *args, **kwargs: None)
    monkeypatch.setattr(service, "resolve_active_scope", lambda db, context, kb_ids: ([object()], {10: "v1"}, {10: [30]}))

    def fake_retrieve(**kwargs):
        calls["query_variants"] = kwargs["query_variants"]
        return [new_candidate], "tenant_id == \"tenant-a\"", [new_candidate.as_dict()]

    monkeypatch.setattr(service, "retrieve_candidates", fake_retrieve)
    monkeypatch.setattr(service, "rerank_candidates", lambda query, candidates, top_n: candidates)
    monkeypatch.setattr(service, "generate_answer", lambda query, prompt_context, sources: f"基于本轮来源回答：{sources[0].chunk_id}")

    response = service.answer_chat(
        db=None,
        payload=ChatRequest(query="这个还要补充什么？", kb_ids=[10], session_id="s1", debug=True),
        context=make_context(),
    )

    assert response.intent == "FOLLOW_UP"
    assert response.sources[0].chunk_id == "new-chunk"
    assert "old-chunk" not in response.answer
    assert "开户" in calls["query_variants"][0]
    assert "补充" in calls["query_variants"][0]


def test_retrieval_debug_does_not_call_llm_and_returns_diagnostics(monkeypatch) -> None:
    candidate = make_candidate(id="debug-chunk")
    patch_common(monkeypatch, [candidate])
    monkeypatch.setattr(service, "rerank_candidates", lambda query, candidates, top_n: candidates)
    monkeypatch.setattr(service, "generate_answer", lambda *args, **kwargs: pytest.fail("debug must not call LLM"))

    response = service.debug_retrieval(
        db=None,
        payload=RetrievalDebugRequest(query="根据 KYC 制度说明开户要求", kb_ids=[10]),
        context=make_context(),
    )

    assert response.query_analysis["question_category"] == "compliance"
    assert response.retrieval_plan["run_retrieval"] is True
    assert response.query_variants
    assert response.milvus_filter
    assert response.rrf_candidates
    assert "query_variant" in response.rrf_candidates[0]
    assert response.rerank_candidates
    assert response.context_selected
    assert response.context_rejected == []


def test_sql_and_hybrid_query_only_refuse_and_write_trace(monkeypatch) -> None:
    traces = []
    monkeypatch.setattr(service.memory, "load_turns", lambda tenant_id, user_id, session_id: [])
    monkeypatch.setattr(service.memory, "save_turn", lambda *args, **kwargs: None)
    monkeypatch.setattr(service, "_save_trace", lambda *args, **kwargs: traces.append(args))
    monkeypatch.setattr(service, "resolve_active_scope", lambda *args, **kwargs: pytest.fail("SQL/HYBRID must not retrieve"))
    monkeypatch.setattr(service, "retrieve_candidates", lambda **kwargs: pytest.fail("SQL/HYBRID must not retrieve"))

    sql_response = service.answer_chat(
        db=None,
        payload=ChatRequest(query="查询 mysql 订单表统计报表", debug=True),
        context=make_context(),
    )
    hybrid_response = service.answer_chat(
        db=None,
        payload=ChatRequest(query="同时查询知识库和 SQL 数据库", debug=True),
        context=make_context(),
    )

    assert sql_response.route == "FUTURE_SQL"
    assert sql_response.refusal_reason == "当前阶段暂不支持结构化数据库查询"
    assert hybrid_response.route == "FUTURE_HYBRID"
    assert hybrid_response.refusal_reason == "当前阶段暂不支持 SQL + RAG 混合查询"
    assert len(traces) == 2
    assert traces[0][2].refusal_reason == sql_response.refusal_reason
    assert traces[1][2].refusal_reason == hybrid_response.refusal_reason


def test_stream_chat_event_protocol_order(monkeypatch) -> None:
    response = service.ChatResponse(
        trace_id="trace-1",
        session_id="session-1",
        answer="回答内容",
        intent="KNOWLEDGE_QUERY",
        route="RAG",
        confidence=0.9,
        rewritten_query="问题",
        query_variants=["问题"],
        sources=[],
    )
    monkeypatch.setattr(service, "_run_pipeline", lambda *args, **kwargs: (response, {}))

    events = list(service.stream_chat(None, ChatRequest(query="根据制度说明开户要求"), make_context()))

    assert [event["type"] for event in events] == ["start", "status", "token", "end"]
    assert events[0]["trace_id"] == "trace-1"
    assert events[-1]["data"]["trace_id"] == "trace-1"


def test_generate_answer_uses_structured_sources(monkeypatch) -> None:
    source = ChatSource(
        chunk_id="chunk-1",
        document_id=1,
        document_version_id=2,
        document_name="开户制度.pdf",
        section="第一章",
        page_start=3,
        page_end=3,
        score=0.91,
        excerpt="开户需要完成 KYC 审核。",
        chunk_type="CHILD",
        kb_id=10,
        kb_version="v1",
    )
    captured = {}

    def fake_call(query: str, prompt_context: str) -> str:
        captured["query"] = query
        captured["prompt_context"] = prompt_context
        return "开户需要完成 KYC 审核。[来源1]"

    monkeypatch.setattr(llm, "_call_openai_compatible", fake_call)

    answer = llm.generate_answer("开户要求是什么？", "[来源1]\ncontent: 开户需要完成 KYC 审核。", [source])

    assert answer == "开户需要完成 KYC 审核。[来源1]"
    assert captured["query"] == "开户要求是什么？"
    assert "[来源1]" in captured["prompt_context"]


def test_generate_answer_without_configured_llm_falls_back_to_sources(monkeypatch) -> None:
    monkeypatch.setattr(llm, "_call_openai_compatible", lambda query, prompt_context: "")
    source = ChatSource(
        chunk_id="chunk-1",
        document_id=1,
        document_version_id=2,
        document_name="开户制度.pdf",
        section="第一章",
        page_start=3,
        page_end=3,
        score=0.91,
        excerpt="开户需要完成 KYC 审核。",
        chunk_type="CHILD",
        kb_id=10,
        kb_version="v1",
    )

    answer = llm.generate_answer("开户要求是什么？", "[来源1]\ncontent: 开户需要完成 KYC 审核。", [source])

    assert "开户需要完成 KYC 审核" in answer
    assert "来源1" in answer
