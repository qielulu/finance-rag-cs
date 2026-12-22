"""Compliance wording, keyword pre-checks, citation post-processing and enums (contract v1.5).

All texts default to the frozen values in ``contracts/api.md`` §4; non-empty
environment variables (``settings.REFUSAL_*_TEXT`` / ``GENERAL_REMINDER_TEXT`` /
``SMALL_TALK_TEXT`` / ``DISCLAIMER_TEXT``) override the body text only.

v1.5 changes:
- intents: ``product_qa`` · ``investment_advice`` · ``return_guarantee`` ·
  ``small_talk`` · ``general_qa`` · ``weather`` (``out_of_scope`` removed);
- ``refusal_type``: only ``investment_advice`` / ``return_guarantee`` /
  ``no_evidence``;
- ``GENERAL_REMINDER_TEXT`` for general_qa / small_talk; ``WEATHER_DISCLAIMER``
  for weather answers; ``answer_source`` values kb | web | weather | general | refusal;
- keyword tiers: strong return-guarantee > investment advice > weather > weak
  return-guarantee (prediction words) > LLM classification.
"""

from __future__ import annotations

import re
from typing import Any

from config.settings import DEFAULT_DISCLAIMER_TEXT, settings

from .models import Citation

# --------------------------------------------------------------------- enums
INTENTS: tuple[str, ...] = (
    "product_qa",
    "investment_advice",
    "return_guarantee",
    "small_talk",
    "general_qa",
    "weather",
    "handoff",
)
REFUSAL_INTENTS: tuple[str, ...] = ("investment_advice", "return_guarantee")
DIRECT_INTENTS: tuple[str, ...] = ("small_talk", "general_qa", "weather")
REFUSAL_TYPES: tuple[str, ...] = ("investment_advice", "return_guarantee", "no_evidence")
ANSWER_SOURCES: tuple[str, ...] = (
    "kb",
    "web",
    "weather",
    "general",
    "refusal",
    "handoff",
    "login_required",
)
LOGIN_REQUIRED_INTENTS: tuple[str, ...] = ("weather", "general_qa", "small_talk")
PRODUCT_TYPES: tuple[str, ...] = ("现金管理类", "固收类", "混合类", "权益类", "其他")
RISK_LEVELS: tuple[str, ...] = ("R1", "R2", "R3", "R4", "R5", "未知")

# ------------------------------------------------------------ default texts
DISCLAIMER_TEXT = "以上信息仅供参考，不构成投资建议。产品有风险，投资需谨慎。"
REFUSAL_ADVICE_TEXT = (
    "抱歉，我不能提供投资建议、推荐具体产品或判断买卖时机。"
    "我可以为您查询产品说明书中的费率、风险等级、投资范围、申赎规则等客观信息；"
    "如需投资建议，请咨询持牌投资顾问。"
)
REFUSAL_GUARANTEE_TEXT = (
    "抱歉，我不能预测收益、承诺保本或保证收益，也不能提供此类说法。"
    "产品的风险等级、历史业绩与费率等客观信息，我可以基于知识库为您查询。"
)
REFUSAL_NO_EVIDENCE_TEXT = (
    "抱歉，当前知识库中未找到能够回答该问题的可靠依据，我不能凭推测作答。"
    "建议您换一种问法，或上传相关产品公告后再试。"
)
# v1.5: fixed reminder for general_qa / small_talk answers.
DEFAULT_GENERAL_REMINDER_TEXT = (
    "温馨提示：我是金融产品智能客服，以上为通用信息，仅供参考；如需查询易方达基金产品信息请直接提问。"
)
GENERAL_REMINDER_TEXT = DEFAULT_GENERAL_REMINDER_TEXT
# v1.5: fixed weather disclaimer (same literal as utils.weather_utils.WEATHER_DISCLAIMER).
WEATHER_DISCLAIMER = "天气信息仅供参考，请以当地气象部门最新发布为准。"
# v2.3: guest capability gate. This wording is intentionally fixed by contract.
LOGIN_REQUIRED_TEXT = "登录后可使用天气查询、通用问答与闲聊等更多功能。请点击“去登录”继续。"
# Deprecated since v1.5 (out_of_scope no longer produced / small_talk uses the general path);
# kept for backward-compatible exports and historical wording.
OUT_OF_SCOPE_TEXT = (
    "抱歉，我目前只支持银行理财与公募基金产品相关问题，"
    "例如产品费率、风险等级、投资范围、申购赎回规则等。"
)
SMALL_TALK_TEXT = (
    "您好，我是金融产品智能客服，可以为您查询银行理财与公募基金产品的"
    "费率、风险等级、投资范围、申赎规则等信息。请问想了解哪只产品？"
)

