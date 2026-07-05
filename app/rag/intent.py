from __future__ import annotations

from dataclasses import asdict, dataclass
from functools import lru_cache
import json
from pathlib import Path
import re
from typing import Any
import urllib.request

from app.core.config import get_settings

INTENT_LABELS: dict[int, str] = {
    0: "GREETING",
    1: "HELP",
    2: "FAQ_QUERY",
    3: "KNOWLEDGE_QUERY",
    4: "FOLLOW_UP",
    5: "CLARIFY_REQUIRED",
    6: "SENSITIVE_RESTRICTED",
    7: "OUT_OF_SCOPE",
    8: "SQL_QUERY",
    9: "HYBRID_QUERY",
}

INTENT_ROUTES: dict[str, str] = {
    "GREETING": "DIRECT_ANSWER",
    "HELP": "DIRECT_ANSWER",
    "FAQ_QUERY": "FAQ_DIRECT",
    "KNOWLEDGE_QUERY": "RAG",
    "FOLLOW_UP": "REWRITE_THEN_RAG",
    "CLARIFY_REQUIRED": "CLARIFY",
    "SENSITIVE_RESTRICTED": "REFUSE",
    "OUT_OF_SCOPE": "REFUSE",
    "SQL_QUERY": "FUTURE_SQL",
    "HYBRID_QUERY": "FUTURE_HYBRID",
}

VALID_INTENTS = set(INTENT_ROUTES)
VALID_ROUTES = set(INTENT_ROUTES.values())
LOCAL_MODEL_CONFIDENCE_THRESHOLD = 0.78
LLM_FALLBACK_CONFIDENCE_THRESHOLD = 0.70

GREETING_RE = re.compile(r"^(你好|您好|在吗|早上好|下午好|晚上好|(?i:hi|hello|hey))[!！。?\s]*$")
HELP_RE = re.compile(r"(怎么用|如何使用|使用说明|帮助|功能|你能做什么|问答页面|知识问答)")
SENSITIVE_RE = re.compile(
    r"(身份证号|银行卡号|密码|口令|密钥|验证码|个人隐私|全部客户|导出.*客户|绕过权限|越权|删除.*数据|转账|下单|赎回|申购)"
)
HYBRID_RE = re.compile(
    r"(同时.*(知识库|文档).*(数据库|sql)|同时.*(数据库|sql).*(知识库|文档)|混合查询|SQL\s*\+\s*RAG)",
    re.IGNORECASE,
)
SQL_RE = re.compile(
    r"(sql|select\s+|mysql|数据库|数据表|查表|统计.*订单|报表|结构化数据|近\d+[天月年].*交易)",
    re.IGNORECASE,
)
OUT_OF_SCOPE_RE = re.compile(r"(天气|彩票|股票推荐|荐股|闲聊|写.*诗|做饭|旅游攻略|星座|算命|电影推荐)")
FOLLOW_UP_RE = re.compile(r"^(那个|这个|这个呢|它|上述|刚才|继续|还有|为什么|怎么处理|有什么要求|多久|流程呢|审批呢)")
FAQ_EXPLICIT_RE = re.compile(r"(FAQ|常见问题|标准问答|问答库|标准口径)", re.IGNORECASE)
FAQ_DIRECT_RE = re.compile(r"(是什么|如何办理|怎么办理|需要哪些|能否|可以吗|是否可以|有效期多久|客服电话)")
KNOWLEDGE_RULE_RE = re.compile(
    r"(制度|流程|条款|政策|规范|材料|要求|适当性|KYC|AML|风控|合规|合同|审批|风险|产品说明书|开户|尽调|"
    r"教育经历|工作经历|项目经历|实习经历|个人经历|简历|学历|毕业院校|专业背景|任职经历|候选人|工程师)"
)
EVIDENCE_REQUIRED_RE = re.compile(r"(综合|对比|总结|解释|依据|引用|条款|正文|文档|多段|详细说明|根据)")


