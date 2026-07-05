from app.core.config import get_settings
from app.documents import milvus


def test_get_milvus_client_creates_configured_database(monkeypatch) -> None:
    created_databases: list[str] = []
    clients: list[object] = []

    class FakeMilvusClient:
        def __init__(self, *, uri: str, token: str | None = None, db_name: str = "") -> None:
            self.uri = uri
            self.token = token
            self.db_name = db_name
            self.closed = False
            clients.append(self)

        def list_databases(self) -> list[str]:
            return ["default"] + created_databases

        def create_database(self, db_name: str) -> None:
            created_databases.append(db_name)

        def close(self) -> None:
            self.closed = True

    monkeypatch.setenv("LOAD_DOTENV", "false")
    monkeypatch.setenv("MILVUS_URI", "http://milvus:19530")
    monkeypatch.setenv("MILVUS_TOKEN", "")
    monkeypatch.setenv("MILVUS_DB_NAME", "king_rag")
    get_settings.cache_clear()
    milvus.get_milvus_client.cache_clear()
    monkeypatch.setattr(milvus, "MilvusClient", FakeMilvusClient)

    client = milvus.get_milvus_client()

    assert created_databases == ["king_rag"]
    assert clients[0].db_name == ""
    assert clients[0].closed is True
    assert client.db_name == "king_rag"

    milvus.get_milvus_client.cache_clear()
    get_settings.cache_clear()


def test_get_milvus_client_does_not_create_default_database(monkeypatch) -> None:
    created_databases: list[str] = []
    clients: list[object] = []

    class FakeMilvusClient:
        def __init__(self, *, uri: str, token: str | None = None, db_name: str = "") -> None:
            self.db_name = db_name
            clients.append(self)

        def list_databases(self) -> list[str]:
            return ["default"]

        def create_database(self, db_name: str) -> None:
            created_databases.append(db_name)

        def close(self) -> None:
            pass

    monkeypatch.setenv("LOAD_DOTENV", "false")
    monkeypatch.setenv("MILVUS_URI", "http://milvus:19530")
    monkeypatch.setenv("MILVUS_DB_NAME", "default")
    get_settings.cache_clear()
    milvus.get_milvus_client.cache_clear()
    monkeypatch.setattr(milvus, "MilvusClient", FakeMilvusClient)

    client = milvus.get_milvus_client()

    assert created_databases == []
    assert len(clients) == 1
    assert client.db_name == "default"

    milvus.get_milvus_client.cache_clear()
    get_settings.cache_clear()