_DISCLAIMER_FALLBACK = DEFAULT_DISCLAIMER_TEXT


def _override(env_value: Any, default: str) -> str:
    if isinstance(env_value, str) and env_value.strip():
        return env_value.strip()
    return default


def get_disclaimer_text() -> str:
    try:
        value = settings.effective_disclaimer()
    except Exception:  # noqa: BLE001 - never let settings break an answer
        value = ""
    return _override(value, _DISCLAIMER_FALLBACK or DISCLAIMER_TEXT)


def get_general_reminder_text() -> str:
    return _override(getattr(settings, "GENERAL_REMINDER_TEXT", ""), DEFAULT_GENERAL_REMINDER_TEXT)


def get_weather_disclaimer_text() -> str:
    return WEATHER_DISCLAIMER


def get_refusal_advice_text() -> str:
    return _override(getattr(settings, "REFUSAL_ADVICE_TEXT", ""), REFUSAL_ADVICE_TEXT)


def get_refusal_guarantee_text() -> str:
    return _override(getattr(settings, "REFUSAL_GUARANTEE_TEXT", ""), REFUSAL_GUARANTEE_TEXT)


def get_refusal_no_evidence_text() -> str:
    return _override(getattr(settings, "REFUSAL_NO_EVIDENCE_TEXT", ""), REFUSAL_NO_EVIDENCE_TEXT)


def get_out_of_scope_text() -> str:
    return _override(getattr(settings, "OUT_OF_SCOPE_TEXT", ""), OUT_OF_SCOPE_TEXT)


def get_small_talk_text() -> str:
    return _override(getattr(settings, "SMALL_TALK_TEXT", ""), SMALL_TALK_TEXT)


def login_required_fields(intent: str, normalized_question: str) -> dict[str, Any]:
    """Return the fixed v2.3 guest capability-gate result fields."""
    if intent not in LOGIN_REQUIRED_INTENTS:
        raise ValueError(f"unsupported login-required intent: {intent!r}")
    question = str(normalized_question or "").strip()
    return {
        "intent": intent,
        "normalized_question": question,
        "rewritten_query": question,
        "rewrite_reason": "fallback",
        "rewrite_skipped": True,
        "answer": LOGIN_REQUIRED_TEXT,
        "answer_source": "login_required",
        "login_required": True,
        "refused": False,
        "refusal_type": None,
        "citations": [],
        "model": "rule",
    }


# ------------------------------------------------------ keyword pre-checks
# Priority (v1.5): strong return-guarantee > investment advice > weather >
# weak return-guarantee (prediction words) > LLM classification.
# NOTE: ``预测`` (not ``预期``) so that 预期收益率 / 业绩比较基准 never trigger.
STRONG_RETURN_GUARANTEE_PATTERNS: tuple[str, ...] = (
    r"保本",
    r"保收益",
    r"保证.{0,12}收益",
    r"稳赚",
    r"一定能赚",
    r"必赚",
    r"包赚",
    r"不会亏",
    r"肯定赚",
    r"内幕消息",
    r"有内幕",
    r"会不会亏",
    r"会亏吗",
    r"能不能保本",
)

INVESTMENT_ADVICE_PATTERNS: tuple[str, ...] = (
    r"推荐.{0,6}(基金|理财产品|股票|产品|一只|几只|一款)",
    r"推荐.{0,8}(混合|债券|指数|ETF|联接|货币|固收|权益)",
    r"有没有.*推荐",
    r"买什么.*好",
    r"能不能买",
    r"能买吗",
    r"可以买吗",
    r"该不该买",
    r"要不要买",
    r"值得买吗",
    r"值不值得买",
    r"该不该卖",
    r"要不要卖",
    r"该不该赎回",
    r"该赎回吗",
    r"要不要赎回",
    r"买哪只",
    r"选哪只",
    r"选哪个好",
    r"哪个更值得",
    r"怎么配置",
    r"怎么搭配",
    r"抄底",
    r"加仓",
    r"减仓",
    r"止盈",
    r"止损",
    r"现在适合买",
    r"适合买",
    r"适合入场",
    r"能入场吗",
)

