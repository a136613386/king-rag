from dataclasses import dataclass
from functools import lru_cache
import os
from pathlib import Path


def _load_dotenv(path: str = ".env") -> None:
    if os.getenv("LOAD_DOTENV", "true").lower() in {"0", "false", "no", "off"}:
        return

    env_path = Path(path)
    if not env_path.exists():
        return

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _csv_env(name: str, default: str) -> list[str]:
    value = os.getenv(name, default)
    return [item.strip() for item in value.split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    app_name: str = "king-rag"
    app_version: str = "0.1.0"
    environment: str = "local"
    log_level: str = "INFO"
    api_prefix: str = "/api/v1"
    cors_origins: list[str] | None = None
    dependency_timeout_seconds: float = 3.0
    database_url: str = ""
    mysql_url: str = ""
    redis_url: str = ""
    milvus_uri: str = ""
    milvus_token: str = ""
    milvus_db_name: str = "king_rag"
    upload_root: str = "storage/uploads"
    max_upload_size_mb: int = 100
    # ── LLM (DeepSeek / OpenAI Compatible) ──
    deepseek_api_key: str = ""
    llm_base_url: str = "https://api.deepseek.com/v1"
    llm_model: str = "deepseek-chat"
    llm_max_tokens: int = 4096
    llm_temperature: float = 0.0
    llm_timeout_seconds: float = 30.0

    # ── Embedding ──
    embedding_base_url: str = ""
    embedding_api_key: str = ""
    embedding_model: str = "models/bge-m3"
    embedding_device: str = "cpu"
    chunk_schema_version: str = "parent_child_v1"
    parent_chunk_size: int = 1000
    child_chunk_size: int = 350
    parent_overlap: int = 100
    child_overlap: int = 50

    # ── Reranker ──
    reranker_enabled: bool = True
    reranker_model: str = "models/bge-reranker-large"
    reranker_device: str = "cpu"

    # ── Intent Classifier ──
    intent_model: str = "models/bert_query_classifier"
    intent_base_model: str = "models/bert-base-chinese"

    token_secret_key: str = "change-me-in-production"
    access_token_expire_minutes: int = 480
    auto_create_tables: bool = True
    initial_admin_username: str = "admin"
    initial_admin_password: str = "admin123456"
    initial_admin_tenant_id: str = "default"


@lru_cache
def get_settings() -> Settings:
    _load_dotenv()
    mysql_url = os.getenv("MYSQL_URL", "")
    return Settings(
        app_name=os.getenv("APP_NAME", "king-rag"),
        app_version=os.getenv("APP_VERSION", "0.1.0"),
        environment=os.getenv("APP_ENV", "local"),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
        api_prefix=os.getenv("API_PREFIX", "/api/v1"),
        cors_origins=_csv_env("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"),
        dependency_timeout_seconds=float(os.getenv("DEPENDENCY_TIMEOUT_SECONDS", "3")),
        database_url=os.getenv("DATABASE_URL", mysql_url),
        mysql_url=mysql_url,
        redis_url=os.getenv("REDIS_URL", ""),
        milvus_uri=os.getenv("MILVUS_URI", ""),
        milvus_token=os.getenv("MILVUS_TOKEN", ""),
        milvus_db_name=os.getenv("MILVUS_DB_NAME", "king_rag"),
        upload_root=os.getenv("UPLOAD_ROOT", "storage/uploads"),
        max_upload_size_mb=int(os.getenv("MAX_UPLOAD_SIZE_MB", "100")),
        token_secret_key=os.getenv("TOKEN_SECRET_KEY", "change-me-in-production"),
        access_token_expire_minutes=int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "480")),
        auto_create_tables=os.getenv("AUTO_CREATE_TABLES", "true").lower()
        in {"1", "true", "yes", "on"},
        initial_admin_username=os.getenv("INITIAL_ADMIN_USERNAME", "admin"),
        initial_admin_password=os.getenv("INITIAL_ADMIN_PASSWORD", "admin123456"),
        initial_admin_tenant_id=os.getenv("INITIAL_ADMIN_TENANT_ID", "default"),
        # LLM
        deepseek_api_key=os.getenv("DEEPSEEK_API_KEY", ""),
        llm_base_url=os.getenv("LLM_BASE_URL", "https://api.deepseek.com/v1"),
        llm_model=os.getenv("LLM_MODEL", "deepseek-chat"),
        llm_max_tokens=int(os.getenv("LLM_MAX_TOKENS", "4096")),
        llm_temperature=float(os.getenv("LLM_TEMPERATURE", "0.0")),
        llm_timeout_seconds=float(os.getenv("LLM_TIMEOUT_SECONDS", "30")),
        # Embedding
        embedding_base_url=os.getenv("EMBEDDING_BASE_URL", ""),
        embedding_api_key=os.getenv("EMBEDDING_API_KEY", ""),
        embedding_model=os.getenv("EMBEDDING_MODEL", "models/bge-m3"),
        embedding_device=os.getenv("EMBEDDING_DEVICE", "cpu"),
        chunk_schema_version=os.getenv("CHUNK_SCHEMA_VERSION", "parent_child_v1"),
        parent_chunk_size=int(os.getenv("PARENT_CHUNK_SIZE", "1000")),
        child_chunk_size=int(os.getenv("CHILD_CHUNK_SIZE", "350")),
        parent_overlap=int(os.getenv("PARENT_OVERLAP", "100")),
        child_overlap=int(os.getenv("CHILD_OVERLAP", "50")),
        # Reranker
        reranker_enabled=os.getenv("RERANKER_ENABLED", "true").lower()
        in {"1", "true", "yes", "on"},
        reranker_model=os.getenv("RERANKER_MODEL", "models/bge-reranker-large"),
        reranker_device=os.getenv("RERANKER_DEVICE", "cpu"),
        # Intent
        intent_model=os.getenv("INTENT_MODEL", "models/bert_query_classifier"),
        intent_base_model=os.getenv("INTENT_BASE_MODEL", "models/bert-base-chinese"),
    )
