from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.documents.worker_runtime import write_worker_status
from app.main import create_app


def test_live_health_response_shape() -> None:
    client = TestClient(create_app())

    response = client.get("/api/v1/health/live", headers={"X-Trace-Id": "test-trace"})

    assert response.status_code == 200
    assert response.headers["X-Trace-Id"] == "test-trace"
    payload = response.json()
    assert payload["code"] == "0"
    assert payload["message"] == "success"
    assert payload["trace_id"] == "test-trace"
    assert payload["data"]["status"] == "ok"
    assert payload["data"]["service"] == "king-rag"


def test_dependency_health_without_configuration(monkeypatch) -> None:
    monkeypatch.setenv("LOAD_DOTENV", "false")
    monkeypatch.delenv("MYSQL_URL", raising=False)
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.delenv("MILVUS_URI", raising=False)
    get_settings.cache_clear()

    client = TestClient(create_app())

    response = client.get("/api/v1/health/dependencies")

    assert response.status_code == 200
    payload = response.json()
    assert payload["code"] == "0"
    checks = {item["name"]: item for item in payload["data"]["checks"]}
    assert checks["mysql"]["status"] == "not_configured"
    assert checks["redis"]["status"] == "not_configured"
    assert checks["milvus"]["status"] == "not_configured"
    get_settings.cache_clear()


def test_dependency_health_creates_configured_milvus_database(monkeypatch) -> None:
    from pymilvus import connections, utility

    from app.documents import milvus

    created_databases: list[str] = []
    connect_calls: list[dict[str, object]] = []

    class FakeMilvusClient:
        def __init__(self, *, uri: str, token: str | None = None, db_name: str = "") -> None:
            self.uri = uri
            self.token = token
            self.db_name = db_name
            self.closed = False

        def list_databases(self) -> list[str]:
            return ["default"] + created_databases

        def create_database(self, db_name: str) -> None:
            created_databases.append(db_name)

        def close(self) -> None:
            self.closed = True

    def fake_connect(**kwargs) -> None:
        connect_calls.append(kwargs)

    monkeypatch.setenv("LOAD_DOTENV", "false")
    monkeypatch.delenv("MYSQL_URL", raising=False)
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.setenv("MILVUS_URI", "http://milvus:19530")
    monkeypatch.setenv("MILVUS_DB_NAME", "king_rag")
    get_settings.cache_clear()
    milvus.get_milvus_client.cache_clear()
    monkeypatch.setattr(milvus, "MilvusClient", FakeMilvusClient)
    monkeypatch.setattr(connections, "connect", fake_connect)
    monkeypatch.setattr(connections, "disconnect", lambda alias: None)
    monkeypatch.setattr(utility, "get_server_version", lambda using: "2.5.27")

    client = TestClient(create_app())
    response = client.get("/api/v1/health/dependencies")

    assert response.status_code == 200
    payload = response.json()
    checks = {item["name"]: item for item in payload["data"]["checks"]}
    assert checks["milvus"]["status"] == "ok"
    assert created_databases == ["king_rag"]
    assert connect_calls[0]["db_name"] == "king_rag"

    milvus.get_milvus_client.cache_clear()
    get_settings.cache_clear()


def test_index_worker_health_reports_offline_when_missing(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("LOAD_DOTENV", "false")
    monkeypatch.setenv("UPLOAD_ROOT", str(tmp_path / "uploads"))
    get_settings.cache_clear()

    client = TestClient(create_app())
    response = client.get("/api/v1/health/index-worker")

    assert response.status_code == 200
    payload = response.json()
    assert payload["code"] == "0"
    assert payload["data"]["status"] == "OFFLINE"
    assert payload["data"]["worker_id"] == ""
    get_settings.cache_clear()


def test_index_worker_health_reports_busy_when_fresh(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("LOAD_DOTENV", "false")
    monkeypatch.setenv("UPLOAD_ROOT", str(tmp_path / "uploads"))
    get_settings.cache_clear()

    write_worker_status(
        {
            "worker_id": "worker-test",
            "pid": 12345,
            "hostname": "test-host",
            "state": "BUSY",
            "current_job_id": "job-123",
            "current_stage": "EMBEDDING",
            "last_result_status": "RUNNING",
            "last_error": "",
        }
    )

    client = TestClient(create_app())
    response = client.get("/api/v1/health/index-worker")

    assert response.status_code == 200
    payload = response.json()
    assert payload["code"] == "0"
    assert payload["data"]["status"] == "BUSY"
    assert payload["data"]["worker_id"] == "worker-test"
    assert payload["data"]["current_job_id"] == "job-123"
    assert payload["data"]["current_stage"] == "EMBEDDING"
    get_settings.cache_clear()
