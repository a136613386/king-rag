from __future__ import annotations

import json
import urllib.request

from app.core.config import get_settings
from app.rag.schemas import ChatSource


def generate_answer(query: str, prompt_context: str, sources: list[ChatSource]) -> str:
    if not sources:
        return "当前知识库未检索到足够依据，无法确认答案。"
    llm_answer = _call_openai_compatible(query, prompt_context)
    if llm_answer:
        return llm_answer
    lines = ["根据当前知识库可检索到的资料："]
    for index, source in enumerate(sources[:3], start=1):
        lines.append(f"{index}. {source.excerpt}（来源{index}：{source.document_name}）")
    return "\n".join(lines)


def _call_openai_compatible(query: str, prompt_context: str) -> str:
    settings = get_settings()
    if not settings.deepseek_api_key:
        return ""
    payload = {
        "model": settings.llm_model,
        "temperature": settings.llm_temperature,
        "max_tokens": settings.llm_max_tokens,
        "messages": [
            {
                "role": "system",
                "content": (
                    "你是企业金融知识库问答助手。只能基于用户提供的结构化来源回答；"
                    "依据不足时必须说明无法确认；关键结论尽量标注来源编号。"
                    "不得生成投资建议、交易建议或资金操作指令。"
                ),
            },
            {"role": "user", "content": f"问题：{query}\n\n结构化来源：\n{prompt_context}"},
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
    except Exception:
        return ""
    try:
        return str(data["choices"][0]["message"]["content"]).strip()
    except Exception:
        return ""
