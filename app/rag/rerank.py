from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from app.core.config import get_settings
from app.rag.retrieval import RetrievalCandidate


@lru_cache
def _get_reranker():
    settings = get_settings()
    if not settings.reranker_enabled:
        return None
    path = Path(settings.reranker_model)
    model_path = str(path) if path.exists() else settings.reranker_model
    try:
        from sentence_transformers import CrossEncoder

        return CrossEncoder(model_path, device=settings.reranker_device)
    except Exception:
        return None


def rerank_candidates(query: str, candidates: list[RetrievalCandidate], *, top_n: int) -> list[RetrievalCandidate]:
    if not candidates:
        return []
    reranker = _get_reranker()
    limited = candidates[: max(top_n * 3, top_n)]
    if reranker is None:
        return limited[:top_n]
    pairs = [(query, item.chunk_text) for item in limited]
    try:
        scores = reranker.predict(pairs)
    except Exception:
        return limited[:top_n]
    reranked: list[RetrievalCandidate] = []
    for candidate, score in sorted(zip(limited, scores), key=lambda item: float(item[1]), reverse=True):
        candidate.score = float(score)
        reranked.append(candidate)
    return reranked[:top_n]