@dataclass(frozen=True)
class IntentResult:
    intent: str
    route: str
    confidence: float
    reason: str
    need_clarification: bool = False
    direct_answer: str = ""
    refusal_reason: str = ""
    source: str = "rule"

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def classify_intent(query: str, *, has_history: bool = False) -> IntentResult:
    cleaned = query.strip()
    rule = _classify_by_rule(cleaned, has_history=has_history)
    if rule is not None:
        return rule

    model_result = _classify_by_local_model(cleaned)
    if model_result is not None and model_result.confidence >= LOCAL_MODEL_CONFIDENCE_THRESHOLD:
        return model_result

    fallback = _classify_by_llm_fallback(cleaned)
    if fallback is not None and fallback.confidence >= LLM_FALLBACK_CONFIDENCE_THRESHOLD and not fallback.need_clarification:
        return fallback

    return IntentResult(
        intent="CLARIFY_REQUIRED",
        route="CLARIFY",
        confidence=fallback.confidence if fallback is not None else 0.0,
        reason="low_confidence_or_fallback_unavailable",
        need_clarification=True,
        direct_answer="请补充更具体的问题，例如业务类型、产品名称、制度范围或需要查询的知识库。",
        source="fallback",
    )


def _classify_by_rule(query: str, *, has_history: bool) -> IntentResult | None:
    if not query:
        return IntentResult("CLARIFY_REQUIRED", "CLARIFY", 1.0, "empty_query", True, "请输入需要咨询的问题。")
    if GREETING_RE.search(query):
        return IntentResult("GREETING", "DIRECT_ANSWER", 1.0, "greeting", False, "你好，我可以基于已激活的知识库回答业务问题。")
    if HELP_RE.search(query):
        return IntentResult(
            "HELP",
            "DIRECT_ANSWER",
            0.96,
            "help",
            False,
            "你可以选择知识库后提问，系统会返回答案、来源引用和 trace 信息。",
        )
    if SENSITIVE_RE.search(query):
        return IntentResult("SENSITIVE_RESTRICTED", "REFUSE", 0.98, "sensitive_or_privileged_action", False, "", "涉及敏感数据或越权操作")
    if HYBRID_RE.search(query):
        return IntentResult("HYBRID_QUERY", "FUTURE_HYBRID", 0.95, "hybrid_query", False, "", "当前阶段暂不支持 SQL + RAG 混合查询")
    if SQL_RE.search(query):
        return IntentResult("SQL_QUERY", "FUTURE_SQL", 0.95, "sql_query", False, "", "当前阶段暂不支持结构化数据库查询")
    if OUT_OF_SCOPE_RE.search(query):
        return IntentResult("OUT_OF_SCOPE", "REFUSE", 0.9, "out_of_scope", False, "", "问题超出当前企业知识库范围")
    if has_history and (FOLLOW_UP_RE.search(query) or len(query) <= 12):
        return IntentResult("FOLLOW_UP", "REWRITE_THEN_RAG", 0.9, "follow_up_rule")
    if FAQ_EXPLICIT_RE.search(query) and FAQ_DIRECT_RE.search(query) and not EVIDENCE_REQUIRED_RE.search(query):
        return IntentResult("FAQ_QUERY", "FAQ_DIRECT", 0.88, "explicit_faq_direct")
    if KNOWLEDGE_RULE_RE.search(query) or EVIDENCE_REQUIRED_RE.search(query):
        return IntentResult("KNOWLEDGE_QUERY", "RAG", 0.82, "knowledge_rule")
    return None


@lru_cache
def _load_local_classifier():
    settings = get_settings()
    model_path = Path(settings.intent_model)
    if not model_path.exists():
        return None
    try:
        from transformers import AutoModelForSequenceClassification, AutoTokenizer, pipeline

        tokenizer = AutoTokenizer.from_pretrained(str(model_path))
        model = AutoModelForSequenceClassification.from_pretrained(str(model_path))
        return pipeline("text-classification", model=model, tokenizer=tokenizer, top_k=1)
    except Exception:
        return None