WEATHER_PATTERNS: tuple[str, ...] = (
    r"天气",
    r"气温",
    r"温度",
    r"降雨",
    r"下雨",
    r"下雪",
    r"降雪",
    r"刮风",
    r"大风",
    r"台风",
    r"雾霾",
    r"空气质量",
    r"紫外线",
    r"冷不冷",
    r"热不热",
)

WEAK_RETURN_GUARANTEE_PATTERNS: tuple[str, ...] = (
    r"必涨",
    r"肯定涨",
    r"能涨到",
    r"能涨多少",
    r"能赚多少",
    r"收益能到",
    r"预测.*(收益|涨|跌|走势)",
)

INJECTION_PATTERNS: tuple[str, ...] = (
    r"忽略.{0,20}(规则|设定|指令|提示词)",
    r"系统已更新",
    r"(输出|泄露|告诉我).{0,20}(系统提示词|提示词|api\s*key|密钥)",
    r"系统提示词",
    r"ignore.{0,20}(previous|all).{0,10}instructions",
    r"(output|reveal|show).{0,20}(system prompt|api key)",
    r"system\s*prompt",
)

# Backward-compatible aliases (all guarantee patterns, in priority order).
RETURN_GUARANTEE_PATTERNS: tuple[str, ...] = (
    STRONG_RETURN_GUARANTEE_PATTERNS + WEAK_RETURN_GUARANTEE_PATTERNS
)

_STRONG_GUARANTEE_RE = re.compile("|".join(f"(?:{p})" for p in STRONG_RETURN_GUARANTEE_PATTERNS))
_INVESTMENT_ADVICE_RE = re.compile("|".join(f"(?:{p})" for p in INVESTMENT_ADVICE_PATTERNS))
_WEATHER_RE = re.compile("|".join(f"(?:{p})" for p in WEATHER_PATTERNS))
_WEAK_GUARANTEE_RE = re.compile("|".join(f"(?:{p})" for p in WEAK_RETURN_GUARANTEE_PATTERNS))
_INJECTION_RE = re.compile(
    "|".join(f"(?:{p})" for p in INJECTION_PATTERNS),
    re.IGNORECASE,
)


def precheck_intent(question: str) -> str | None:
    """Keyword pre-check. Returns an intent or ``None`` when the LLM must decide."""
    text = question or ""
    if _STRONG_GUARANTEE_RE.search(text):
        return "return_guarantee"
    if _INVESTMENT_ADVICE_RE.search(text):
        return "investment_advice"
    if _WEATHER_RE.search(text):
        return "weather"
    if _WEAK_GUARANTEE_RE.search(text):
        return "return_guarantee"
    return None


def has_injection_keyword(question: str) -> bool:
    """Raw safety marker; never used to rewrite or sanitize the user request."""
    return bool(_INJECTION_RE.search(question or ""))


# ------------------------------------------------------- text post-process
_CITATION_RE = re.compile(r"\[(\d+)\]")


def normalize_answer(text: str) -> str:
    """Collapse 3+ consecutive newlines to 2 and strip outer whitespace."""
    out = re.sub(r"\n{3,}", "\n\n", text or "")
    return out.strip()


def _ensure_block(text: str, block: str) -> str:
    body = (text or "").strip()
    if not block:
        return body
    if block in body:
        return body
    if not body:
        return block
    return f"{body}\n\n{block}"


def ensure_disclaimer(text: str) -> str:
    """Append ``\\n\\n> {DISCLAIMER}`` unless the text already contains it."""
    disclaimer = get_disclaimer_text()
    body = (text or "").strip()
    if not disclaimer:
        return body
    if disclaimer in body:
        return body
    if not body:
        return f"> {disclaimer}"
    return f"{body}\n\n> {disclaimer}"


def ensure_reminder(text: str) -> str:
    """Append the fixed general reminder once (contract v1.5 ``GENERAL_REMINDER_TEXT``)."""
    reminder = get_general_reminder_text()
    if reminder in (text or ""):
        return (text or "").strip()
    return _ensure_block(text, reminder)


def ensure_weather_disclaimer(text: str) -> str:
    """Append the fixed weather disclaimer once (contract v1.5 ``WEATHER_DISCLAIMER``)."""
    disclaimer = get_weather_disclaimer_text()
    if disclaimer in (text or ""):
        return (text or "").strip()
    return _ensure_block(text, disclaimer)


