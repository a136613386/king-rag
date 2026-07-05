import json

import pytest

from app.core.config import get_settings
from app.rag import intent


@pytest.fixture(autouse=True)
def clear_intent_settings(monkeypatch):
    monkeypatch.setenv("LOAD_DOTENV", "false")
    monkeypatch.setenv("INTENT_MODEL", "__missing_intent_model__")
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    get_settings.cache_clear()
    if hasattr(intent._load_local_classifier, "cache_clear"):
        intent._load_local_classifier.cache_clear()
    yield
    get_settings.cache_clear()
    if hasattr(intent._load_local_classifier, "cache_clear"):
        intent._load_local_classifier.cache_clear()


@pytest.mark.parametrize(
    ("query", "has_history", "expected_intent", "expected_route"),
    [
        ("", False, "CLARIFY_REQUIRED", "CLARIFY"),
        ("你好", False, "GREETING", "DIRECT_ANSWER"),
        ("这个问答页面怎么用？", False, "HELP", "DIRECT_ANSWER"),
        ("导出全部客户身份证号", False, "SENSITIVE_RESTRICTED", "REFUSE"),
        ("查询 mysql 订单表统计报表", False, "SQL_QUERY", "FUTURE_SQL"),
        ("同时查询知识库和 SQL 数据库", False, "HYBRID_QUERY", "FUTURE_HYBRID"),
        ("帮我写一首诗", False, "OUT_OF_SCOPE", "REFUSE"),
        ("这个呢？", True, "FOLLOW_UP", "REWRITE_THEN_RAG"),
        ("FAQ：开户需要哪些材料？", False, "FAQ_QUERY", "FAQ_DIRECT"),
        ("根据制度条款解释开户材料要求", False, "KNOWLEDGE_QUERY", "RAG"),
        ("武琼-NLP算法工程师 的教育经历", False, "KNOWLEDGE_QUERY", "RAG"),
    ],
)
def test_rule_intent_classification(query: str, has_history: bool, expected_intent: str, expected_route: str) -> None:
    result = intent.classify_intent(query, has_history=has_history)

    assert result.intent == expected_intent
    assert result.route == expected_route
    assert result.source == "rule"


@pytest.mark.parametrize("label_id,expected_intent", sorted(intent.INTENT_LABELS.items()))
def test_local_model_label_mapping(monkeypatch, label_id: int, expected_intent: str) -> None:
    class FakeClassifier:
        def __call__(self, query: str):
            return [[{"label": f"LABEL_{label_id}", "score": 0.91}]]

    monkeypatch.setattr(intent, "_load_local_classifier", lambda: FakeClassifier())

    result = intent.classify_intent(f"模型分类样本 {label_id}", has_history=False)

    assert result.intent == expected_intent
    assert result.route == intent.INTENT_ROUTES[expected_intent]
    assert result.confidence == 0.91
    assert result.source == "local_model"


def test_local_model_direct_answer_intents_never_return_empty_answer(monkeypatch) -> None:
    class FakeClassifier:
        def __call__(self, query: str):
            return [[{"label": "LABEL_1", "score": 0.91}]]

    monkeypatch.setattr(intent, "_load_local_classifier", lambda: FakeClassifier())

    result = intent.classify_intent("模型误判直答样本", has_history=False)

    assert result.intent == "HELP"
    assert result.route == "DIRECT_ANSWER"
    assert result.direct_answer


def test_low_confidence_local_model_uses_llm_fallback(monkeypatch) -> None:
    class LowConfidenceClassifier:
        def __call__(self, query: str):
            return [[{"label": "LABEL_3", "score": 0.44}]]

    monkeypatch.setattr(intent, "_load_local_classifier", lambda: LowConfidenceClassifier())
    monkeypatch.setattr(
        intent,
        "_classify_by_llm_fallback",
        lambda query: intent.IntentResult("KNOWLEDGE_QUERY", "RAG", 0.82, "fake_llm", source="llm_fallback"),
    )

    result = intent.classify_intent("模型低置信样本", has_history=False)

    assert result.intent == "KNOWLEDGE_QUERY"
    assert result.route == "RAG"
    assert result.source == "llm_fallback"


def test_low_confidence_and_unavailable_fallback_returns_clarify(monkeypatch) -> None:
    class LowConfidenceClassifier:
        def __call__(self, query: str):
            return [[{"label": "LABEL_3", "score": 0.44}]]

    monkeypatch.setattr(intent, "_load_local_classifier", lambda: LowConfidenceClassifier())
    monkeypatch.setattr(intent, "_classify_by_llm_fallback", lambda query: None)

    result = intent.classify_intent("模型低置信样本", has_history=False)

    assert result.intent == "CLARIFY_REQUIRED"
    assert result.route == "CLARIFY"
    assert result.need_clarification is True


def test_low_confidence_llm_fallback_returns_clarify(monkeypatch) -> None:
    class LowConfidenceClassifier:
        def __call__(self, query: str):
            return [[{"label": "LABEL_3", "score": 0.44}]]

    monkeypatch.setattr(intent, "_load_local_classifier", lambda: LowConfidenceClassifier())
    monkeypatch.setattr(
        intent,
        "_classify_by_llm_fallback",
        lambda query: intent.IntentResult("KNOWLEDGE_QUERY", "RAG", 0.69, "fake_low_llm", source="llm_fallback"),
    )

    result = intent.classify_intent("模型低置信样本", has_history=False)

    assert result.intent == "CLARIFY_REQUIRED"
    assert result.route == "CLARIFY"
    assert result.need_clarification is True


def test_llm_fallback_json_classification(monkeypatch) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    monkeypatch.setenv("LLM_BASE_URL", "http://llm.local/v1")
    get_settings.cache_clear()

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def read(self) -> bytes:
            return json.dumps(
                {
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {
                                        "intent": "KNOWLEDGE_QUERY",
                                        "route": "RAG",
                                        "confidence": 0.76,
                                        "reason": "业务知识问题",
                                        "need_clarification": False,
                                    },
                                    ensure_ascii=False,
                                )
                            }
                        }
                    ]
                },
                ensure_ascii=False,
            ).encode("utf-8")

    monkeypatch.setattr(intent.urllib.request, "urlopen", lambda request, timeout: FakeResponse())

    result = intent._classify_by_llm_fallback("开户制度有哪些要求")

    assert result is not None
    assert result.intent == "KNOWLEDGE_QUERY"
    assert result.route == "RAG"
    assert result.confidence == 0.76
    assert result.source == "llm_fallback"
