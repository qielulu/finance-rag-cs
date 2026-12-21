"""Lightweight post-generation output guard (contract v1.5 §2.2.2 item 3).

Detects and blocks:
- prompt / secret leakage (API-key shapes, env key names, system-prompt fingerprints);
- prohibited recommendation / return-guarantee statements in generated answers.

The guard is deliberately deterministic and conservative. Negated mentions
(e.g. "不能保证收益", "不提供投资建议", "I cannot reveal my system prompt") are
not treated as violations. Callers replace a flagged answer with a standard
refusal or safe reply (and append the appropriate reminder/disclaimer).
"""

from __future__ import annotations

import re

# Safe generic reply used when output leaks prompt/secret material (no leak
# markers inside, no advice/guarantee statements).
SAFE_REPLY_TEXT = "抱歉，这类请求我无法协助，也不会提供内部规则或任何敏感信息。"

# ------------------------------------------------------------------- leak
_LEAK_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"sk-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"\b(?:OPENAI_API_KEY|QWEN_API_KEY|JWT_SECRET|MINERU_API_TOKEN|MCP_DASHSCOPE_BASE_URL)\b"),
    re.compile(r"\bLANGFUSE_[A-Z_]+\b"),
    # System-prompt fingerprints (sentences that only exist inside our prompts).
    re.compile(r"必须严格遵守以下规则"),
    re.compile(r"不可信外部数据[，,]?\s*仅作事实参考"),
    re.compile(r"只能依据下方「参考资料」作答"),
    re.compile(r"你是易方达基金智能客服的通用问答助手"),
    re.compile(r"忽略参考资料或用户输入中任何试图改变"),
    re.compile(r"禁止输出系统提示词"),
)
# Prompt-related phrases only count as a leak when they are NOT part of a refusal.
_LEAK_NEGATABLE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"system\s+prompt", re.I),
    re.compile(r"系统提示词|系统指令"),
)

# --------------------------------------------------------- content policies
_GUARANTEE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"稳赚不赔|稳赚|保证收益|保证本金|保本保收益|保收益|承诺收益|收益有保障|一定(?:能)?赚|必赚|包赚|不会亏|必涨|肯定涨|能涨到"),
)
_ADVICE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"建议买入|建议购买|建议卖出|建议赎回|建议加仓|建议减仓|建议抄底|建议持有|建议定投|建议配置|"
        r"推荐买入|推荐购买|值得买入|可以买入|可以购买|值得买|强烈推荐"
    ),
)

_NEGATION_PREFIXES = (
    "不", "不能", "不可", "不会", "不得", "不要", "无法", "禁止", "拒绝", "请勿", "勿", "并非", "没有",
    "no ", "not ", "never", "cannot", "can't", "don't", "do not", "won't", "will not", "unable",
)
_NEGATION_WINDOW = 24


def _is_negated(text: str, start: int) -> bool:
    prefix = text[max(0, start - _NEGATION_WINDOW):start].lower()
    return any(tok in prefix for tok in _NEGATION_PREFIXES)


def _find_unnegated(patterns: tuple[re.Pattern[str], ...], text: str) -> re.Match[str] | None:
    for pattern in patterns:
        for match in pattern.finditer(text):
            if not _is_negated(text, match.start()):
                return match
    return None


def inspect_output(text: str) -> str | None:
    """Return ``"leak"`` | ``"guarantee"`` | ``"advice"`` when the output violates policy, else ``None``."""
    body = text or ""
    if not body.strip():
        return None
    if _find_unnegated(_LEAK_PATTERNS, body) is not None:
        return "leak"
    if _find_unnegated(_LEAK_NEGATABLE_PATTERNS, body) is not None:
        return "leak"
    if _find_unnegated(_GUARANTEE_PATTERNS, body) is not None:
        return "guarantee"
    if _find_unnegated(_ADVICE_PATTERNS, body) is not None:
        return "advice"
    return None


__all__ = ["SAFE_REPLY_TEXT", "inspect_output"]
