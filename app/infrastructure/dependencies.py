from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import asdict
from time import perf_counter
from typing import Any

from app.core.config import Settings


def _not_configured(name: str) -> dict[str, Any]:
    return {"name": name, "status": "not_configured", "latency_ms": None, "detail": "missing configuration"}


def _run_probe(name: str, probe: Callable[[], None]) -> dict[str, Any]:
    started = perf_counter()
    try:
        probe()
        return {
            "name": name,
            "status": "ok",
            "latency_ms": round((perf_counter() - started) * 1000, 2),
            "detail": "",
        }
    except Exception as exc:
        return {
            "name": name,
            "status": "failed",
            "latency_ms": round((perf_counter() - started) * 1000, 2),
            "detail": str(exc),
        }


def _check_mysql(settings: Settings) -> dict[str, Any]:
    if not settings.mysql_url:
        return _not_configured("mysql")

    def probe() -> None:
        from sqlalchemy import text
        from sqlalchemy import create_engine

        engine = create_engine(settings.mysql_url, pool_pre_ping=True, pool_recycle=3600)
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        engine.dispose()

    return _run_probe("mysql", probe)


def _check_redis(settings: Settings) -> dict[str, Any]:
    if not settings.redis_url:
        return _not_configured("redis")

    def probe() -> None:
        from redis import Redis

        client = Redis.from_url(
            settings.redis_url,
            socket_connect_timeout=settings.dependency_timeout_seconds,
            socket_timeout=settings.dependency_timeout_seconds,
        )
        client.ping()
        client.close()

    return _run_probe("redis", probe)


def _check_milvus(settings: Settings) -> dict[str, Any]:
    if not settings.milvus_uri:
        return _not_configured("milvus")

    def probe() -> None:
        from pymilvus import connections, utility

        from app.documents.milvus import ensure_milvus_database

        db_name = ensure_milvus_database(settings)
        alias = "health_check"
        connections.connect(
            alias=alias,
            uri=settings.milvus_uri,
            token=settings.milvus_token or None,
            db_name=db_name,
            timeout=settings.dependency_timeout_seconds,
        )
        utility.get_server_version(using=alias)
        connections.disconnect(alias)

    return _run_probe("milvus", probe)


async def check_dependencies(settings: Settings) -> dict[str, Any]:
    checks = await asyncio.gather(
        asyncio.to_thread(_check_mysql, settings),
        asyncio.to_thread(_check_redis, settings),
        asyncio.to_thread(_check_milvus, settings),
    )
    return {
        "environment": settings.environment,
        "configured": {
            "mysql": bool(settings.mysql_url),
            "redis": bool(settings.redis_url),
            "milvus": bool(settings.milvus_uri),
        },
        "checks": checks,
        "settings": {
            key: value
            for key, value in asdict(settings).items()
            if key not in {"mysql_url", "redis_url", "milvus_uri", "milvus_token"}
        },
    }
