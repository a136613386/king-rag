from __future__ import annotations

from functools import lru_cache
import re

from pymilvus import DataType, MilvusClient

from app.core.config import get_settings
from app.core.config import Settings


def _sanitize_name(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]+", "_", value).strip("_")[:48] or "default"


def collection_name_for(tenant_id: str, kb_id: int) -> str:
    return f"kb_chunks_{_sanitize_name(tenant_id)}_{kb_id}"


def partition_name_for(document_version_id: int) -> str:
    return f"docv_{document_version_id}"


@lru_cache
def get_milvus_client() -> MilvusClient:
    settings = get_settings()
    db_name = ensure_milvus_database(settings)
    return MilvusClient(
        uri=settings.milvus_uri,
        token=settings.milvus_token or None,
        db_name=db_name,
    )


def ensure_milvus_database(settings: Settings | None = None) -> str:
    settings = settings or get_settings()
    db_name = settings.milvus_db_name or "default"
    if db_name != "default":
        bootstrap_client = MilvusClient(
            uri=settings.milvus_uri,
            token=settings.milvus_token or None,
        )
        try:
            if db_name not in bootstrap_client.list_databases():
                bootstrap_client.create_database(db_name)
        finally:
            bootstrap_client.close()
    return db_name


def ensure_chunk_collection(client: MilvusClient, collection_name: str, *, vector_dim: int) -> None:
    if client.has_collection(collection_name):
        return

    schema = MilvusClient.create_schema(auto_id=False, enable_dynamic_field=False)
    schema.add_field(field_name="id", datatype=DataType.VARCHAR, is_primary=True, max_length=128)
    schema.add_field(field_name="tenant_id", datatype=DataType.VARCHAR, max_length=64)
    schema.add_field(field_name="kb_id", datatype=DataType.INT64)
    schema.add_field(field_name="document_id", datatype=DataType.INT64)
    schema.add_field(field_name="document_version_id", datatype=DataType.INT64)
    schema.add_field(field_name="section_id", datatype=DataType.INT64)
    schema.add_field(field_name="chunk_type", datatype=DataType.VARCHAR, max_length=16)
    schema.add_field(field_name="chunk_index", datatype=DataType.INT64)
    schema.add_field(field_name="visibility_scope", datatype=DataType.VARCHAR, max_length=32)
    schema.add_field(field_name="permission_scope", datatype=DataType.JSON)
    schema.add_field(field_name="source_locator", datatype=DataType.JSON)
    schema.add_field(
        field_name="chunk_text",
        datatype=DataType.VARCHAR,
        max_length=65535,
        enable_analyzer=True,
        analyzer_params={"tokenizer": "jieba"},
    )
    schema.add_field(field_name="dense_vector", datatype=DataType.FLOAT_VECTOR, dim=vector_dim)
    schema.add_field(field_name="sparse_vector", datatype=DataType.SPARSE_FLOAT_VECTOR)

    index_params = MilvusClient.prepare_index_params()
    index_params.add_index(field_name="dense_vector", index_name="idx_dense_vector", index_type="AUTOINDEX", metric_type="COSINE")
    index_params.add_index(
        field_name="sparse_vector",
        index_name="idx_sparse_vector",
        index_type="SPARSE_INVERTED_INDEX",
        metric_type="IP",
    )

    client.create_collection(collection_name=collection_name, schema=schema, index_params=index_params)


def ensure_partition(client: MilvusClient, collection_name: str, partition_name: str) -> None:
    if client.has_partition(collection_name, partition_name):
        return
    client.create_partition(collection_name, partition_name)


def delete_document_version_chunks(
    client: MilvusClient,
    collection_name: str,
    *,
    document_version_id: int,
    partition_name: str | None = None,
) -> dict[str, int]:
    return client.delete(
        collection_name=collection_name,
        filter=f"document_version_id == {document_version_id}",
        partition_name=partition_name or "",
    )
