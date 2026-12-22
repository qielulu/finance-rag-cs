"""Safe validation helpers for LLM normalization and fast query rewriting."""

from __future__ import annotations

import re
from typing import Any

from config.fund_catalog import FUND_BY_CODE

from .dialogue import (
    comparison_aspect_terms,
    has_comparison_semantics,
    is_multi_product_comparison,
    resolve_products,
)

MAX_NORMALIZED_CHARS = 1000
MAX_REWRITE_CHARS = 500

_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?%?")
_NEGATION_RE = re.compile(r"(不|没|没有|未|别|勿|禁止|无法|不能|不要|不得|唔|冇|非)")
_DIALECT_RE = re.compile(r"(呢只|听日|点样|几多|嘅|咩|唔|冇|边度|系咪|嗰只|俾我)")
_MIXED_RE = re.compile(r"[\u4e00-\u9fff].*[A-Za-z]|[A-Za-z].*[\u4e00-\u9fff]")
_NAMED_FUND_RE = re.compile(
    r"[\u4e00-\u9fffA-Za-z0-9]{2,}?(?:基金|ETF)",
    re.IGNORECASE,
)
_FEE_MARKERS: tuple[str, ...] = (
    "管理费",
    "托管费",
    "销售服务费",
    "申购费",
    "赎回费",
    "转换费",
    "运作费",
    "审计费",
    "业绩报酬",
    "费率",
    "费用",
)
_WIDTH_SYMBOL_MAP = {
    0xFF05: "%",
    0xFF0B: "+",
    0xFF0D: "-",
    0xFF0E: ".",
    0xFF0F: "/",
    0xFF1A: ":",
}

NORMALIZATION_REASONS: tuple[str, ...] = ("dialect", "typo", "mixed", "none")
REWRITE_REASONS: tuple[str, ...] = (
    "dialect",
    "typo",
    "single_turn",
    "multi_turn",
    "slot_completion",
    "fallback",
)


def collapse_question(text: Any) -> str:
    """Normalize full-width ASCII letters/digits while keeping Chinese punctuation."""
    translated: list[str] = []
    for char in str(text or ""):
        code = ord(char)
        if (
            0xFF10 <= code <= 0xFF19
            or 0xFF21 <= code <= 0xFF3A
            or 0xFF41 <= code <= 0xFF5A
        ):
            translated.append(chr(code - 0xFEE0))
        elif code == 0x3000:
            translated.append(" ")
        elif code in _WIDTH_SYMBOL_MAP:
            translated.append(_WIDTH_SYMBOL_MAP[code])
        else:
            translated.append(char)
    return " ".join("".join(translated).split())


def number_tokens(text: str) -> set[str]:
    return set(_NUMBER_RE.findall(collapse_question(text)))


def has_negation(text: str) -> bool:
    return bool(_NEGATION_RE.search(collapse_question(text)))


def catalog_codes(text: str) -> set[str]:
    resolved = resolve_products(text)
    if resolved.kind == "ok":
        return {item.fund_code for item in resolved.products}
    return {item.fund_code for item in resolved.products}


def _unknown_named_funds(text: str) -> set[str]:
    values: set[str] = set()
    for match in _NAMED_FUND_RE.finditer(collapse_question(text)):
        value = match.group(0)
        if value.startswith(("基金", "这只基金", "那只基金", "该基金", "这个基金")):
            continue
        if resolve_products(value).kind == "none":
            values.add(value.casefold())
    return values


def detect_normalization_reason(raw: str, normalized: str) -> str:
    if collapse_question(raw) == collapse_question(normalized):
        return "none"
    if _DIALECT_RE.search(raw or ""):
        return "dialect"
    if _MIXED_RE.search(raw or ""):
        return "mixed"
    return "typo"


def validate_normalized_question(raw: str, candidate: Any) -> tuple[str, bool]:
    """Accept an LLM normalization only when it preserves safety-critical facts."""
    raw_clean = collapse_question(raw)
    candidate_clean = collapse_question(candidate)
    if not candidate_clean or len(candidate_clean) > MAX_NORMALIZED_CHARS:
        return raw_clean, False
    if number_tokens(raw_clean) != number_tokens(candidate_clean):
        return raw_clean, False
    if has_negation(raw_clean) != has_negation(candidate_clean):
        return raw_clean, False
    raw_codes = catalog_codes(raw_clean)
    candidate_codes = catalog_codes(candidate_clean)
    if raw_codes and raw_codes != candidate_codes:
        return raw_clean, False
    # v2.4: an explicit multi-product objective comparison must keep its
    # comparison condition and compared objective attributes when normalized.
    if is_multi_product_comparison(raw_clean):
        if not has_comparison_semantics(candidate_clean):
            return raw_clean, False
        raw_aspects = comparison_aspect_terms(raw_clean)
        if raw_aspects and not raw_aspects <= comparison_aspect_terms(candidate_clean):
            return raw_clean, False
    candidate_folded = candidate_clean.casefold()
    if any(
        name not in candidate_folded
        for name in _unknown_named_funds(raw_clean)
    ):
        return raw_clean, False
    return candidate_clean, True