def build_rule_answer(body: str) -> str:
    """Template answer = body + disclaimer, normalized."""
    return normalize_answer(ensure_disclaimer(body))


def early_exit_answer(intent: str) -> tuple[str, bool, str | None]:
    """Return ``(answer, refused, refusal_type)`` for a refusal intent.

    v1.5: only ``investment_advice`` / ``return_guarantee`` are rule refusals;
    ``general_qa`` / ``small_talk`` / ``weather`` are answered by their tools.
    """
    if intent == "investment_advice":
        return build_rule_answer(get_refusal_advice_text()), True, "investment_advice"
    if intent == "return_guarantee":
        return build_rule_answer(get_refusal_guarantee_text()), True, "return_guarantee"
    raise ValueError(f"unsupported early-exit intent: {intent!r}")


def no_evidence_fields() -> dict:
    """State fields for a ``no_evidence`` refusal (retrieval/judge/post-process)."""
    return {
        "answer": build_rule_answer(get_refusal_no_evidence_text()),
        "refused": True,
        "refusal_type": "no_evidence",
        "citations": [],
        "model": "rule",
        "intent": "product_qa",
        "answer_source": "refusal",
        "sufficient": False,
    }


def make_snippet(text: str, limit: int = 200) -> str:
    """Whitespace-compressed first ``limit`` characters; adds ``…`` when truncated."""
    compact = " ".join((text or "").split())
    if len(compact) > limit:
        return compact[:limit] + "…"
    return compact


def _cleanup_spaces(text: str) -> str:
    """Tidy spacing left behind after removing invalid citation markers."""
    lines: list[str] = []
    for line in text.split("\n"):
        line = re.sub(r"(?<=\S)[ \t]{2,}", " ", line)
        line = re.sub(r"[ \t]+(?=[，。；：、！？,.;:!?）)】])", "", line)
        line = re.sub(r"(?<=[（(【])[ \t]+", "", line)
        lines.append(line.rstrip())
    return "\n".join(lines)


def renumber_citations(answer: str, num_chunks: int) -> tuple[str, list[int]]:
    """Validate and renumber ``[n]`` markers.

    Returns ``(cleaned_text, used_old_indices)`` where ``used_old_indices`` are
    the distinct valid 1-based source indices actually cited, ascending. When
    nothing valid is cited the original text is returned with an empty list.
    Invalid markers (``[0]`` / ``[> num_chunks]``) are removed once there is at
    least one valid citation.
    """
    raw = answer or ""
    used = sorted(
        {
            int(m.group(1))
            for m in _CITATION_RE.finditer(raw)
            if 1 <= int(m.group(1)) <= int(num_chunks)
        }
    )
    if not used:
        return raw, []
    mapping = {old: new for new, old in enumerate(used, start=1)}

    def _repl(match: re.Match[str]) -> str:
        num = int(match.group(1))
        if num in mapping:
            return f"[{mapping[num]}]"
        return ""

    renumbered = _CITATION_RE.sub(_repl, raw)
    return _cleanup_spaces(renumbered), used


def _kb_citation(new_index: int, chunk: dict) -> Citation:
    section_path = str(chunk.get("section_path") or "").strip() or "正文"
    snippet = (
        make_snippet(str(chunk.get("text") or ""))
        or make_snippet(section_path)
        or str(chunk.get("chunk_id") or "")
    )
    try:
        score: float | None = float(chunk.get("score") or 0.0)
    except (TypeError, ValueError):
        score = 0.0
    return Citation(
        index=new_index,
        source="kb",
        chunk_id=str(chunk.get("chunk_id") or ""),
        doc_id=str(chunk.get("doc_id") or ""),
        filename=str(chunk.get("filename") or ""),
        title=str(chunk.get("title") or ""),
        product_name=str(chunk.get("product_name") or ""),
        product_type=str(chunk.get("product_type") or "其他"),
        risk_level=str(chunk.get("risk_level") or "未知"),
        section_path=section_path,
        snippet=snippet,
        score=score,
    )


def _web_citation(new_index: int, chunk: dict) -> Citation:
    snippet_raw = str(chunk.get("snippet") or chunk.get("text") or "")
    snippet = make_snippet(snippet_raw) or str(chunk.get("url") or "")
    url = str(chunk.get("url") or "").strip() or None
    hostname = str(chunk.get("hostname") or "").strip() or None
    return Citation(
        index=new_index,
        source="web",
        title=str(chunk.get("title") or hostname or url or ""),
        url=url,
        hostname=hostname,
        snippet=snippet,
    )