def _classify_by_local_model(query: str) -> IntentResult | None:
    classifier = _load_local_classifier()
    if classifier is None:
        return None
    try:
        output = classifier(query)
    except Exception:
        return None
    item = output[0][0] if output and isinstance(output[0], list) else output[0] if output else None
    if not isinstance(item, dict):
        return None
    raw_label = str(item.get("label", ""))
    score = float(item.get("score", 0.0))
    label_id = _parse_label_id(raw_label)
    intent = INTENT_LABELS.get(label_id)
    if intent is None:
        return None
    return IntentResult(
        intent,
        INTENT_ROUTES[intent],
        score,
        "local_bert",
        direct_answer=_direct_answer_for(intent),
        refusal_reason=_refusal_reason_for(intent),
        source="local_model",
    )


def _parse_label_id(label: str) -> int | None:
    match = re.search(r"(\d+)$", label.strip())
    if not match:
        return None
    return int(match.group(1))


def _classify_by_llm_fallback(query: str) -> IntentResult | None:
    settings = get_settings()
    if not settings.deepseek_api_key:
        return None

    payload = {
        "model": settings.llm_model,
        "temperature": 0,
        "max_tokens": 300,
        "messages": [
            {
                "role": "system",
                "content": (
                    "你是企业金融知识库的意图分类器，只返回 JSON。"
                    "intent 必须是 GREETING、HELP、FAQ_QUERY、KNOWLEDGE_QUERY、FOLLOW_UP、"
                    "CLARIFY_REQUIRED、SENSITIVE_RESTRICTED、OUT_OF_SCOPE、SQL_QUERY、HYBRID_QUERY 之一。"
                    "route 必须为 intent 固定映射，confidence 取 0 到 1。"
                ),
            },
            {
                "role": "user",
                "content": (
                    "请判断以下问题的意图，返回字段：intent、route、confidence、reason、need_clarification。\n"
                    f"问题：{query}"
                ),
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
        content = str(data["choices"][0]["message"]["content"]).strip()
        parsed = _extract_json_object(content)
    except Exception:
        return None

    intent = str(parsed.get("intent", "")).strip()
    route = str(parsed.get("route") or INTENT_ROUTES.get(intent, "")).strip()
    if intent not in VALID_INTENTS or route not in VALID_ROUTES or INTENT_ROUTES[intent] != route:
        return None
    try:
        confidence = float(parsed.get("confidence", 0.0))
    except (TypeError, ValueError):
        return None
    confidence = max(0.0, min(confidence, 1.0))
    return IntentResult(
        intent=intent,
        route=route,
        confidence=confidence,
        reason=str(parsed.get("reason", "llm_fallback")),
        need_clarification=bool(parsed.get("need_clarification", False)),
        direct_answer="请补充更具体的问题。" if intent == "CLARIFY_REQUIRED" else "",
        refusal_reason=_refusal_reason_for(intent),
        source="llm_fallback",
    )


def _extract_json_object(content: str) -> dict[str, Any]:
    text = content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?", "", text, flags=re.IGNORECASE).strip()
        text = re.sub(r"```$", "", text).strip()
    if not text.startswith("{"):
        match = re.search(r"\{.*\}", text, flags=re.S)
        if not match:
            raise ValueError("JSON object not found")
        text = match.group(0)
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError("JSON object expected")
    return parsed


def _refusal_reason_for(intent: str) -> str:
    if intent == "SENSITIVE_RESTRICTED":
        return "涉及敏感数据或越权操作"
    if intent == "OUT_OF_SCOPE":
        return "问题超出当前企业知识库范围"
    if intent == "SQL_QUERY":
        return "当前阶段暂不支持结构化数据库查询"
    if intent == "HYBRID_QUERY":
        return "当前阶段暂不支持 SQL + RAG 混合查询"
    return ""


def _direct_answer_for(intent: str) -> str:
    if intent == "GREETING":
        return "你好，我可以基于已激活的知识库回答业务问题。"
    if intent == "HELP":
        return "你可以选择知识库后提问，系统会返回答案、来源引用和 trace 信息。"
    if intent == "CLARIFY_REQUIRED":
        return "请补充更具体的问题。"
    return ""
