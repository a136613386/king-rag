from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


IntentCode = Literal[
    "GREETING",
    "HELP",
    "FAQ_QUERY",
    "KNOWLEDGE_QUERY",
    "FOLLOW_UP",
    "CLARIFY_REQUIRED",
    "SENSITIVE_RESTRICTED",
    "OUT_OF_SCOPE",
    "SQL_QUERY",
    "HYBRID_QUERY",
]

RouteCode = Literal[
    "DIRECT_ANSWER",
    "FAQ_DIRECT",
    "RAG",
    "REWRITE_THEN_RAG",
    "CLARIFY",
    "REFUSE",
    "FUTURE_SQL",
    "FUTURE_HYBRID",
]


class ChatRequest(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    kb_ids: list[int] | None = None
    session_id: str | None = None
    stream: bool = True
    debug: bool = False


class ChatSource(BaseModel):
    chunk_id: str
    document_id: int
    document_version_id: int
    document_name: str = ""
    section: str = ""
    page_start: int | None = None
    page_end: int | None = None
    score: float
    excerpt: str
    chunk_type: str = ""
    kb_id: int
    kb_version: str = ""
    faq_question: str = ""
    faq_answer: str = ""
    faq_category: str = ""
    faq_tags: list[str] = Field(default_factory=list)
    faq_confidence: float | None = None
    faq_hit_type: str = ""


class ChatResponse(BaseModel):
    trace_id: str
    session_id: str
    answer: str
    intent: IntentCode
    route: RouteCode
    confidence: float
    refusal_reason: str = ""
    rewritten_query: str = ""
    query_variants: list[str] = Field(default_factory=list)
    sources: list[ChatSource] = Field(default_factory=list)
    debug: dict[str, Any] | None = None


class RetrievalDebugRequest(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    kb_ids: list[int] | None = None
    session_id: str | None = None


class RetrievalDebugResponse(BaseModel):
    trace_id: str
    session_id: str
    query: str
    rewritten_query: str
    intent: dict[str, Any]
    query_analysis: dict[str, Any]
    retrieval_plan: dict[str, Any]
    query_variants: list[str]
    milvus_filter: str
    rrf_candidates: list[dict[str, Any]]
    rerank_candidates: list[dict[str, Any]]
    context_selected: list[dict[str, Any]]
    context_rejected: list[dict[str, Any]]
    sources: list[ChatSource]
