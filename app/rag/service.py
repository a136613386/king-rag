from __future__ import annotations

from collections.abc import Generator
import json
import time
from uuid import uuid4

from sqlalchemy.orm import Session

from app.auth.dependencies import UserContext
from app.rag.analysis import analyze_query
from app.rag.context import (
    apply_faq_context_policy,
    build_context,
    context_as_dict,
    has_conflicting_context,
    has_low_quality_context,
    is_high_confidence_faq_source,
)
from app.rag.intent import classify_intent
from app.rag.llm import generate_answer
from app.rag.memory import memory, new_session_id
from app.rag.models import RagTrace
from app.rag.plan import build_retrieval_plan
from app.rag.query_variants import generate_query_variants
from app.rag.rerank import rerank_candidates
from app.rag.retrieval import resolve_active_scope, retrieve_candidates, rrf_fuse
from app.rag.rewrite import rewrite_query_if_needed
from app.rag.schemas import ChatRequest, ChatResponse, ChatSource, RetrievalDebugRequest, RetrievalDebugResponse


def answer_chat(db: Session, payload: ChatRequest, context: UserContext) -> ChatResponse:
    return _run_pipeline(db, payload.query, payload.kb_ids, payload.session_id, context, debug=payload.debug)[0]


def debug_retrieval(db: Session, payload: RetrievalDebugRequest, context: UserContext) -> RetrievalDebugResponse:
    response, debug = _run_pipeline(db, payload.query, payload.kb_ids, payload.session_id, context, debug=True, generate=False)
    return RetrievalDebugResponse(
        trace_id=response.trace_id,
        session_id=response.session_id,
        query=payload.query,
        rewritten_query=response.rewritten_query,
        intent=debug["intent"],
        query_analysis=debug["query_analysis"],
        retrieval_plan=debug["retrieval_plan"],
        query_variants=response.query_variants,
        milvus_filter=debug["milvus_filter"],
        rrf_candidates=debug["rrf_candidates"],
        rerank_candidates=debug["rerank_candidates"],
        context_selected=debug["context_selected"],
        context_rejected=debug["context_rejected"],
        sources=response.sources,
    )


def stream_chat(db: Session, payload: ChatRequest, context: UserContext) -> Generator[dict, None, None]:
    response, _ = _run_pipeline(db, payload.query, payload.kb_ids, payload.session_id, context, debug=payload.debug)
    yield {"type": "start", "trace_id": response.trace_id, "session_id": response.session_id}
    yield {"type": "status", "message": "正在生成回答..."}
    yield {"type": "token", "content": response.answer}
    yield {"type": "end", "data": response.model_dump()}


