from __future__ import annotations

from dataclasses import asdict, dataclass
import re
from typing import Any

from app.rag.intent import IntentResult

PRICING_RE = re.compile(r"(费用|价格|金额|收益|费率|成本|报销|付款|回款|保证金|税费|利率)")
COMPLIANCE_RE = re.compile(r"(合规|监管|合同|条款|审计|风险|适当性|反洗钱|KYC|AML|隐私|保密|授权)", re.IGNORECASE)
TROUBLE_RE = re.compile(r"(失败|异常|报错|无法|排查|错误|告警|超时)")
SUMMARY_RE = re.compile(r"(总结|归纳|对比|区别|有哪些|包括|主要内容|清单|列出)")
TABLE_RE = re.compile(r"(表格|清单|台账|字段|列名|明细|金额|责任人|付款节点|材料清单|列表)")
ABBR_RE = re.compile(r"\b(KYC|AML|NAV|R[1-5]|SOP)\b", re.IGNORECASE)
SYNONYM_RE = re.compile(r"(适当性|适配性|回撤|流程|反洗钱|客户尽调|尽职调查|产品风险等级)")


@dataclass(frozen=True)
class QueryAnalysis:
    need_rewrite: bool
    need_variants: bool
    question_category: str
    prefer_table: bool
    reason: str

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def analyze_query(query: str, intent: IntentResult, *, has_history: bool) -> QueryAnalysis:
    cleaned = query.strip()
    category = _question_category(cleaned)
    prefer_table = bool(TABLE_RE.search(cleaned))
    need_rewrite = intent.intent == "FOLLOW_UP" and has_history
    need_variants = _needs_variants(cleaned, intent)

    reasons = [category]
    if prefer_table:
        reasons.append("prefer_table")
    if need_rewrite:
        reasons.append("need_rewrite")
    if need_variants:
        reasons.append("need_variants")
    return QueryAnalysis(
        need_rewrite=need_rewrite,
        need_variants=need_variants,
        question_category=category,
        prefer_table=prefer_table,
        reason=",".join(reasons),
    )


def _question_category(query: str) -> str:
    if PRICING_RE.search(query):
        return "pricing"
    if COMPLIANCE_RE.search(query):
        return "compliance"
    if TROUBLE_RE.search(query):
        return "troubleshooting"
    if SUMMARY_RE.search(query):
        return "summary"
    return "default"


def _needs_variants(query: str, intent: IntentResult) -> bool:
    if intent.intent not in {"KNOWLEDGE_QUERY", "FOLLOW_UP"}:
        return False
    if intent.intent == "FOLLOW_UP":
        return True
    return bool(ABBR_RE.search(query) or SYNONYM_RE.search(query))
