from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from sentence_transformers import SentenceTransformer
from transformers import AutoTokenizer

from app.core.config import get_settings
from app.documents.indexing import StageExecutionError


def _resolve_model_path(model_name: str) -> str:
    candidate = Path(model_name)
    if candidate.exists():
        return str(candidate)
    return model_name


@lru_cache
def get_embedding_model() -> SentenceTransformer:
    settings = get_settings()
    model_path = _resolve_model_path(settings.embedding_model)
    try:
        return SentenceTransformer(model_path, device=settings.embedding_device)
    except Exception as exc:  # pragma: no cover - environment dependent
        raise StageExecutionError(
            "EMBEDDING_MODEL_LOAD_FAILED",
            f"Failed to load embedding model {settings.embedding_model}: {exc}",
            retriable=False,
        ) from exc


@lru_cache
def get_embedding_tokenizer():
    settings = get_settings()
    model_path = _resolve_model_path(settings.embedding_model)
    try:
        return AutoTokenizer.from_pretrained(model_path)
    except Exception as exc:  # pragma: no cover - environment dependent
        raise StageExecutionError(
            "EMBEDDING_TOKENIZER_LOAD_FAILED",
            f"Failed to load embedding tokenizer {settings.embedding_model}: {exc}",
            retriable=False,
        ) from exc


def encode_texts(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    try:
        vectors = get_embedding_model().encode(
            texts,
            normalize_embeddings=True,
            convert_to_numpy=True,
            batch_size=min(16, max(len(texts), 1)),
            show_progress_bar=False,
        )
    except Exception as exc:  # pragma: no cover - environment dependent
        raise StageExecutionError(
            "EMBEDDING_ENCODE_FAILED",
            f"Failed to encode document chunks: {exc}",
        ) from exc
    return [vector.tolist() for vector in vectors]


@lru_cache
def get_hybrid_embedding_model():
    settings = get_settings()
    model_path = _resolve_model_path(settings.embedding_model)
    try:
        from FlagEmbedding import BGEM3FlagModel
    except Exception as exc:  # pragma: no cover - environment dependent
        raise StageExecutionError(
            "FLAGEMBEDDING_MISSING",
            "FlagEmbedding is required for BGE-M3 sparse vectors. Install it before Milvus hybrid indexing.",
            retriable=False,
        ) from exc

    try:
        return BGEM3FlagModel(model_path, use_fp16=settings.embedding_device.lower().startswith("cuda"))
    except Exception as exc:  # pragma: no cover - environment dependent
        raise StageExecutionError(
            "HYBRID_EMBEDDING_MODEL_LOAD_FAILED",
            f"Failed to load hybrid embedding model {settings.embedding_model}: {exc}",
            retriable=False,
        ) from exc


def encode_sparse_texts(texts: list[str]) -> list[dict[int, float]]:
    if not texts:
        return []
    try:
        output = get_hybrid_embedding_model().encode(
            texts,
            batch_size=min(8, max(len(texts), 1)),
            max_length=8192,
            return_dense=False,
            return_sparse=True,
            return_colbert_vecs=False,
        )
    except Exception as exc:  # pragma: no cover - environment dependent
        if isinstance(exc, StageExecutionError) and exc.error_code == "FLAGEMBEDDING_MISSING":
            return _encode_sparse_texts_with_tokenizer(texts)
        raise StageExecutionError(
            "SPARSE_EMBEDDING_ENCODE_FAILED",
            f"Failed to generate sparse vectors: {exc}",
        ) from exc

    lexical_weights = output.get("lexical_weights", [])
    result: list[dict[int, float]] = []
    for item in lexical_weights:
        if not isinstance(item, dict):
            result.append({})
            continue
        result.append({int(key): float(value) for key, value in item.items()})
    return result


def _encode_sparse_texts_with_tokenizer(texts: list[str]) -> list[dict[int, float]]:
    tokenizer = get_embedding_tokenizer()
    tokenized = tokenizer(
        texts,
        add_special_tokens=False,
        truncation=True,
        max_length=8192,
    )
    special_ids = set(getattr(tokenizer, "all_special_ids", []))
    sparse_vectors: list[dict[int, float]] = []
    for input_ids in tokenized.get("input_ids", []):
        counts: dict[int, int] = {}
        for token_id in input_ids:
            token_id = int(token_id)
            if token_id in special_ids:
                continue
            counts[token_id] = counts.get(token_id, 0) + 1

        if not counts:
            sparse_vectors.append({})
            continue

        max_count = max(counts.values())
        sparse_vectors.append({token_id: round(count / max_count, 6) for token_id, count in counts.items()})
    return sparse_vectors
