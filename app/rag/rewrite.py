from __future__ import annotations

import json
import urllib.request

from app.core.config import get_settings

REFERENCE_TOKENS = ("它", "这个", "那个", "上述", "刚才", "上面", "继续", "还有", "该", "前面")


def rewrite_query_if_needed(query: str, turns: list[dict], *, need_rewrite: bool) -> tuple[str, str]:
    cleaned = query.strip()
    if not need_rewrite:
        return cleaned, ""
    if not turns:
        return cleaned, "missing_history"

    previous = turns[0]
    anchor = str(previous.get("rewritten_query") or previous.get("query") or "").strip()
    if not anchor:
        return cleaned, "missing_anchor"

    if not _looks_like_follow_up(cleaned):
        return cleaned, "no_reference"

    rewritten = _call_rewrite_llm(cleaned, turns[:3])
    if rewritten:
        return rewritten, "llm_follow_up_rewrite"
    return f"{anchor}；追问：{cleaned}", "rule_follow_up_rewrite"


def _looks_like_follow_up(query: str) -> bool:
    return len(query) <= 16 or any(token in query for token in REFERENCE_TOKENS)


def _call_rewrite_llm(query: str, turns: list[dict]) -> str:
    settings = get_settings()
    if not settings.deepseek_api_key:
        return ""

    history = []
    for turn in turns[:3]:
        history.append(
            {
                "query": str(turn.get("query", "")),
                "rewritten_query": str(turn.get("rewritten_query", "")),
                "answer_summary": str(turn.get("answer_summary", ""))[:300],
                "source_refs": turn.get("source_refs", [])[:3] if isinstance(turn.get("source_refs"), list) else [],
            }
        )
    payload = {
        "model": settings.llm_model,
        "temperature": 0,
        "max_tokens": 300,
        "messages": [
            {
                "role": "system",
                "content": (
                    "你负责把企业知识库的追问改写为完整独立问题。"
                    "只能补全历史中明确出现的对象，不得新增产品、客户、时间、业务动作或权限范围。"
                    "如果无法唯一还原，返回空字符串。只返回改写后的问题文本。"
                ),
            },
            {
                "role": "user",
                "content": f"历史：{json.dumps(history, ensure_ascii=False)}\n追问：{query}",
            },
        ],
    }
    request = urllib.request.Request(
        settings.llm_base_url.rstrip("/") + "/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Authorization": f"Bearer {settings.deepseek_api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=settings.llm_timeout_seconds) as response:
            data = json.loads(response.read().decode("utf-8"))
        return str(data["choices"][0]["message"]["content"]).strip().strip("\"'")
    except Exception:
        return ""