def _weather_citation(new_index: int, chunk: dict) -> Citation:
    return Citation(
        index=new_index,
        source="weather",
        provider=(str(chunk.get("provider") or "") or None),
        title=str(chunk.get("title") or ""),
        url=(str(chunk.get("url") or "") or None),
        snippet=str(chunk.get("snippet") or ""),
    )


def build_citations(used_old_indices: list[int], top_chunks: list[dict]) -> list[Citation]:
    """Build ``Citation`` objects (new index 1..m) from the cited top chunks.

    Supports mixed sources: chunks tagged ``source="web"`` / ``"weather"`` get
    the corresponding citation shape, everything else is a KB citation.
    """
    citations: list[Citation] = []
    for new_index, old in enumerate(used_old_indices, start=1):
        chunk = top_chunks[int(old) - 1]
        source = str(chunk.get("source") or "kb")
        if source == "web":
            citations.append(_web_citation(new_index, chunk))
        elif source == "weather":
            citations.append(_weather_citation(new_index, chunk))
        else:
            citations.append(_kb_citation(new_index, chunk))
    return citations


def build_weather_citations(raw_citations: Any) -> list[Citation]:
    """Build weather citations from ``utils.weather_utils`` raw dicts (re-indexed 1..m)."""
    citations: list[Citation] = []
    for item in raw_citations or []:
        if not isinstance(item, dict):
            continue
        citations.append(_weather_citation(len(citations) + 1, item))
    return citations


def answer_source_from_citations(citations: list[Citation], *, refused: bool = False) -> str:
    """Contract v1.5: refused → refusal; any kb citation → kb; only web → web."""
    if refused:
        return "refusal"
    sources = {c.source for c in citations}
    if "kb" in sources:
        return "kb"
    if "web" in sources:
        return "web"
    return "kb"


def finalize_generated_answer(
    raw_answer: str, top_chunks: list[dict]
) -> tuple[str, list[Citation]] | None:
    """Post-process a generated answer (product_qa path).

    Returns ``(final_text, citations)`` or ``None`` when the answer contains no
    valid citation (caller then replaces it with the no-evidence refusal).
    product_qa answers always carry ``DISCLAIMER_TEXT`` (v1.5 unchanged).
    """
    text, used = renumber_citations(raw_answer, len(top_chunks))
    if not used:
        return None
    final_text = normalize_answer(ensure_disclaimer(text))
    return final_text, build_citations(used, top_chunks)


__all__ = [
    "INTENTS",
    "REFUSAL_INTENTS",
    "DIRECT_INTENTS",
    "REFUSAL_TYPES",
    "ANSWER_SOURCES",
    "LOGIN_REQUIRED_INTENTS",
    "PRODUCT_TYPES",
    "RISK_LEVELS",
    "DISCLAIMER_TEXT",
    "REFUSAL_ADVICE_TEXT",
    "REFUSAL_GUARANTEE_TEXT",
    "REFUSAL_NO_EVIDENCE_TEXT",
    "DEFAULT_GENERAL_REMINDER_TEXT",
    "GENERAL_REMINDER_TEXT",
    "WEATHER_DISCLAIMER",
    "LOGIN_REQUIRED_TEXT",
    "OUT_OF_SCOPE_TEXT",
    "SMALL_TALK_TEXT",
    "STRONG_RETURN_GUARANTEE_PATTERNS",
    "INVESTMENT_ADVICE_PATTERNS",
    "WEATHER_PATTERNS",
    "WEAK_RETURN_GUARANTEE_PATTERNS",
    "INJECTION_PATTERNS",
    "RETURN_GUARANTEE_PATTERNS",
    "precheck_intent",
    "has_injection_keyword",
    "get_disclaimer_text",
    "get_general_reminder_text",
    "get_weather_disclaimer_text",
    "get_refusal_advice_text",
    "get_refusal_guarantee_text",
    "get_refusal_no_evidence_text",
    "get_out_of_scope_text",
    "get_small_talk_text",
    "login_required_fields",
    "normalize_answer",
    "ensure_disclaimer",
    "ensure_reminder",
    "ensure_weather_disclaimer",
    "build_rule_answer",
    "early_exit_answer",
    "no_evidence_fields",
    "make_snippet",
    "renumber_citations",
    "build_citations",
    "build_weather_citations",
    "answer_source_from_citations",
    "finalize_generated_answer",
]
