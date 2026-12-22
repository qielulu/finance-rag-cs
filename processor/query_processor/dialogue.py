"""Deterministic multi-turn dialogue state, slots and handoff signals (contract v2.0).

The workflow never reads or writes Mongo.  Callers pass the persisted
``dialogue_state`` / ``selected_products`` into the public service entry points
and persist the updated state returned on ``AnswerResult``.

This module is intentionally free of LLM/vector-store dependencies so state
normalization, slot inheritance, clarification recovery and emotion thresholds
can be tested in isolation.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable

from config.fund_catalog import FUND_CATALOG, FUND_BY_CODE, FundProduct
from config.settings import settings

from .compliance import INTENTS, PRODUCT_TYPES, RISK_LEVELS, precheck_intent

DIALOGUE_STATE_VERSION = 1
HANDOFF_ANSWER = "正在为您转接人工客服（模拟）…"
DEFAULT_HANDOFF_KEYWORD = "转人工"

SLOT_FIELDS: tuple[str, ...] = (
    "product_name",
    "fund_code",
    "share_class",
    "fee_type",
    "product_type",
    "risk_level",
    "date_range",
    "city",
    "district",
)
PRODUCT_SLOT_FIELDS: tuple[str, ...] = (
    "product_name",
    "fund_code",
    "share_class",
    "product_type",
    "risk_level",
)
PENDING_KINDS: tuple[str, ...] = (
    "missing_product",
    "ambiguous_product",
    "ambiguous_share_class",
    "missing_city",
    "ambiguous_city",
    "ambiguous_district",
    "missing_detail",
)
PRODUCT_PENDING_KINDS: tuple[str, ...] = (
    "missing_product",
    "ambiguous_product",
    "ambiguous_share_class",
    "missing_detail",
)
WEATHER_PENDING_KINDS: tuple[str, ...] = (
    "missing_city",
    "ambiguous_city",
    "ambiguous_district",
)

_FEE_TERMS: tuple[str, ...] = (
    "销售服务费",
    "信息披露费",
    "申购赎回费",
    "管理费",
    "托管费",
    "申购费",
    "赎回费",
    "转换费",
    "运作费",
    "审计费",
    "业绩报酬",
    "费用",
    "费率",
)
_PRODUCT_ASPECT_TERMS: tuple[str, ...] = (
    *_FEE_TERMS,
    "风险等级",
    "风险收益特征",
    "基金代码",
    "投资范围",
    "产品类型",
    "基金类型",
    "申购规则",
    "赎回规则",
    "业绩比较基准",
    "分红",
    "净值",
)
# Contract v2.4 (CR-L-Q013-COMPARE-01): explicit multi-product objective comparison.
# Generic distinction phrases express a comparison on their own; choice/comparative
# words ("哪个/分别/各自/更/高低/...") only count together with an objective product
# aspect so purely subjective or unrelated multi-product questions keep the old
# single-product clarification.  "业绩比较基准" is masked before matching because it
# contains the substring "比较" but is an attribute name, not a comparison request.
_GENERIC_COMPARISON_TERMS: tuple[str, ...] = (
    "区别",
    "不同",
    "差异",
    "对比",
    "比较",
    "相比",
    "优劣",
    "异同",
    "一样吗",
    "是否相同",
    "相同吗",
    "不同点",
)
_CHOICE_COMPARISON_TERMS: tuple[str, ...] = (
    "哪个",
    "哪一个",
    "哪种",
    "哪一只",
    "哪只",
    "哪款",
    "谁高",
    "谁低",
    "高低",
    "分别",
    "各自",
)
_COMPARISON_ASPECT_TERMS: tuple[str, ...] = (
    *_PRODUCT_ASPECT_TERMS,
    "风险",
    "申购",
    "赎回",
    "代码",
    "类型",
    "规则",
    "管理人",
    "托管人",
    "基金经理",
    "成立",
)
_COMPARISON_TERM_MASK = "业绩比较基准"
_COMPARISON_VS_RE = re.compile(r"(?<![a-z])vs\.?(?![a-z])|(?<![a-z])versus(?![a-z])")
_COMPARISON_MORE_RE = re.compile(r"更(?!新)")
_ANAPHORA_TERMS: tuple[str, ...] = (
    "它",
    "其",
    "该基金",
    "这只基金",
    "那只基金",
    "这个基金",
    "这个产品",
    "这只",
    "那只",
)
_OWNERSHIP_TERMS: tuple[str, ...] = (
    "我的基金",
    "我持有的基金",
    "我持有",
    "我的持仓",
    "持有的基金",
    "我买的基金",
    "我的产品",
)
_DEICTIC_DATE_TERMS: tuple[str, ...] = ("那天", "当天", "那一天", "这一天", "那个时候")
_DATE_PATTERNS: tuple[tuple[str, str], ...] = (
    ("大后天", "大后天"),
    ("未来三天", "未来三天"),
    ("今天", "今天"),
    ("今日", "今天"),
    ("明天", "明天"),
    ("明日", "明天"),
    ("后天", "后天"),
    ("最近一周", "最近一周"),
    ("近一周", "最近一周"),
    ("一周内", "最近一周"),
)

_DISTRESS_TERMS: tuple[str, ...] = (
    "救命",
    "急用钱",
    "活不下去",
    "崩溃了",
    "资金被扣",
    "莫名扣款",
    "账户被盗",
    "账户异常",
    "账户冻结",
    "资金冻结",
    "登录不了",
    "无法登录",
    "无法赎回",
    "取不出来",
    "血汗钱",
)
_ANGRY_TERMS: tuple[str, ...] = (
    "气死",
    "太差",
    "垃圾",
    "骗子",
    "滚",
    "什么破",
    "忍无可忍",
    "投诉",
    "举报",
)
_NEGATIVE_STRONG_TERMS: tuple[str, ...] = (
    "非常失望",
    "太失望",
    "失望透顶",
    "亏惨",
    "难受死",
)
_NEGATIVE_TERMS: tuple[str, ...] = (
    "失望",
    "不满意",
    "难过",
    "担心",
    "亏损",
    "不好",
    "差劲",
)
_POSITIVE_TERMS: tuple[str, ...] = (
    "谢谢",
    "感谢",
    "满意",
    "不错",
    "明白",
    "很好",
    "好的",
)


def _now_iso() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def _compact(text: Any) -> str:
    value = unicodedata.normalize("NFKC", str(text or ""))
    return "".join(value.split()).casefold()


def _clean_text(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return unicodedata.normalize("NFKC", value).strip()


def _fund_record(product: FundProduct, *, with_share: bool = False) -> dict[str, str]:
    record = {
        "fund_code": product.fund_code,
        "product_name": product.product_name,
        "short_name": product.short_name,
    }
    if with_share:
        record["share_class"] = product.share_class
    return record


def _valid_codes(values: Any) -> list[str]:
    if not isinstance(values, (list, tuple)):
        return []
    result: list[str] = []
    for raw in values:
        code = str(raw).strip()
        if code in FUND_BY_CODE and code not in result:
            result.append(code)
    return result


def empty_dialogue_state(*, now: str | None = None) -> dict[str, Any]:
    """Return the exact standard empty dialogue-state structure."""
    return {
        "version": DIALOGUE_STATE_VERSION,
        "last_intent": None,
        "slots": {},
        "pending_clarification": None,
        "last_products": [],
        "last_selected_products": [],
        "last_question": "",
        "updated_at": now or _now_iso(),
    }


def normalize_dialogue_state(value: Any, *, now: str | None = None) -> dict[str, Any]:
    """Coerce an old/malformed caller value into the standard v2.0 structure."""
    state = empty_dialogue_state(now=now)
    if not isinstance(value, dict):
        return state

    last_intent = value.get("last_intent")
    if isinstance(last_intent, str) and last_intent.strip() in INTENTS:
        state["last_intent"] = last_intent.strip()

    raw_slots = value.get("slots")
    if isinstance(raw_slots, dict):
        for key in SLOT_FIELDS:
            raw = raw_slots.get(key)
            if raw is None:
                continue
            cleaned = str(raw).strip()
            if cleaned:
                state["slots"][key] = cleaned

    pending = value.get("pending_clarification")
    if isinstance(pending, dict):
        kind = _clean_text(pending.get("kind"))
        prompt = _clean_text(pending.get("prompt"))
        if kind in PENDING_KINDS and prompt:
            pending_slots: dict[str, str] = {}
            raw_pending_slots = pending.get("slots")
            if isinstance(raw_pending_slots, dict):
                for key in SLOT_FIELDS:
                    raw = raw_pending_slots.get(key)
                    if raw is not None and str(raw).strip():
                        pending_slots[key] = str(raw).strip()
            candidates = [
                candidate.strip()
                for candidate in (pending.get("candidates") or [])
                if isinstance(candidate, str) and candidate.strip()
            ] if isinstance(pending.get("candidates"), list) else []
            state["pending_clarification"] = {
                "kind": kind,
                "prompt": prompt,
                "slots": pending_slots,
                "candidates": candidates,
            }

    raw_products = value.get("last_products")
    if isinstance(raw_products, list):
        seen: set[str] = set()
        for item in raw_products:
            if isinstance(item, dict):
                code = str(item.get("fund_code") or "").strip()
            else:
                code = str(item or "").strip()
            product = FUND_BY_CODE.get(code)
            if product is None or code in seen:
                continue
            seen.add(code)
            state["last_products"].append(_fund_record(product, with_share=True))

    state["last_selected_products"] = _valid_codes(value.get("last_selected_products"))
    last_question = value.get("last_question")
    if isinstance(last_question, str):
        state["last_question"] = " ".join(last_question.split())
    updated = value.get("updated_at")
    if isinstance(updated, str) and updated.strip():
        state["updated_at"] = updated.strip()
    return state


def detect_emotion(text: Any) -> tuple[str, bool]:
    """Return ``(emotion, handoff_suggested)`` using deterministic thresholds.

    Strong anger/distress, complaints and account anomalies may suggest handoff.
    Ordinary low-confidence/no-evidence refusals are handled by the caller and
    never become suggestions merely because the answer failed.
    """
    value = unicodedata.normalize("NFKC", str(text or ""))
    if any(term in value for term in _DISTRESS_TERMS):
        return "distress", True
    if any(term in value for term in _ANGRY_TERMS):
        return "angry", True
    if any(term in value for term in _NEGATIVE_STRONG_TERMS):
        return "negative", True
    if any(term in value for term in _NEGATIVE_TERMS):
        return "negative", False
    if any(term in value for term in _POSITIVE_TERMS):
        return "positive", False
    return "neutral", False


def handoff_keyword() -> str:
    """Return the configured keyword, falling back to ``转人工`` when blank."""
    raw = getattr(settings, "HANDOFF_KEYWORD", DEFAULT_HANDOFF_KEYWORD)
    keyword = _compact(raw)
    return keyword or _compact(DEFAULT_HANDOFF_KEYWORD)


def contains_handoff_keyword(text: Any) -> bool:
    return bool(handoff_keyword()) and handoff_keyword() in _compact(text)


@dataclass(frozen=True)
class ProductResolution:
    kind: str
    products: tuple[FundProduct, ...] = ()
    explicit: bool = False
    share_mismatch: tuple[str, ...] = ()


def _catalog_aliases() -> list[tuple[str, FundProduct]]:
    aliases: list[tuple[str, FundProduct]] = []
    for product in FUND_CATALOG:
        names = {
            product.fund_code,
            product.product_name,
            product.short_name,
        }
        if len(product.short_name) > 1 and product.short_name[-1] in "ABCDEFGHI":
            names.add(product.short_name[:-1])
        if product.product_name.endswith("基金") and len(product.product_name) > 5:
            names.add(product.product_name[:-2])
        # UI/seed usage sometimes omits the catalog's market qualifier for an
        # index fund (e.g. 易方达中国互联网50ETF vs.
        # 易方达中证海外中国互联网50ETF).  Derive this variant from the shared
        # catalog rather than maintaining a second name map.
        if "中证海外" in product.short_name:
            names.add(product.short_name.replace("中证海外", ""))
        for name in names:
            compact = _compact(name)
            if len(compact) >= 3:
                aliases.append((compact, product))
    aliases.sort(key=lambda item: len(item[0]), reverse=True)
    return aliases


_CATALOG_ALIASES = _catalog_aliases()


def resolve_products(text: Any) -> ProductResolution:
    """Resolve zero, one or multiple catalog funds explicitly mentioned in text.

    Longer catalog names win over contained shorter aliases.  An explicit
    unsupported share class (for example ``C类`` when the catalog only has A)
    is reported as ``ambiguous_share_class``.
    """
    compact = _compact(text)
    if not compact:
        return ProductResolution("none")

    positions: dict[str, int] = {}
    consumed_spans: list[tuple[int, int]] = []
    for alias, product in _CATALOG_ALIASES:
        start = 0
        while True:
            pos = compact.find(alias, start)
            if pos < 0:
                break
            end = pos + len(alias)
            # A shorter alias inside an already matched longer catalog name is the
            # same mention, not a second product.
            if not any(a <= pos and end <= b for a, b in consumed_spans):
                consumed_spans.append((pos, end))
                previous = positions.get(product.fund_code)
                if previous is None or pos < previous:
                    positions[product.fund_code] = pos
            start = pos + max(1, len(alias))

    if not positions:
        return ProductResolution("none")

    ordered = sorted(positions.items(), key=lambda item: (item[1], item[0]))
    products = tuple(FUND_BY_CODE[code] for code, _ in ordered)
    if len(products) > 1:
        return ProductResolution("ambiguous_product", products, explicit=True)

    product = products[0]
    requested_classes = {
        match.group(1).upper()
        for match in re.finditer(r"([A-Za-z])\s*(?:类|份额)", compact)
    }
    if requested_classes and product.share_class not in requested_classes:
        return ProductResolution(
            "ambiguous_share_class",
            products,
            explicit=True,
            share_mismatch=tuple(sorted(requested_classes)),
        )
    return ProductResolution("ok", products, explicit=True)


def _extract_fee_type(text: str) -> str | None:
    best: tuple[int, int, str] | None = None
    for order, term in enumerate(_FEE_TERMS):
        pos = text.find(term)
        if pos >= 0 and (best is None or pos < best[0]):
            best = (pos, order, term)
    return best[2] if best else None


def _extract_date_range(text: str) -> str | None:
    for needle, canonical in _DATE_PATTERNS:
        if needle in text:
            return canonical
    match = re.search(r"(20\d{2}年(?:\d{1,2}月)?(?:第[一二三四1-4]季度)?)", text)
    return match.group(1) if match else None


def _extract_risk(text: str) -> str | None:
    match = re.search(r"\bR([1-5])\b", text, flags=re.IGNORECASE)
    if match:
        return f"R{match.group(1)}"
    match = re.search(r"(?i)\br([1-5])\b", text)
    return match.group(1).upper() if match else None


def extract_non_product_slots(text: Any) -> dict[str, str]:
    value = unicodedata.normalize("NFKC", str(text or ""))
    slots: dict[str, str] = {}
    fee_type = _extract_fee_type(value)
    if fee_type:
        slots["fee_type"] = fee_type
    risk_level = _extract_risk(value)
    if risk_level:
        slots["risk_level"] = risk_level
    date_range = _extract_date_range(value)
    if date_range:
        slots["date_range"] = date_range
    return slots


def _has_product_aspect(text: str) -> bool:
    return any(term in text for term in _PRODUCT_ASPECT_TERMS)


def _comparison_text(text: Any) -> str:
    """Compact NFKC/casefolded text with attribute names masked from comparison terms."""
    return _compact(text).replace(_COMPARISON_TERM_MASK, "")


def _has_generic_comparison(value: str) -> bool:
    return any(term in value for term in _GENERIC_COMPARISON_TERMS) or bool(
        _COMPARISON_VS_RE.search(value)
    )


def has_comparison_semantics(text: Any) -> bool:
    """Return True when text explicitly asks to compare or distinguish items."""
    value = _comparison_text(text)
    if not value:
        return False
    if _has_generic_comparison(value):
        return True
    if _COMPARISON_MORE_RE.search(value):
        return True
    return any(term in value for term in _CHOICE_COMPARISON_TERMS)


def comparison_aspect_terms(text: Any) -> set[str]:
    """Objective product attributes mentioned in text (used for rewrite fidelity)."""
    value = _compact(text)
    return {term for term in _PRODUCT_ASPECT_TERMS if term in value}


def is_explicit_objective_comparison(text: Any) -> bool:
    """Detect an explicit comparison over objective product attributes (v2.4)."""
    value = _comparison_text(text)
    if not value:
        return False
    if _has_generic_comparison(value):
        return True
    has_choice = any(term in value for term in _CHOICE_COMPARISON_TERMS) or bool(
        _COMPARISON_MORE_RE.search(value)
    )
    if not has_choice:
        return False
    return any(term in _compact(text) for term in _COMPARISON_ASPECT_TERMS)


def _requested_share_classes(text: Any) -> set[str]:
    return {
        match.group(1).upper()
        for match in re.finditer(r"([A-Za-z])\s*(?:类|份额)", _compact(text))
    }


def _share_classes_supported(products: Iterable[FundProduct], text: Any) -> bool:
    requested = _requested_share_classes(text)
    if not requested:
        return True
    return all(product.share_class in requested for product in products)


def is_multi_product_comparison(text: Any) -> bool:
    """True for explicit >=2 catalog funds asking an objective comparison."""
    resolution = resolve_products(text)
    if not resolution.explicit or len(resolution.products) < 2:
        return False
    if not is_explicit_objective_comparison(text):
        return False
    return _share_classes_supported(resolution.products, text)


def _has_anaphora(text: str) -> bool:
    return any(term in text for term in _ANAPHORA_TERMS)


def _has_ownership_context(text: str) -> bool:
    return any(term in text for term in _OWNERSHIP_TERMS)


def _needs_date_detail(text: str, slots: dict) -> bool:
    return (
        any(term in text for term in _DEICTIC_DATE_TERMS)
        and _extract_date_range(text) is None
        and not str(slots.get("date_range") or "").strip()
    )


def _looks_like_unknown_named_fund(text: str) -> bool:
    """Keep legacy arbitrary-product calls on the old RAG/rewrite path.

    The shared catalog is authoritative for v2.0 slot resolution, but existing
    callers may still ask about products outside this demo catalog.  Those
    explicit names should not be turned into an unnecessary clarification.
    """
    if not any(term in text.lower() for term in ("基金", "混合", "债券", "etf", "股票", "货币")):
        return False
    generic_prefixes = (
        "基金",
        "公募基金",
        "基金产品",
        "这只基金",
        "那只基金",
        "这个基金",
        "该基金",
    )
    return not any(text.startswith(prefix) for prefix in generic_prefixes)


def _explicit_unknown_fund(text: str) -> bool:
    """Detect a named non-catalog fund even when an ownership phrase is present."""
    cleaned = str(text or "")
    for phrase in sorted(_OWNERSHIP_TERMS, key=len, reverse=True):
        cleaned = cleaned.replace(phrase, " ")
    for phrase in sorted(_PRODUCT_ASPECT_TERMS, key=len, reverse=True):
        cleaned = cleaned.replace(phrase, " ")
    cleaned = re.sub(r"[\s，,。.!！？?：:里的]+", " ", cleaned).strip()
    if not cleaned:
        return False
    return _looks_like_unknown_named_fund(cleaned)


def _weather_pending(kind: str, prompt: str, slots: dict, candidates: Iterable[str] = ()) -> dict:
    return {
        "kind": kind,
        "prompt": prompt,
        "slots": dict(slots),
        "candidates": [str(item) for item in candidates],
    }


def _field_candidates(items: Iterable[Any]) -> list[str]:
    result: list[str] = []
    for item in items:
        if isinstance(item, FundProduct):
            text = f"{item.short_name}（{item.fund_code}）"
        else:
            text = str(item)
        if text not in result:
            result.append(text)
    return result


@dataclass
class PreparedTurn:
    """Internal handoff from deterministic dialogue preparation to service flow."""

    original_question: str
    effective_question: str
    graph_question: str
    dialogue_state: dict[str, Any]
    selected_products: list[str]
    resolved_funds: list[FundProduct] = field(default_factory=list)
    queried_funds: list[dict[str, str]] = field(default_factory=list)
    emotion: str = "neutral"
    handoff_suggested: bool = False
    handoff_requested: bool = False
    shortcut: bool = False
    shortcut_state: dict[str, Any] = field(default_factory=dict)
    comparison: bool = False

    def shortcut_result_fields(self) -> dict[str, Any]:
        return {
            "dialogue_state": self.dialogue_state,
            "queried_funds": self.queried_funds if not self.shortcut_state.get("clarification") else [],
            "emotion": self.emotion,
            "handoff_suggested": self.handoff_suggested,
            "handoff_requested": self.handoff_requested,
        }


def _product_slots(product: FundProduct) -> dict[str, str]:
    return {
        "product_name": product.product_name,
        "fund_code": product.fund_code,
        "share_class": product.share_class,
        "product_type": product.product_type,
        "risk_level": product.risk_level,
    }


def _clarification_shortcut(
    kind: str,
    prompt: str,
    *,
    intent: str,
    answer_source: str,
) -> dict[str, Any]:
    return {
        "intent": intent,
        "rewritten_query": "",
        "answer": prompt,
        "refused": False,
        "refusal_type": None,
        "citations": [],
        "model": "rule",
        "answer_source": answer_source,
        "clarification": True,
        "pending_kind": kind,
    }


def _weather_clarification(resolution: dict, state: dict, question: str) -> PreparedTurn | None:
    status = resolution.get("status")
    if status != "clarify":
        return None
    reason = str(resolution.get("reason") or "")
    message = str(resolution.get("message") or "请问你想查询哪个城市或区的天气？")
    candidates = list(resolution.get("candidates") or [])
    non_product = extract_non_product_slots(question)
    slots = {**state["slots"], **non_product}
    if reason == "ambiguous_district":
        kind = "ambiguous_district"
        district = str(resolution.get("district") or "").strip()
        if district:
            slots["district"] = district
        slots.pop("city", None)
    elif reason == "ambiguous_city":
        kind = "ambiguous_city"
        slots.pop("city", None)
    else:
        kind = "missing_city"
        slots.pop("city", None)
        if reason != "province":
            slots.pop("district", None)

    state["slots"] = slots
    state["pending_clarification"] = _weather_pending(kind, message, slots, candidates)
    state["last_intent"] = "weather"
    state["updated_at"] = _now_iso()
    return PreparedTurn(
        original_question=question,
        effective_question=question,
        graph_question=question,
        dialogue_state=state,
        selected_products=list(state["last_selected_products"]),
        emotion="neutral",
        shortcut=True,
        shortcut_state=_clarification_shortcut(
            kind, message, intent="weather", answer_source="weather"
        ),
    )


def _recover_weather_pending(
    question: str,
    state: dict,
) -> tuple[bool, str, dict | None]:
    """Try to fill a pending city/district clarification from a short reply."""
    pending = state.get("pending_clarification")
    if not isinstance(pending, dict) or pending.get("kind") not in WEATHER_PENDING_KINDS:
        return False, question, None

    # A complete new weather question supersedes the old pending context; a
    # short clarification reply is combined with the previously named district.
    probe = question
    if precheck_intent(question) != "weather":
        district = str((pending.get("slots") or {}).get("district") or "").strip()
        if district and district not in question:
            probe = f"{question} {district}"
    try:
        from utils.weather_utils import resolve_location

        resolution = resolve_location(probe)
    except Exception:
        return False, question, None
    return True, probe, resolution


def prepare_turn(
    question: str,
    *,
    history: list[dict] | None = None,
    selected_products: list[str] | None = None,
    dialogue_state: dict | None = None,
) -> PreparedTurn:
    """Prepare one normalized question and update dialogue state without I/O."""
    state = normalize_dialogue_state(dialogue_state)
    selected = _valid_codes(selected_products)
    state["last_selected_products"] = selected
    state["last_question"] = question
    state["updated_at"] = _now_iso()

    emotion, suggested = detect_emotion(question)
    base = PreparedTurn(
        original_question=question,
        effective_question=question,
        graph_question=question,
        dialogue_state=state,
        selected_products=selected,
        emotion=emotion,
        handoff_suggested=suggested,
    )

    # Contract v2.0: keyword handoff is the absolute first semantic branch.
    if contains_handoff_keyword(question):
        state["last_intent"] = "handoff"
        state["pending_clarification"] = None
        state["updated_at"] = _now_iso()
        base.handoff_requested = True
        base.shortcut = True
        base.shortcut_state = {
            "intent": "handoff",
            "rewritten_query": question,
            "answer": HANDOFF_ANSWER,
            "refused": False,
            "refusal_type": None,
            "citations": [],
            "model": "rule",
            "answer_source": "handoff",
        }
        return base

    keyword_intent = precheck_intent(question)
    # Investment advice / return guarantees keep their existing highest-priority
    # refusal behavior.  Explicit catalog mentions may still be recorded as slots.
    if keyword_intent in ("investment_advice", "return_guarantee"):
        resolution = resolve_products(question)
        if resolution.kind == "ok":
            product = resolution.products[0]
            state["slots"].update(_product_slots(product))
            state["last_products"] = [_fund_record(product, with_share=True)]
            base.resolved_funds = [product]
        state["pending_clarification"] = None
        return base

    history_present = bool(history)

    # ----- weather clarification and recovery --------------------------------
    pending_weather_active = (
        isinstance(state.get("pending_clarification"), dict)
        and state["pending_clarification"].get("kind") in WEATHER_PENDING_KINDS
    )
    # A pending weather city must not hijack a later, explicit product follow-up.
    if keyword_intent == "weather" or (
        pending_weather_active
        and not _has_product_aspect(question)
        and not _has_ownership_context(question)
        and resolve_products(question).kind == "none"
    ):
        pending_weather = state.get("pending_clarification")
        if isinstance(pending_weather, dict) and pending_weather.get("kind") in WEATHER_PENDING_KINDS:
            recovered, probe, resolution = _recover_weather_pending(question, state)
            if recovered and isinstance(resolution, dict):
                if resolution.get("status") == "ok":
                    slots = {
                        **state["slots"],
                        **(pending_weather.get("slots") or {}),
                        **extract_non_product_slots(question),
                    }
                    city = str(resolution.get("city") or "").strip()
                    district = str(resolution.get("district") or "").strip()
                    if city:
                        slots["city"] = city
                    if district:
                        slots["district"] = district
                    elif pending_weather.get("kind") == "ambiguous_district":
                        slots.pop("district", None)
                    date_range = slots.get("date_range") or "今天"
                    state["slots"] = slots
                    state["pending_clarification"] = None
                    area = " ".join(part for part in (city, district) if part)
                    state["last_intent"] = "weather"
                    effective = f"{area} {date_range} 天气怎么样？".strip()
                    base.effective_question = effective
                    base.graph_question = effective
                    return base

                clarification = _weather_clarification(resolution, state, probe)
                if clarification is not None:
                    clarification.emotion = emotion
                    clarification.handoff_suggested = suggested and not isinstance(
                        state.get("pending_clarification"), dict
                    )
                    clarification.shortcut_state["rewritten_query"] = question
                    return clarification

        # Fresh weather question (or a pending weather reply that could not be
        # resolved by the local mapping): let the shared weather node retain its
        # existing not-found/range behavior.
        try:
            from utils.weather_utils import resolve_location

            resolution = resolve_location(question)
        except Exception:
            resolution = {"status": "ok"}
        clarification = _weather_clarification(resolution, state, question)
        if clarification is not None:
            clarification.emotion = emotion
            clarification.handoff_suggested = suggested
            clarification.shortcut_state["rewritten_query"] = question
            return clarification
        if resolution.get("status") == "ok":
            slots = {**state["slots"], **extract_non_product_slots(question)}
            city = str(resolution.get("city") or "").strip()
            district = str(resolution.get("district") or "").strip()
            if city:
                slots["city"] = city
            if district:
                slots["district"] = district
            state["slots"] = slots
            state["pending_clarification"] = None
            state["last_intent"] = "weather"
        return base

    # ----- product clarification recovery ------------------------------------
    pending = state.get("pending_clarification")
    pending_product_slots: dict[str, str] = {}
    recovering_product = False
    if isinstance(pending, dict) and pending.get("kind") in PRODUCT_PENDING_KINDS:
        recovering_product = True
        pending_product_slots = dict(pending.get("slots") or {})

    resolution = resolve_products(question)
    # A short share-class answer completes an ambiguous share clarification.
    if (
        recovering_product
        and isinstance(pending, dict)
        and pending.get("kind") == "ambiguous_share_class"
        and resolution.kind == "none"
    ):
        share_reply = question.strip()
        share_reply = re.sub(r"(?:类|份额)$", "", share_reply, flags=re.IGNORECASE).strip()
        candidate_code_match = re.search(r"\d{6}", question)
        candidate_codes = _valid_codes(
            [candidate_code_match.group(0)] if candidate_code_match else []
        )
        for code in candidate_codes:
            product = FUND_BY_CODE[code]
            if share_reply.upper() == product.share_class.upper():
                resolution = ProductResolution("ok", (product,), explicit=True)
                break
        if resolution.kind == "none" and share_reply:
            candidates = [code for code in _valid_codes(re.findall(r"\d{6}", question)) if code]
            if not candidates and len(state.get("last_products") or []) == 1:
                candidates = [state["last_products"][0].get("fund_code", "")]
            for code in _valid_codes(candidates):
                product = FUND_BY_CODE[code]
                if share_reply.upper() == product.share_class.upper():
                    resolution = ProductResolution("ok", (product,), explicit=True)
                    break
        share_probe = re.sub(r"[？?。.!！\s]+", "", question)
        if resolution.kind == "none" and re.fullmatch(
            r"[A-Za-z](?:类|份额)?", share_probe, flags=re.IGNORECASE
        ):
            prompt = str(pending.get("prompt") or "请确认您要查询的基金份额。")
            state["updated_at"] = _now_iso()
            base.shortcut = True
            base.shortcut_state = _clarification_shortcut(
                "ambiguous_share_class",
                prompt,
                intent="product_qa",
                answer_source="kb",
            )
            base.shortcut_state["rewritten_query"] = question
            return base

    explicit_product = resolution.kind in ("ok", "ambiguous_product", "ambiguous_share_class")
    ownership_context = _has_ownership_context(question)
    product_aspect = _has_product_aspect(question)
    anaphora = _has_anaphora(question)
    inherited_product = False

    if resolution.kind == "ambiguous_product":
        # Contract v2.4: explicit >=2 catalog funds with objective comparison
        # semantics answer normally through the multi-product RAG path instead of
        # asking which single product the user means.  Subjective/objective
        # ambiguity, missing products, multi-select holdings without comparison
        # and share-class ambiguities keep the existing clarification behavior.
        if (
            resolution.explicit
            and len(resolution.products) >= 2
            and is_explicit_objective_comparison(question)
            and _share_classes_supported(resolution.products, question)
        ):
            for key in (*PRODUCT_SLOT_FIELDS, "fee_type"):
                state["slots"].pop(key, None)
            state["slots"].update(extract_non_product_slots(question))
            state["pending_clarification"] = None
            state["last_products"] = [
                _fund_record(product, with_share=True)
                for product in resolution.products
            ]
            state["last_intent"] = "product_qa"
            state["updated_at"] = _now_iso()
            base.resolved_funds = list(resolution.products)
            base.queried_funds = [
                _fund_record(product) for product in resolution.products
            ]
            base.graph_question = question
            base.effective_question = question
            base.comparison = True
            return base

        aspect_slots = {
            **state["slots"],
            **pending_product_slots,
            **extract_non_product_slots(question),
        }
        candidates = _field_candidates(resolution.products)
        prompt = "您提到了多只基金，请问本次想查询哪一只？可选：" + "、".join(candidates) + "。"
        state["pending_clarification"] = {
            "kind": "ambiguous_product",
            "prompt": prompt,
            "slots": aspect_slots,
            "candidates": candidates,
        }
        state["last_intent"] = "product_qa"
        state["updated_at"] = _now_iso()
        base.resolved_funds = []
        base.shortcut = True
        base.shortcut_state = _clarification_shortcut(
            "ambiguous_product", prompt, intent="product_qa", answer_source="kb"
        )
        base.shortcut_state["rewritten_query"] = question
        return base

    if resolution.kind == "ambiguous_share_class":
        product = resolution.products[0]
        prompt = (
            f"目前产品目录中「{product.short_name}」为{product.share_class}类份额，"
            "请确认您要查询的基金份额。"
        )
        aspect_slots = {
            **state["slots"],
            **pending_product_slots,
            **extract_non_product_slots(question),
            **_product_slots(product),
        }
        state["slots"] = aspect_slots
        candidates = _field_candidates(resolution.products)
        state["pending_clarification"] = {
            "kind": "ambiguous_share_class",
            "prompt": prompt,
            "slots": aspect_slots,
            "candidates": candidates,
        }
        state["last_products"] = [_fund_record(product, with_share=True)]
        state["last_intent"] = "product_qa"
        base.shortcut = True
        base.shortcut_state = _clarification_shortcut(
            "ambiguous_share_class", prompt, intent="product_qa", answer_source="kb"
        )
        base.shortcut_state["rewritten_query"] = question
        return base

    # A deictic date ("那天/当天") is the key missing detail when the product is
    # already known.  Ask only that one date question and keep the original
    # product/aspect context in pending_clarification.
    known_context_product = (
        resolution.products[0]
        if resolution.kind == "ok"
        else (
            FUND_BY_CODE[state["last_products"][0]["fund_code"]]
            if len(state.get("last_products") or []) == 1
            and state["last_products"][0].get("fund_code") in FUND_BY_CODE
            else None
        )
    )
    if known_context_product is not None and _needs_date_detail(question, state["slots"]):
        prompt = "请问您指的是哪一天？"
        detail_slots = {
            **state["slots"],
            **pending_product_slots,
            **extract_non_product_slots(question),
            **_product_slots(known_context_product),
        }
        state["slots"] = detail_slots
        state["last_products"] = [_fund_record(known_context_product, with_share=True)]
        state["pending_clarification"] = {
            "kind": "missing_detail",
            "prompt": prompt,
            "slots": detail_slots,
            "candidates": ["date_range"],
        }
        state["last_intent"] = "product_qa"
        base.shortcut = True
        base.shortcut_state = _clarification_shortcut(
            "missing_detail", prompt, intent="product_qa", answer_source="kb"
        )
        base.shortcut_state["rewritten_query"] = question
        return base

    selected_funds: tuple[FundProduct, ...] = ()
    explicit_unknown = resolution.kind == "none" and _explicit_unknown_fund(question)
    if resolution.kind == "none" and ownership_context and not explicit_unknown:
        if len(selected) == 1:
            selected_funds = (FUND_BY_CODE[selected[0]],)
        elif len(selected) > 1:
            products = tuple(FUND_BY_CODE[code] for code in selected)
            candidates = _field_candidates(products)
            prompt = "您当前选择了多只持仓基金，请问本次想查询哪一只？可选：" + "、".join(candidates) + "。"
            aspects = {
                **state["slots"],
                **extract_non_product_slots(question),
            }
            state["pending_clarification"] = {
                "kind": "ambiguous_product",
                "prompt": prompt,
                "slots": aspects,
                "candidates": candidates,
            }
            state["last_intent"] = "product_qa"
            base.shortcut = True
            base.shortcut_state = _clarification_shortcut(
                "ambiguous_product", prompt, intent="product_qa", answer_source="kb"
            )
            base.shortcut_state["rewritten_query"] = question
            return base
        elif len(selected) == 0 and (product_aspect or ownership_context):
            prompt = "请问您想查询哪一只基金？请提供基金名称或 6 位基金代码。"
            slots = {**state["slots"], **extract_non_product_slots(question)}
            state["pending_clarification"] = {
                "kind": "missing_product",
                "prompt": prompt,
                "slots": slots,
                "candidates": [],
            }
            state["last_intent"] = "product_qa"
            base.shortcut = True
            base.shortcut_state = _clarification_shortcut(
                "missing_product", prompt, intent="product_qa", answer_source="kb"
            )
            base.shortcut_state["rewritten_query"] = question
            return base

    chosen_product: FundProduct | None = None
    if resolution.kind == "ok":
        chosen_product = resolution.products[0]
    elif selected_funds:
        chosen_product = selected_funds[0]
    elif (
        recovering_product
        and isinstance(pending, dict)
        and pending.get("kind") == "missing_detail"
        and extract_non_product_slots(question).get("date_range")
        and len(state.get("last_products") or []) == 1
    ):
        code = str(state["last_products"][0].get("fund_code") or "")
        if code in FUND_BY_CODE:
            chosen_product = FUND_BY_CODE[code]
            inherited_product = True
    elif recovering_product and resolution.kind == "none":
        # A bare follow-up during an active clarification still targets the same
        # pending candidates; other unrelated turns abandon the old clarification.
        if (
            product_aspect
            or _compact(question) in {"呢", "这个呢", "继续"}
        ) and not (
            isinstance(pending, dict)
            and pending.get("kind") == "missing_detail"
            and extract_non_product_slots(question).get("date_range")
        ):
            candidates = _field_candidates(
                FUND_BY_CODE[code]
                for code in _valid_codes(
                    [re.search(r"\d{6}", candidate).group(0) for candidate in (pending or {}).get("candidates", []) if re.search(r"\d{6}", candidate)]
                )
            )
            prompt = str((pending or {}).get("prompt") or "请问您想查询哪一只基金？")
            state["pending_clarification"] = {
                **(pending or {}),
                "slots": {
                    **(pending or {}).get("slots", {}),
                    **extract_non_product_slots(question),
                },
                "candidates": candidates,
            }
            base.shortcut = True
            base.shortcut_state = _clarification_shortcut(
                str((pending or {}).get("kind") or "missing_product"),
                prompt,
                intent="product_qa",
                answer_source="kb",
            )
            base.shortcut_state["rewritten_query"] = question
            return base
        state["pending_clarification"] = None

    if chosen_product is None and not explicit_product:
        if ownership_context and selected and not explicit_unknown:
            chosen_product = FUND_BY_CODE[selected[0]]
        elif (anaphora or product_aspect) and state.get("last_products"):
            codes = _valid_codes(
                [item.get("fund_code") for item in state["last_products"] if isinstance(item, dict)]
            )
            if len(codes) == 1:
                chosen_product = FUND_BY_CODE[codes[0]]
                inherited_product = True
            elif len(codes) > 1:
                candidates = _field_candidates(FUND_BY_CODE[c] for c in codes)
                prompt = "您在上文提到了多只基金，请问这次想查询哪一只？"
                state["pending_clarification"] = {
                    "kind": "ambiguous_product",
                    "prompt": prompt,
                    "slots": extract_non_product_slots(question),
                    "candidates": candidates,
                }
                base.shortcut = True
                base.shortcut_state = _clarification_shortcut(
                    "ambiguous_product", prompt, intent="product_qa", answer_source="kb"
                )
                return base
        elif product_aspect and not history_present and not _looks_like_unknown_named_fund(question):
            prompt = "请问您想查询哪一只基金？请提供基金名称或 6 位基金代码。"
            state["pending_clarification"] = {
                "kind": "missing_product",
                "prompt": prompt,
                "slots": {**state["slots"], **extract_non_product_slots(question)},
                "candidates": [],
            }
            state["last_intent"] = "product_qa"
            base.shortcut = True
            base.shortcut_state = _clarification_shortcut(
                "missing_product", prompt, intent="product_qa", answer_source="kb"
            )
            base.shortcut_state["rewritten_query"] = question
            return base

    if chosen_product is not None:
        previous_code = str(state["slots"].get("fund_code") or "")
        if explicit_product and previous_code and previous_code != chosen_product.fund_code:
            for key in PRODUCT_SLOT_FIELDS:
                state["slots"].pop(key, None)
        state["slots"].update(_product_slots(chosen_product))
        state["slots"].update(pending_product_slots)
        state["slots"].update(extract_non_product_slots(question))
        # The catalog is authoritative for the selected product's metadata.
        state["slots"].update(
            {
                "product_name": chosen_product.product_name,
                "fund_code": chosen_product.fund_code,
                "share_class": chosen_product.share_class,
                "product_type": chosen_product.product_type,
                "risk_level": _extract_risk(question) or chosen_product.risk_level,
            }
        )
        state["pending_clarification"] = None
        state["last_products"] = [_fund_record(chosen_product, with_share=True)]
        state["last_intent"] = "product_qa"
        base.resolved_funds = [chosen_product]
        base.queried_funds = [_fund_record(chosen_product)]

        if inherited_product or recovering_product:
            inherited_aspect = (
                pending_product_slots.get("fee_type")
                or state["slots"].get("fee_type")
                or pending_product_slots.get("date_range")
                or ""
            )
            parts = [chosen_product.product_name, question]
            if inherited_aspect and inherited_aspect not in question:
                parts.append(inherited_aspect)
            effective = " ".join(part for part in parts if part).strip()
            base.effective_question = effective
            # Ordinary follow-ups keep the literal latest question as graph
            # input; the rewrite node combines history/slots. Pending recovery
            # must carry the restored task because a bare answer such as a
            # product name or city is not independently classifiable.
            base.graph_question = effective if recovering_product else question

    state["updated_at"] = _now_iso()
    return base


def finalize_turn(
    prepared: PreparedTurn,
    *,
    intent: str,
    refused: bool,
    refusal_type: str | None,
    normalized_question: str | None = None,
    intent_slots: dict[str, Any] | None = None,
    intent_emotion: str | None = None,
    intent_confidence: float | None = None,
) -> dict[str, Any]:
    """Attach v2.0 result fields after the normal graph has finished."""
    if prepared.shortcut:
        return prepared.shortcut_result_fields()

    state = prepared.dialogue_state
    safe_intent_slots = intent_slots if isinstance(intent_slots, dict) else {}
    comparison_turn = bool(prepared.comparison) and len(prepared.resolved_funds) >= 2
    state["slots"] = merge_intent_slots(
        state.get("slots"),
        safe_intent_slots,
        raw_question=prepared.original_question,
        normalized_question=normalized_question or prepared.graph_question,
    )
    if comparison_turn:
        # Contract v2.4: an explicit multi-product comparison is never collapsed
        # to one product's slots/last_products, even if the intent LLM returns a
        # single product slot.
        for key in PRODUCT_SLOT_FIELDS:
            state["slots"].pop(key, None)
        state["last_products"] = [
            _fund_record(product, with_share=True)
            for product in prepared.resolved_funds
        ]
    else:
        resolved = resolve_products(normalized_question or prepared.graph_question)
        if resolved.kind == "ok":
            product = resolved.products[0]
            state["slots"].update(_product_slots(product))
            if safe_intent_slots.get("risk_level") in RISK_LEVELS:
                state["slots"]["risk_level"] = str(safe_intent_slots["risk_level"])
            state["last_products"] = [_fund_record(product, with_share=True)]
    state["last_intent"] = intent
    state["updated_at"] = _now_iso()

    resolved_codes: list[str] = [item.fund_code for item in prepared.resolved_funds]
    state_code = str(state["slots"].get("fund_code") or "")
    if state_code in FUND_BY_CODE and state_code not in resolved_codes:
        resolved_codes.append(state_code)
    if intent == "product_qa" and not refused:
        queried = [_fund_record(FUND_BY_CODE[code]) for code in resolved_codes]
    elif intent == "product_qa" and refusal_type == "no_evidence":
        queried = [_fund_record(FUND_BY_CODE[code]) for code in resolved_codes]
    else:
        queried = []

    emotion = prepared.emotion
    if emotion == "neutral" and intent_emotion in (
        "neutral",
        "positive",
        "negative",
        "angry",
        "distress",
    ):
        emotion = str(intent_emotion)
    suggested = bool(prepared.handoff_suggested or emotion in ("angry", "distress"))
    if refusal_type == "no_evidence":
        suggested = False
    return {
        "dialogue_state": state,
        "queried_funds": queried,
        "emotion": emotion,
        "handoff_suggested": suggested,
        "handoff_requested": prepared.handoff_requested,
        "intent_confidence": (
            max(0.0, min(1.0, float(intent_confidence)))
            if isinstance(intent_confidence, (int, float))
            else None
        ),
    }


def merge_intent_slots(
    existing: Any,
    intent_slots: Any,
    *,
    raw_question: str,
    normalized_question: str,
) -> dict[str, str]:
    """Validate intent-node slots and enrich them from raw + normalized text."""
    slots: dict[str, str] = {}
    if isinstance(existing, dict):
        for key in SLOT_FIELDS:
            raw = existing.get(key)
            if raw is not None and str(raw).strip():
                slots[key] = str(raw).strip()

    supplied: dict[str, str] = {}
    if isinstance(intent_slots, dict):
        for key in SLOT_FIELDS:
            raw = intent_slots.get(key)
            if raw is not None and str(raw).strip():
                supplied[key] = str(raw).strip()

    # Product mentions in the model-normalized text are authoritative and use
    # the shared catalog for names/share class/product type/risk.  Explicit
    # multi-product comparisons (v2.4) must never be reduced to one product's
    # slots by an intent LLM single-product guess.
    comparison_turn = is_multi_product_comparison(
        normalized_question
    ) or is_multi_product_comparison(raw_question)
    if comparison_turn:
        for key in PRODUCT_SLOT_FIELDS:
            slots.pop(key, None)

    resolution = resolve_products(normalized_question)
    if resolution.kind != "ok":
        resolution = resolve_products(raw_question)
    if resolution.kind == "ok" and not comparison_turn:
        slots.update(_product_slots(resolution.products[0]))

    normalized_product_name = supplied.get("product_name")
    if normalized_product_name and not comparison_turn:
        product_resolution = resolve_products(normalized_product_name)
        if product_resolution.kind == "ok":
            slots.update(_product_slots(product_resolution.products[0]))
        else:
            slots["product_name"] = normalized_product_name
    code = supplied.get("fund_code", "")
    if code in FUND_BY_CODE:
        if not comparison_turn:
            slots.update(_product_slots(FUND_BY_CODE[code]))
    elif code:
        supplied.pop("fund_code", None)

    for key in ("share_class", "fee_type", "product_type", "risk_level", "date_range", "city", "district"):
        if comparison_turn and key in PRODUCT_SLOT_FIELDS:
            continue
        value = supplied.get(key)
        if not value:
            continue
        if key == "product_type" and value not in PRODUCT_TYPES:
            continue
        if key == "risk_level" and value not in RISK_LEVELS:
            continue
        slots[key] = value
    try:
        from utils.weather_utils import resolve_location

        location = resolve_location(normalized_question)
        if location.get("status") == "ok":
            if location.get("city"):
                slots["city"] = str(location["city"])
            if location.get("district"):
                slots["district"] = str(location["district"])
    except Exception:  # noqa: BLE001 - slot enrichment must not block answers
        pass
    return slots


__all__ = [
    "DEFAULT_HANDOFF_KEYWORD",
    "DIALOGUE_STATE_VERSION",
    "HANDOFF_ANSWER",
    "PENDING_KINDS",
    "PRODUCT_PENDING_KINDS",
    "SLOT_FIELDS",
    "WEATHER_PENDING_KINDS",
    "PreparedTurn",
    "ProductResolution",
    "comparison_aspect_terms",
    "contains_handoff_keyword",
    "detect_emotion",
    "empty_dialogue_state",
    "extract_non_product_slots",
    "finalize_turn",
    "handoff_keyword",
    "has_comparison_semantics",
    "is_explicit_objective_comparison",
    "is_multi_product_comparison",
    "merge_intent_slots",
    "normalize_dialogue_state",
    "prepare_turn",
    "resolve_products",
]