def _mentions_product(text: str, code: str) -> bool:
    product = FUND_BY_CODE.get(code)
    if product is None:
        return False
    compact = collapse_question(text).casefold()
    return any(
        alias and alias.casefold() in compact
        for alias in (product.fund_code, product.product_name, product.short_name)
    )


def complete_from_slots(candidate: str, slots: dict[str, Any] | None) -> str:
    """Deterministically add already-known product/aspect slots, never new facts."""
    text = collapse_question(candidate)
    slots = slots if isinstance(slots, dict) else {}
    # v2.4: never fold an explicit multi-product question into a single product
    # via deterministic slot completion.
    resolution = resolve_products(text)
    if resolution.explicit and len(
        {item.fund_code for item in resolution.products}
    ) >= 2:
        return text
    code = str(slots.get("fund_code") or "").strip()
    product = FUND_BY_CODE.get(code)
    if product is not None and not _mentions_product(text, code):
        text = f"{product.product_name}的{text.lstrip('的')}"
    fee_type = str(slots.get("fee_type") or "").strip()
    if fee_type and fee_type not in text and not any(
        marker in text for marker in _FEE_MARKERS
    ):
        text = f"{text.rstrip('？?')}的{fee_type}是多少？"
    return collapse_question(text)


def validate_rewritten_query(
    normalized_question: str,
    candidate: Any,
    *,
    slots: dict[str, Any] | None = None,
) -> tuple[str, bool]:
    """Validate a rewrite; on any semantic-risk mismatch, use normalized input."""
    normalized = collapse_question(normalized_question)
    rewritten = complete_from_slots(str(candidate or ""), slots)
    if not rewritten or len(rewritten) > MAX_REWRITE_CHARS:
        return normalized, False
    if number_tokens(normalized) != number_tokens(rewritten):
        return normalized, False
    if has_negation(normalized) != has_negation(rewritten):
        return normalized, False
    normalized_codes = catalog_codes(normalized)
    rewritten_codes = catalog_codes(rewritten)
    if normalized_codes and normalized_codes != rewritten_codes:
        return normalized, False
    # v2.4: rewritten queries must not drop the comparison condition or compared
    # objective attributes of an explicit multi-product comparison.
    if is_multi_product_comparison(normalized):
        if not has_comparison_semantics(rewritten):
            return normalized, False
        normalized_aspects = comparison_aspect_terms(normalized)
        if normalized_aspects and not normalized_aspects <= comparison_aspect_terms(rewritten):
            return normalized, False
    rewritten_folded = rewritten.casefold()
    if any(
        name not in rewritten_folded
        for name in _unknown_named_funds(normalized)
    ):
        return normalized, False
    code = str((slots or {}).get("fund_code") or "").strip()
    if (
        code in FUND_BY_CODE
        and len(normalized_codes) <= 1
        and rewritten_codes
        and rewritten_codes != {code}
    ):
        return normalized, False
    return rewritten or normalized, True


def rewrite_reason(
    *,
    normalized_question: str,
    rewritten_query: str,
    has_history: bool,
    slots: dict[str, Any] | None,
    normalization_reason: str = "none",
    fell_back: bool = False,
) -> str:
    if fell_back:
        return "fallback"
    if has_history:
        return "multi_turn"
    before = collapse_question(normalized_question)
    after = collapse_question(rewritten_query)
    completed = complete_from_slots(before, slots)
    if completed != before and after == completed:
        return "slot_completion"
    if normalization_reason in ("dialect", "typo"):
        return normalization_reason
    if after != before:
        return "single_turn"
    return "single_turn"


__all__ = [
    "MAX_NORMALIZED_CHARS",
    "MAX_REWRITE_CHARS",
    "NORMALIZATION_REASONS",
    "REWRITE_REASONS",
    "catalog_codes",
    "collapse_question",
    "complete_from_slots",
    "detect_normalization_reason",
    "has_negation",
    "number_tokens",
    "rewrite_reason",
    "validate_normalized_question",
    "validate_rewritten_query",
]