def _run_pipeline(
    db: Session,
    query: str,
    kb_ids: list[int] | None,
    session_id: str | None,
    context: UserContext,
    *,
    debug: bool,
    generate: bool = True,
) -> tuple[ChatResponse, dict]:
    started = time.perf_counter()
    timings: dict[str, int] = {}
    trace_id = uuid4().hex
    session_id = session_id or new_session_id()

    stage_started = time.perf_counter()
    turns = memory.load_turns(context.tenant_id, context.user_id, session_id)
    timings["memory_ms"] = _elapsed_ms(stage_started)
    has_history = bool(turns)

    stage_started = time.perf_counter()
    intent = classify_intent(query, has_history=has_history)
    analysis = analyze_query(query, intent, has_history=has_history)
    rewritten_query, rewrite_reason = rewrite_query_if_needed(query, turns, need_rewrite=analysis.need_rewrite)
    plan = build_retrieval_plan(intent, analysis)
    variants = generate_query_variants(rewritten_query, enabled=plan.need_variants, max_extra=2)
    timings["analysis_ms"] = _elapsed_ms(stage_started)

    answer = intent.direct_answer
    refusal_reason = intent.refusal_reason
    sources: list[ChatSource] = []
    milvus_filter = ""
    rrf_candidates: list[dict] = []
    rerank_diag: list[dict] = []
    context_diag = {"context_selected": [], "context_rejected": []}
    faq_decision: dict[str, object] = {"direct": False, "reason": "not_evaluated"}

    if intent.route in {"REFUSE", "FUTURE_SQL", "FUTURE_HYBRID"}:
        answer = refusal_reason or "当前阶段暂不支持该类查询。"
    elif intent.route == "CLARIFY":
        answer = intent.direct_answer or "请补充更具体的问题。"
    elif intent.intent == "FOLLOW_UP" and rewrite_reason in {"missing_history", "missing_anchor"}:
        refusal_reason = "FOLLOW_UP_CONTEXT_MISSING"
        answer = "这像是一个追问，但当前会话缺少可还原的上一轮上下文。请把要追问的业务对象补充完整。"
    elif plan.run_retrieval:
        stage_started = time.perf_counter()
        kbs, active_versions, document_versions = resolve_active_scope(db, context, kb_ids)
        candidates, milvus_filter, raw_diag = retrieve_candidates(
            context=context,
            kbs=kbs,
            active_versions=active_versions,
            document_versions=document_versions,
            query_variants=variants,
            plan=plan,
        )
        timings["retrieval_ms"] = _elapsed_ms(stage_started)

        stage_started = time.perf_counter()
        rrf = rrf_fuse(candidates, k=plan.rrf_k)
        rrf_candidates = [item.as_dict() for item in rrf[:20]] or raw_diag[:20]
        timings["rrf_ms"] = _elapsed_ms(stage_started)

        stage_started = time.perf_counter()
        reranked = rerank_candidates(rewritten_query, rrf, top_n=plan.rerank_top_n)
        if intent.intent == "FAQ_QUERY":
            reranked = apply_faq_context_policy(reranked, direct_threshold=plan.faq_direct_threshold)
        rerank_diag = [item.as_dict() for item in reranked]
        timings["rerank_ms"] = _elapsed_ms(stage_started)

        stage_started = time.perf_counter()
        context_result = build_context(
            db,
            reranked,
            plan=plan,
            context=context,
            allowed_document_versions=document_versions,
        )
        context_diag = context_as_dict(context_result)
        sources = context_result.sources
        timings["context_ms"] = _elapsed_ms(stage_started)

        if not sources:
            refusal_reason = "NO_VALID_CONTEXT"
            answer = "当前知识库未检索到可回答依据，请补充问题或确认知识库已激活。"
        elif has_conflicting_context(context_result.selected):
            refusal_reason = "CONFLICTING_CONTEXT"
            answer = "检索到的依据存在冲突，当前无法给出确定答案。请先复核知识库内容或缩小问题范围。"
        elif has_low_quality_context(context_result.selected):
            refusal_reason = "LOW_QUALITY_CONTEXT"
            answer = "检索到的依据质量不足，当前无法给出可靠答案。请补充更明确的问题或复核入库文档质量。"
        elif intent.intent == "FAQ_QUERY" and _is_high_confidence_faq_answer(context_result.selected[0], sources[0], plan.faq_direct_threshold):
            faq_decision = {
                "direct": True,
                "reason": "high_confidence_faq",
                "chunk_id": sources[0].chunk_id,
                "score": sources[0].score,
                "faq_hit_type": sources[0].faq_hit_type,
            }
            answer = _faq_direct_answer(sources[0])
        elif generate:
            faq_sources = [source for source in sources if source.chunk_type.upper() == "FAQ"]
            faq_decision = {
                "direct": False,
                "reason": "rag_generation_required" if faq_sources else "no_faq_source_selected",
                "faq_source_count": len(faq_sources),
                "top_faq_score": faq_sources[0].score if faq_sources else None,
            }
            stage_started = time.perf_counter()
            answer = generate_answer(rewritten_query, context_result.prompt_context, sources)
            timings["generation_ms"] = _elapsed_ms(stage_started)
        else:
            answer = ""

    debug_payload = {
        "intent": intent.as_dict(),
        "query_analysis": {**analysis.as_dict(), "rewrite_reason": rewrite_reason},
        "retrieval_plan": plan.as_dict(),
        "query_variants": variants,
        "milvus_filter": milvus_filter,
        "rrf_candidates": rrf_candidates,
        "rerank_candidates": rerank_diag,
        "context_selected": context_diag["context_selected"],
        "context_rejected": context_diag["context_rejected"],
        "faq_decision": faq_decision,
        "timings": timings,
    }
    elapsed_ms = _elapsed_ms(started)
    response = ChatResponse(
        trace_id=trace_id,
        session_id=session_id,
        answer=answer,
        intent=intent.intent,
        route=intent.route,
        confidence=intent.confidence,
        refusal_reason=refusal_reason,
        rewritten_query=rewritten_query,
        query_variants=variants,
        sources=sources,
        debug=debug_payload if debug else None,
    )
    _save_trace(db, context, response, query, debug_payload, elapsed_ms)
    if answer:
        memory.save_turn(
            context.tenant_id,
            context.user_id,
            session_id,
            {
                "query": query,
                "rewritten_query": rewritten_query,
                "answer_summary": answer[:300],
                "intent": intent.intent,
                "kb_ids": kb_ids or [],
                "source_refs": [source.model_dump() for source in sources[:5]],
            },
        )
    return response, debug_payload


def _faq_direct_answer(source: ChatSource) -> str:
    answer = source.faq_answer or source.excerpt
    return f"{answer}\n\n来源：{source.document_name or source.chunk_id}"


def _is_high_confidence_faq_answer(candidate, source: ChatSource, direct_threshold: float) -> bool:
    if is_high_confidence_faq_source(source, direct_threshold=direct_threshold):
        return True
    retrieval_score = (candidate.source_locator or {}).get("retrieval_score")
    try:
        return source.chunk_type.upper() == "FAQ" and float(retrieval_score) >= direct_threshold
    except (TypeError, ValueError):
        return False


def _save_trace(db: Session | None, context: UserContext, response: ChatResponse, query: str, debug_payload: dict, elapsed_ms: int) -> None:
    if db is None:
        return
    trace = RagTrace(
        trace_id=response.trace_id,
        tenant_id=context.tenant_id,
        user_id=context.user_id,
        session_id=response.session_id,
        query=query,
        rewritten_query=response.rewritten_query,
        intent=response.intent,
        route=response.route,
        query_analysis_json=json.dumps(debug_payload["query_analysis"], ensure_ascii=False),
        retrieval_plan_json=json.dumps(debug_payload["retrieval_plan"], ensure_ascii=False),
        query_variants_json=json.dumps(response.query_variants, ensure_ascii=False),
        sources_json=json.dumps([item.model_dump() for item in response.sources], ensure_ascii=False),
        retrieval_json=json.dumps(debug_payload, ensure_ascii=False),
        answer=response.answer,
        confidence=int(response.confidence * 10000),
        refusal_reason=response.refusal_reason,
        elapsed_ms=elapsed_ms,
    )
    db.add(trace)
    db.commit()


def _elapsed_ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)
