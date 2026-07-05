from __future__ import annotations

import json
from uuid import uuid4

import redis

from app.core.config import get_settings


def new_session_id() -> str:
    return uuid4().hex


class ChatMemory:
    def __init__(self) -> None:
        settings = get_settings()
        self.redis_url = settings.redis_url
        self.ttl_seconds = 24 * 60 * 60
        self.max_turns = 3
        self._client = None

    def _redis(self):
        if not self.redis_url:
            return None
        if self._client is None:
            self._client = redis.Redis.from_url(self.redis_url, decode_responses=True, socket_timeout=1)
        return self._client

    def key(self, tenant_id: str, user_id: int, session_id: str) -> str:
        return f"session:{tenant_id}:{user_id}:{session_id}:turns"

    def load_turns(self, tenant_id: str, user_id: int, session_id: str) -> list[dict]:
        client = self._redis()
        if client is None:
            return []
        try:
            values = client.lrange(self.key(tenant_id, user_id, session_id), 0, self.max_turns - 1)
        except Exception:
            return []
        turns: list[dict] = []
        for value in values:
            try:
                turns.append(json.loads(value))
            except json.JSONDecodeError:
                continue
        return turns

    def save_turn(self, tenant_id: str, user_id: int, session_id: str, turn: dict) -> None:
        client = self._redis()
        if client is None:
            return
        key = self.key(tenant_id, user_id, session_id)
        try:
            client.lpush(key, json.dumps(turn, ensure_ascii=False))
            client.ltrim(key, 0, self.max_turns - 1)
            client.expire(key, self.ttl_seconds)
        except Exception:
            return


memory = ChatMemory()

