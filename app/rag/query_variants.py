from __future__ import annotations

import re

REPLACEMENTS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bKYC\b", re.IGNORECASE), "客户尽职调查"),
    (re.compile(r"\bAML\b", re.IGNORECASE), "反洗钱"),
    (re.compile(r"\bSOP\b", re.IGNORECASE), "标准流程"),
    (re.compile(r"适当性"), "适配性"),
    (re.compile(r"适配性"), "适当性"),
    (re.compile(r"客户尽调"), "客户尽职调查"),
    (re.compile(r"流程"), "办理流程"),
    (re.compile(r"回撤"), "最大回撤"),
]

PROTECTED_TOKEN_RE = re.compile(
    r"(\d{4}[-年]\d{1,2}[-月]?\d{0,2}日?|\d+(?:\.\d+)?%?|R[1-5]|《[^》]+》|[A-Za-z0-9_]+产品|客户[A-Za-z0-9_\u4e00-\u9fa5]{0,12})",
    re.IGNORECASE,
)
BUSINESS_ACTION_RE = re.compile(r"(开户|申购|赎回|转账|审批|签约|付款|回款|授权|导出|删除|修改)")


def generate_query_variants(base_query: str, *, enabled: bool, max_extra: int = 2) -> list[str]:
    cleaned = base_query.strip()
    if not cleaned:
        return []
    variants = [cleaned]
    if not enabled or max_extra <= 0:
        return variants

    for pattern, replacement in REPLACEMENTS:
        if len(variants) >= max_extra + 1:
            break
        if not pattern.search(cleaned):
            continue
        candidate = pattern.sub(replacement, cleaned).strip()
        if _safe_variant(cleaned, candidate) and candidate not in variants:
            variants.append(candidate)
    return variants


def _safe_variant(original: str, candidate: str) -> bool:
    if not candidate or candidate == original:
        return False
    if len(candidate) > max(len(original) + 12, int(len(original) * 1.4)):
        return False
    if _protected_tokens(candidate) - _protected_tokens(original):
        return False
    if _business_actions(candidate) - _business_actions(original):
        return False
    return True


def _protected_tokens(value: str) -> set[str]:
    return {item.upper() for item in PROTECTED_TOKEN_RE.findall(value)}


def _business_actions(value: str) -> set[str]:
    return set(BUSINESS_ACTION_RE.findall(value))
