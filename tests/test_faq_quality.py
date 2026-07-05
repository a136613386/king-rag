from types import SimpleNamespace

from app.documents.stage_handlers import _evaluate_faq_quality


def section(title: str, body_text: str):
    return SimpleNamespace(title=title, body_text=body_text, section_key="s0001")


def test_faq_quality_detects_short_answer_and_similar_duplicate() -> None:
    sections = [
        section(
            "FAQ",
            "\n".join(
                [
                    "Q: 开户需要哪些材料？",
                    "A: 身份证",
                    "Q: 开户需要哪些材料呢？",
                    "A: 需要身份证明、风险测评和 KYC 审核。",
                ]
            ),
        )
    ]

    result = _evaluate_faq_quality(sections)

    assert result is not None
    assert result["short_answer_count"] == 1
    assert result["similar_duplicate_count"] == 1
    assert result["short_answer_ratio"] > 0
    assert result["faq_duplicate_ratio"] > 0
