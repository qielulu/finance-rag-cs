"""Node c_metadata (stage ``metadata``): rules + LLM metadata, H1 backfill, write normalized.md."""

from __future__ import annotations

import datetime as _dt
import re
from typing import Any

from config.settings import settings
from processor.import_processor.errors import MINIO_WRITE_FAILED, ImportPipelineError
from processor.import_processor.prompts.metadata_prompt import (
    METADATA_SYSTEM_PROMPT,
    build_metadata_user_prompt,
)
from processor.import_processor.state import ImportState, ProgressCb, ensure_warnings
from utils import llm_utils, minio_utils
from utils.logger import get_logger

logger = get_logger(__name__)

METADATA_KEYS: tuple[str, ...] = (
    "title",
    "product_name",
    "product_type",
    "risk_level",
    "effective_date",
    "source_type",
)

PRODUCT_TYPES: tuple[str, ...] = ("现金管理类", "固收类", "混合类", "权益类", "其他")
RISK_LEVELS: tuple[str, ...] = ("R1", "R2", "R3", "R4", "R5", "未知")
SOURCE_TYPES: tuple[str, ...] = (
    "fund_prospectus",
    "fund_summary",
    "fund_contract",
    "periodic_report",
    "wealth_manual",
    "risk_disclosure",
    "other",
)

EMPTY_EFFECTIVE_DATE = ""  # contracts/api.md §2.1: YYYY-MM-DD 或 ""
MD_CONTENT_TYPE = "text/markdown; charset=utf-8"

_H1_RE = re.compile(r"^#\s+(.+?)\s*#*\s*$")
_FENCE_RE = re.compile(r"^\s*(```|~~~)")
_TYPE_FIELD_RE = re.compile(
    r"(?:基金类型|产品类型|投资类型|基金类别|产品类别|产品种类)\s*[:：]?\s*([^\n]{1,40})"
)
_DATE_BODY = r"((?:19|20)\d{2})\s*[年\-/.]\s*(\d{1,2})\s*[月\-/.]\s*(\d{1,2})\s*日?"
_NUM_DATE_RE = re.compile(_DATE_BODY)
_CN_DATE_RE = re.compile(
    r"([〇零一二三四五六七八九]{4})\s*年\s*([一二三四五六七八九十]{1,3})\s*月\s*([一二三四五六七八九十]{1,3})\s*日"
)
_FILENAME_COMPACT_DATE_RE = re.compile(r"(?<!\d)((?:19|20)\d{2})(\d{2})(\d{2})(?!\d)")
# Document's own dates first (report dispatch/update/announcement/compile date, then
# filename date); "基金合同生效日" is only a fallback and must carry a warning.
_DATE_KEYWORDS: tuple[str, ...] = (
    "报告送出日期",
    "更新日期",
    "公告日期",
    "发布日期",
    "送出日期",
    "编制日期",
    "生效日期",
)
_FALLBACK_DATE_KEYWORDS: tuple[str, ...] = (
    "基金合同生效日",
    "合同生效日",
    "基金合同于",
    "成立日",
    "生效日",
    "生效",
)

# Self-built catalogue / capability documents are not fund announcements.
CATALOG_MARKERS: tuple[str, ...] = ("产品目录", "能力说明")
CATALOG_METADATA: dict[str, str] = {
    "product_name": "易方达基金产品目录",
    "product_type": "其他",
    "risk_level": "未知",
    "effective_date": "",
    "source_type": "other",
}

# Product-name suffix handling: cut at the earliest document-type keyword, then trim tails.
_PRODUCT_CUT_KEYWORDS: tuple[str, ...] = (
    "基金产品资料概要",
    "基金产品资料",
    "基金产品",
    "产品资料概要",
    "产品概要",
    "招募说明书",
    "基金合同",
    "风险揭示书和说明书",
    "风险揭示书",
    "风险揭示",
    "季度报告",
    "年度报告",
    "中期报告",
    "定期报告",
    "说明书",
    "更新",
)
_PRODUCT_TAIL_TOKENS: tuple[str, ...] = ("更新的", "更新", "修订", "更正", "的", "和", "及")
_TRAIL_SEPS = " \t-—–_·、,，.。:：;；|/\\"


# --------------------------------------------------------------------- title / name
def strip_extension(filename: str) -> str:
    name = (filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    if "." in name:
        name = name.rsplit(".", 1)[0]
    return name.strip()


def extract_first_h1(markdown: str) -> str | None:
    """Return the text of the first ATX level-1 heading outside fenced code blocks."""
    fence: str | None = None
    for line in (markdown or "").split("\n"):
        m = _FENCE_RE.match(line)
        if m:
            fence = None if fence else m.group(1)
            continue
        if fence:
            continue
        hm = _H1_RE.match(line.strip())
        if hm:
            text = hm.group(1).strip()
            if text:
                return text
    return None


def _leading_h1_fragments(markdown: str) -> list[str]:
    """Level-1 headings forming the leading heading block (MinerU may split one title across lines)."""
    fragments: list[str] = []
    fence: str | None = None
    started = False
    for line in (markdown or "").split("\n"):
        fm = _FENCE_RE.match(line)
        if fm:
            fence = None if fence else fm.group(1)
            break
        stripped = line.strip()
        if not stripped:
            continue
        if fence:
            break
        hm = _H1_RE.match(stripped)
        if hm:
            fragments.append(hm.group(1).strip())
            started = True
            continue
        if started or stripped:
            break
    return fragments


def extract_title(markdown: str, filename: str) -> str:
    fragments = _leading_h1_fragments(markdown)
    if fragments:
        return normalize_name_spaces("".join(fragments))
    h1 = extract_first_h1(markdown)
    if h1:
        return normalize_name_spaces(h1)
    return normalize_name_spaces(strip_extension(filename))


def _repair_title_with_product_name(title: str, product_name: str) -> str:
    """If the heading's fund-name part was truncated, rebuild it from the full product name."""
    t = normalize_name_spaces(title)
    pn = normalize_name_spaces(product_name)
    if not t or not pn or t.startswith(pn):
        return t
    k = 0
    limit = min(len(t), len(pn))
    while k < limit and t[k] == pn[k]:
        k += 1
    if k >= 6 and k < len(pn):
        return pn + t[k:]
    return t


def _complete_title_from_filename(title: str, product_name: str, filename: str) -> str:
    """When the H1 is only the fund name (report title on a separate non-H1 line), append the doc type."""
    t = normalize_name_spaces(title)
    pn = normalize_name_spaces(product_name)
    if pn and t == pn:
        stem = normalize_name_spaces(strip_extension(filename))
        if stem.startswith(pn):
            rest = stem[len(pn) :].lstrip("-_—–· ")
            if rest and any(k in rest for k in ("报告", "概要", "说明书", "合同", "公告")):
                return pn + rest
    return t


def _strip_product_suffixes(raw: str) -> str:
    s = (raw or "").strip()
    if not s:
        return ""
    cut_positions = [s.find(k) for k in _PRODUCT_CUT_KEYWORDS if s.find(k) > 0]
    if cut_positions:
        s = s[: min(cut_positions)]
    prev = None
    while prev != s:
        prev = s
        s = s.rstrip(_TRAIL_SEPS)
        # trailing parentheticals such as （更新） / (A类份额) / （第X号）
        s = re.sub(r"[（(【\[][^（）()\[\]【】]{0,40}[）)】\]]\s*$", "", s).strip()
        # trailing document period / date fragments: "-2026年第3", "-20260626", "二零二六年第二号"
        s = re.sub(r"(?:19|20)\d{2}\s*年\s*第?\s*\d+\s*$", "", s).strip()
        s = re.sub(r"(?:19|20)\d{6}\s*$", "", s).strip()
        s = re.sub(r"(?:19|20)\d{2}\s*年?\s*$", "", s).strip()
        s = re.sub(r"[一二三四五六七八九十零〇\d]{2,6}年第[一二三四五六七八九十\d]+号\s*$", "", s).strip()
        for tok in _PRODUCT_TAIL_TOKENS:
            if s.endswith(tok) and len(s) > len(tok):
                s = s[: -len(tok)]
                break
        s = s.rstrip(_TRAIL_SEPS)
    return s.strip(_TRAIL_SEPS)


_GENERIC_NAME_TOKENS = frozenset(
    {"产品", "说明书", "基金", "概要", "产品概要", "资料概要", "报告", "公告", "标题", "更新", "文件"}
)


def normalize_name_spaces(value: str) -> str:
    """Normalize OCR/MinerU spacing inside Chinese names.

    ``易方达沪深 300 交易型…`` -> ``易方达沪深300交易型…``;
    ``易方达增强回 报债券A`` -> ``易方达增强回报债券A``.
    Only spaces/tabs are touched (never newlines).
    """
    s = (value or "").replace("\u3000", " ")
    s = re.sub(r"[ \t]+", " ", s).strip()
    s = re.sub(r"(?<=[\u4e00-\u9fff])[ \t]+(?=[\u4e00-\u9fff])", "", s)
    s = re.sub(r"[ \t]*(\d+)[ \t]*", r"\1", s)
    s = re.sub(r"(?<=\d)[ \t]+(?=[A-Za-z])", "", s)
    s = re.sub(r"(?<=[A-Za-z])[ \t]+(?=\d)", "", s)
    return s.strip()


def is_full_fund_name(name: Any) -> bool:
    """True when ``name`` looks like a fund's full name (ends with 基金, e.g. …证券投资基金)."""
    return isinstance(name, str) and len(name.strip()) >= 6 and name.strip().endswith("基金")


def extend_product_name_from_body(name: str, markdown: str) -> str:
    """Repair a heading truncated by line wrapping, e.g. ``…证券投资基金联`` + ``接基金`` in body."""
    if not name or name.endswith("基金"):
        return name
    md_norm = normalize_name_spaces(markdown or "")
    start = 0
    while True:
        idx = md_norm.find(name, start)
        if idx == -1:
            return name
        tail = md_norm[idx + len(name) : idx + len(name) + 12]
        m = re.match(r"^([\u4e00-\u9fffA-Za-z0-9]{1,8}?基金)", tail)
        if m:
            candidate = name + m.group(1)
            if candidate.endswith("基金") and len(candidate) > len(name):
                return candidate
        start = idx + 1


def derive_product_name(raw: str, filename: str) -> str:
    raw_norm = normalize_name_spaces(raw)
    file_norm = normalize_name_spaces(strip_extension(filename))
    candidate = _strip_product_suffixes(raw_norm)
    if len(candidate) < 2 or candidate in _GENERIC_NAME_TOKENS:
        candidate = _strip_product_suffixes(file_norm)
    if len(candidate) < 2 or candidate in _GENERIC_NAME_TOKENS:
        candidate = file_norm or normalize_name_spaces(filename)
    return normalize_name_spaces(candidate)


# --------------------------------------------------------------------- product_type
def map_product_type_keywords(text: str) -> str:
    s = text or ""
    if not s:
        return "其他"
    if "货币" in s or "现金管理" in s:
        return "现金管理类"
    if any(k in s for k in ("债券", "固收", "固定收益", "纯债", "短债", "利率债", "信用债")):
        return "固收类"
    if "混合" in s:
        return "混合类"
    if any(k in s for k in ("股票", "权益", "指数", "ETF", "联接")):
        return "权益类"
    return "其他"


def extract_product_type(filename: str, text: str, title: str = "") -> str:
    head = (text or "")[:6000]
    name_hay = f"{title}\n{filename}"
    # 1) explicit 基金类型 / 产品类型 / 投资类型 fields (title/filename then body head)
    for hay in (name_hay, head):
        for m in _TYPE_FIELD_RE.finditer(hay):
            mapped = map_product_type_keywords(m.group(1))
            if mapped != "其他":
                return mapped
    # 2) keywords in title / filename
    mapped = map_product_type_keywords(name_hay)
    if mapped != "其他":
        return mapped
    # 3) keywords in the first 6000 chars of the body
    return map_product_type_keywords(head)


# --------------------------------------------------------------------- source_type
def _source_type_from_text(s: str) -> str:
    if not s:
        return "other"
    if "招募说明书" in s:
        return "fund_prospectus"
    if "产品资料概要" in s or "产品概要" in s:
        return "fund_summary"
    if "基金合同" in s:
        return "fund_contract"
    if any(k in s for k in ("季度报告", "中期报告", "年度报告", "定期报告")):
        return "periodic_report"
    if "理财产品说明书" in s or "产品说明书" in s:
        return "wealth_manual"
    if "风险揭示" in s and "说明书" in s:
        return "wealth_manual"
    if "风险揭示书" in s or "风险揭示" in s:
        return "risk_disclosure"
    return "other"


def extract_source_type(filename: str, title: str, text: str) -> str:
    from_name = _source_type_from_text(f"{title}\n{filename}")
    if from_name != "other":
        return from_name
    return _source_type_from_text((text or "")[:6000])


# --------------------------------------------------------------------- effective_date
def _normalize_date(year: Any, month: Any, day: Any) -> str | None:
    try:
        d = _dt.date(int(year), int(month), int(day))
    except (ValueError, TypeError):
        return None
    return d.isoformat()


_CN_DIGITS = {"〇": 0, "零": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}


def _cn_year(s: str) -> int | None:
    if len(s) != 4 or any(c not in _CN_DIGITS for c in s):
        return None
    return int("".join(str(_CN_DIGITS[c]) for c in s))


def _cn_month_day(s: str) -> int | None:
    if not s:
        return None
    if "十" in s:
        left, _, right = s.partition("十")
        if len(left) > 1 or len(right) > 1:
            return None
        tens = 1 if left == "" else _CN_DIGITS.get(left)
        ones = 0 if right == "" else _CN_DIGITS.get(right)
        if tens is None or ones is None:
            return None
        return tens * 10 + ones
    if len(s) == 1:
        return _CN_DIGITS.get(s)
    return None


def parse_cn_date(text: str) -> str | None:
    """Parse a Chinese-numeral date such as ``二〇二六年十月二十七日`` -> ``2026-10-27``."""
    compact = re.sub(r"[ \t]+", "", text or "")
    m = _CN_DATE_RE.search(compact)
    if not m:
        return None
    year = _cn_year(m.group(1))
    month = _cn_month_day(m.group(2))
    day = _cn_month_day(m.group(3))
    if year is None or month is None or day is None:
        return None
    return _normalize_date(year, month, day)


def _parse_date_near(src: str, keyword: str) -> str | None:
    """Find an ASCII or Chinese-numeral date shortly after ``keyword`` on the same line."""
    for m in re.finditer(re.escape(keyword), src):
        line_part = src[m.end() : m.end() + 40].split("\n", 1)[0][:32]
        if not line_part.strip():
            continue
        candidates: list[tuple[int, str | None]] = []
        nm = _NUM_DATE_RE.search(line_part)
        if nm:
            candidates.append((nm.start(), _normalize_date(nm.group(1), nm.group(2), nm.group(3))))
        compact = re.sub(r"[ \t]+", "", line_part)
        cm = _CN_DATE_RE.search(compact)
        if cm:
            year = _cn_year(cm.group(1))
            month = _cn_month_day(cm.group(2))
            day = _cn_month_day(cm.group(3))
            if year is not None and month is not None and day is not None:
                candidates.append((cm.start(), _normalize_date(year, month, day)))
        for _pos, iso in sorted(candidates, key=lambda x: x[0]):
            if iso:
                return iso
    return None


def extract_date_from_filename(filename: str) -> str | None:
    """Extract a document date from a filename such as ``…-20261130.pdf`` / ``2026-11-30``."""
    stem = strip_extension(filename or "")
    if not stem:
        return None
    for m in _FILENAME_COMPACT_DATE_RE.finditer(stem):
        iso = _normalize_date(m.group(1), m.group(2), m.group(3))
        if iso:
            return iso
    for m in _NUM_DATE_RE.finditer(stem):
        iso = _normalize_date(m.group(1), m.group(2), m.group(3))
        if iso:
            return iso
    return None


def extract_effective_date_with_basis(text: str, filename: str = "") -> tuple[str | None, str | None]:
    """Return ``(date, fallback_warning_or_None)``.

    Priority: the document's own date (report dispatch / update / announcement /
    compile date in text, then filename date); only if none exists fall back to
    基金合同生效日 with a warning.
    """
    src = text or ""
    for kw in _DATE_KEYWORDS:
        iso = _parse_date_near(src, kw)
        if iso:
            return iso, None
    iso = extract_date_from_filename(filename or "")
    if iso:
        return iso, None
    for kw in _FALLBACK_DATE_KEYWORDS:
        iso = _parse_date_near(src, kw)
        if iso:
            return iso, f"effective_date 未找到文档自身日期，已回退基金合同生效日 {iso}（关键词：{kw}）"
    return None, None


def extract_effective_date(text: str, filename: str = "") -> str | None:
    """Date-only wrapper around :func:`extract_effective_date_with_basis`."""
    return extract_effective_date_with_basis(text, filename)[0]


# --------------------------------------------------------------------- risk_level
_RANGE_RE = re.compile(r"R\s*[1-5]\s*[-~～—–至到]\s*R\s*[1-5]", re.IGNORECASE)
_R_TOKEN_RE = re.compile(r"([□☐○◯]?)\s*(?<![A-Za-z0-9])R\s*([1-5])(?![0-9])", re.IGNORECASE)
_RISK_KEYWORD_RE = re.compile(
    r"(?:产品风险等级|风险等级|风险评级|风险级别|风险承受等级)"
    r"\s*(?:[（(][^）)\n]{0,20}[）)])?\s*(?:[:：为是]|\s)?\s*([^\n]{0,24})"
)
_R_PAREN_RE = re.compile(
    r"(?<![A-Za-z0-9])R\s*([1-5])\s*[（(]\s*(?:低风险|中低风险|中等风险|中风险|中高风险|高风险|较低风险)\s*[）)]",
    re.IGNORECASE,
)
_MARKED_BOX_RE = re.compile(r"[■☑√✓✔▪▣●◆※]\s*R\s*([1-5])(?![0-9])", re.IGNORECASE)


def normalize_risk_text(text: str) -> str:
    return (text or "").replace("Ｒ", "R").replace("ｒ", "r")


def extract_explicit_risk_level(text: str) -> str | None:
    """Return an explicitly stated R-level (R1–R5) or None.

    Handles checkbox lists (only the box marked with ■/☑/√/✔ counts), ignores
    unchecked option lists and R1–R5 ranges.
    """
    t = normalize_risk_text(text)

    m = _MARKED_BOX_RE.search(t)
    if m:
        return f"R{m.group(1)}"

    cleaned = _RANGE_RE.sub(" ", t)

    # "R2（中低风险）" style — accept only when a single distinct level is mentioned this way.
    paren_levels = {m.group(1) for m in _R_PAREN_RE.finditer(cleaned)}
    if len(paren_levels) == 1:
        return f"R{paren_levels.pop()}"

    for km in _RISK_KEYWORD_RE.finditer(cleaned):
        seg = km.group(1) or ""
        hits: list[str] = []
        for rm in _R_TOKEN_RE.finditer(seg):
            if rm.group(1):  # preceded by an unchecked box -> option list entry, not a hit
                continue
            hits.append(rm.group(2))
        levels = set(hits)
        if len(levels) == 1:
            # Reject option/grade descriptions that list multiple levels in the same sentence.
            tail = cleaned[km.end() : km.end() + 60]
            tail_levels = {m.group(2) for m in _R_TOKEN_RE.finditer(tail) if not m.group(1)}
            if tail_levels - levels:
                continue
            return f"R{levels.pop()}"
    return None


# Risk wording that describes the product itself (not boilerplate such as
# "托管业务高风险环节" or generic risk-scope mentions).
_SELF_RISK_RE = re.compile(
    r"(?:本基金|本产品|本理财产品|本集合计划|本计划|该基金)[^。；;！？\n]{0,16}?"
    r"(?:属于|为|是|风险等级为|风险评级为|的风险等级为|的风险评级为)\s*"
    r"(?P<p1>中低风险|中高风险|中等风险|中风险|较低风险|低风险|高风险)"
    r"|(?:风险等级|风险评级|风险级别)\s*(?:为|是|[:：])\s*"
    r"(?P<p2>中低风险|中高风险|中等风险|中风险|较低风险|低风险|高风险)"
    r"|(?:风险收益特征|风险特征)\s*(?:为|是|[:：])\s*"
    r"(?P<p3>中低风险|中高风险|中等风险|中风险|较低风险|低风险|高风险)"
)

# Product-identity keywords for high-risk varieties (R5). Checked only against the
# fund's identity (title/product name/filename/基金简称/基金名称 fields), never against
# generic investment-scope or boilerplate sentences in the body.
_HIGH_RISK_IDENTITY_KEYWORDS: tuple[str, ...] = ("科创板", "创业板", "北交所", "QDII", "海外", "杠杆", "商品")

_IDENTITY_FIELD_RE = re.compile(
    r"(?:基金全称|基金名称|基金简称|下属基金简称|下属分级基金的基金简称|场内简称|扩位简称)"
    r"\s*[:：]?\s*(?:</td>\s*<td[^>]*>)?\s*([^<\n|]{2,80})"
)


def _extract_identity_fields(markdown: str) -> str:
    """Fund identity strings from labelled fields / HTML tables (基金简称, 基金名称, ...)."""
    values = [m.group(1).strip() for m in _IDENTITY_FIELD_RE.finditer(markdown or "")]
    return "\n".join(v for v in values if v and v.upper() not in ("X", "XX"))


def _identity_text(markdown: str, filename: str, title: str = "", product_name: str = "") -> str:
    h1 = extract_first_h1(markdown) or ""
    combined = "\n".join(p for p in (title, product_name, h1, filename, _extract_identity_fields(markdown)) if p)
    return normalize_risk_text(normalize_name_spaces(combined))


def _explicit_self_risk_word(text: str) -> str | None:
    """Return the risk phrase when the text explicitly describes this product's risk level."""
    m = _SELF_RISK_RE.search(text or "")
    if not m:
        return None
    return m.group("p1") or m.group("p2") or m.group("p3")


def _has_high_risk_identity(identity: str) -> bool:
    return any(k.upper() in identity.upper() for k in _HIGH_RISK_IDENTITY_KEYWORDS)


def _infer_fixed_income_risk(text: str, identity: str) -> tuple[str, str]:
    # Enhanced / convertible / secondary-market bond funds -> R3.
    if any(k in identity for k in ("转债", "可转债", "双债", "二级债", "一级债", "增强")):
        return "R3", "固收类产品身份含增强/可转债/二级债等关键词"
    # Pure bond / short bond funds -> R2.
    if any(k in identity for k in ("纯债", "短债", "利率债", "中长期纯债")):
        return "R2", "产品类型为固收类（纯债/短债）"
    # Text evidence: a pure-bond fund explicitly excludes convertibles / secondary-market stocks.
    if re.search(
        r"(?:不参与|不投资于?|不直接[^。；\n]{0,12}买入|不申购)[^。；\n]{0,16}(?:可转换债券|可转债|股票)",
        text,
    ):
        return "R2", "产品类型为固收类，文本明确不参与可转债/股票投资"
    # Otherwise, the ability to invest in convertibles marks it as a secondary-market bond fund (R3).
    if re.search(r"(?:投资于|投资范围|可投资|可转换债券|可转债)[^。；\n]{0,60}(?:可转换债券|可转债)", text) or re.search(
        r"可转换债券|可转债", text
    ):
        return "R3", "固收类产品文本显示可投资可转换债券（二级债/可转债增强特征）"
    return "R2", "产品类型为固收类"


def infer_risk_level(
    text: str,
    filename: str,
    product_type: str,
    title: str = "",
    product_name: str = "",
) -> tuple[str, str | None]:
    """Return ``(risk_level, basis_or_None)`` following the conservative PRD 5.3 mapping.

    ``basis`` is None when the level was stated explicitly as an R-level in the text;
    otherwise it describes the inference (surfaced as a warning). Generic boilerplate
    (e.g. 招募说明书 trustee/internal-control clauses or investment-scope mentions of
    科创板/创业板/QDII) must not trigger R5.
    """
    explicit = extract_explicit_risk_level(text)
    if explicit:
        return explicit, None

    t = text or ""
    identity = _identity_text(t, filename, title=title, product_name=product_name)

    # 1) wording that explicitly describes this product's own risk level
    phrase = _explicit_self_risk_word(t)
    if phrase == "低风险":
        if product_type == "现金管理类" or any(k in identity for k in ("货币", "现金管理")):
            return "R1", "文中明确为「低风险」且为货币/现金管理类产品"
        if product_type == "固收类" or any(k in identity for k in ("纯债", "短债", "债券")):
            return "R2", "文中明确为「低风险」且为债券/固收类产品"
        return "R2", "文中明确为「低风险」"
    if phrase:
        mapping = {
            "中低风险": "R2",
            "中高风险": "R4",
            "中等风险": "R3",
            "中风险": "R3",
            "较低风险": "R2",
            "高风险": "R5",
        }
        level = mapping.get(phrase)
        if level:
            return level, f"文中明确描述本产品为「{phrase}」"

    # 2) product-type based conservative mapping (consistent across a product's documents)
    if product_type == "现金管理类":
        return "R1", "产品类型为现金管理类"
    if product_type == "固收类":
        level, basis = _infer_fixed_income_risk(t, identity)
        return level, basis
    if product_type in ("混合类", "权益类"):
        if _has_high_risk_identity(identity):
            return "R5", f"{product_type}且产品身份含科创板/创业板/北交所/QDII/海外等高风险品种关键词"
        return "R4", f"产品类型为{product_type}"

    # 3) product_type == "其他": fall back to text/identity keywords (short window only)
    combined = normalize_risk_text(normalize_name_spaces(f"{filename}\n{t[:8000]}"))
    if any(k in combined for k in ("货币市场基金", "货币基金", "现金管理")):
        return "R1", "文中识别为货币/现金管理类产品"
    if any(k in combined for k in ("纯债", "短债", "中长期纯债")):
        return "R2", "文中识别为纯债/短债产品"
    if any(k in combined for k in ("二级债", "一级债", "可转债", "增强回报")):
        return "R3", "文中识别为二级债/可转债增强产品"
    if any(k in combined for k in ("科创板", "创业板", "北交所", "QDII")):
        return "R5", "文中识别为科创板/创业板/北交所/QDII 品种"
    if any(k in combined for k in ("混合", "灵活配置", "股票", "指数", "ETF", "联接", "权益")):
        return "R4", "文中识别为偏股混合/股票指数类产品"
    return "未知", None


# --------------------------------------------------------------------- rules bundle
def is_catalog_document(markdown: str, filename: str) -> bool:
    """Self-built catalogue / capability docs (产品目录 / 能力说明) are not fund announcements."""
    h1 = extract_first_h1(markdown) or ""
    hay = f"{filename}\n{h1}"
    return any(marker in hay for marker in CATALOG_MARKERS)


def catalog_rule_metadata(markdown: str, filename: str) -> dict[str, Any]:
    h1 = extract_first_h1(markdown) or strip_extension(filename)
    title = re.sub(r"\s*[·•|｜]\s*", "", normalize_name_spaces(h1)).strip() or strip_extension(filename)
    return {
        "title": title,
        "product_name": CATALOG_METADATA["product_name"],
        "product_type": CATALOG_METADATA["product_type"],
        "risk_level": CATALOG_METADATA["risk_level"],
        "effective_date": CATALOG_METADATA["effective_date"],
        "source_type": CATALOG_METADATA["source_type"],
    }


def extract_rule_metadata(markdown: str, filename: str) -> dict[str, Any]:
    """Rule-only extraction (no network); always returns the 6 metadata keys.

    Internal flags prefixed with ``_`` are stripped by ``metadata_node`` before the
    metadata dict is returned to callers.
    """
    md = markdown or ""
    if is_catalog_document(md, filename):
        meta = catalog_rule_metadata(md, filename)
        meta.update({"_risk_basis": None, "_date_basis": None, "_catalog": True})
        return meta

    title = extract_title(md, filename)
    h1 = extract_first_h1(md)
    product_name = derive_product_name(h1 if h1 else strip_extension(filename), filename)
    product_name = extend_product_name_from_body(product_name, md)
    title = _repair_title_with_product_name(title, product_name)
    title = _complete_title_from_filename(title, product_name, filename)
    product_type = extract_product_type(filename, md, title=title)
    risk_level, risk_basis = infer_risk_level(
        md, filename, product_type, title=title, product_name=product_name
    )
    effective_date, date_basis = extract_effective_date_with_basis(md, filename)
    source_type = extract_source_type(filename, title, md)
    return {
        "title": title,
        "product_name": product_name,
        "product_type": product_type,
        "risk_level": risk_level,
        "effective_date": effective_date or EMPTY_EFFECTIVE_DATE,
        "source_type": source_type,
        # internal flags (stripped before returning metadata)
        "_risk_basis": risk_basis,
        "_date_basis": date_basis,
        "_catalog": False,
    }


def _valid_date(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    s = value.strip()
    if not s or s.lower() in ("null", "none", "未知", "不详"):
        return None
    m = re.fullmatch(r"(\d{4})\s*[-/.年]\s*(\d{1,2})\s*[-/.月]\s*(\d{1,2})\s*日?", s)
    if not m:
        return None
    return _normalize_date(m.group(1), m.group(2), m.group(3))


_DOC_SUFFIXES: tuple[str, ...] = (
    "基金产品资料概要更新",
    "基金产品资料概要",
    "产品资料概要更新",
    "产品资料概要",
    "更新的招募说明书",
    "招募说明书",
    "季度报告",
    "年度报告",
    "中期报告",
    "基金合同",
    "理财产品说明书",
    "产品说明书",
    "风险揭示书",
)


_TITLE_SEPARATOR_RE = re.compile(r"[\s\-—–―－_·•・|｜:：,，、/]+")


def _canonical_title(value: str) -> str:
    """Separator-punctuation-insensitive comparison key for titles.

    Applies ``normalize_name_spaces`` first, then drops whitespace and common
    separator punctuation (``- — – _ · • | ｜ : ： , ， 、 /`` and full-width
    variants). Chinese characters, letters/digits and brackets with their content
    are kept intact (``（更新）`` / ``（易方达XXA）`` are meaningful and never stripped).
    """
    return _TITLE_SEPARATOR_RE.sub("", normalize_name_spaces(value))


def _prefer_rule_title(llm_title: str, rule_title: str) -> bool:
    """True when the rule title should win over the LLM title.

    Order of decisions:
      1. empty rule/LLM title -> False (kept unchanged);
      2. canonical forms equal (only spacing/separator punctuation differs, e.g.
         ``…基金-2026年第3季度报告`` vs ``…基金2026年第3季度报告``) -> True: keep the
         deterministic rule title (original H1/filename wording, no hyphens);
      3. rule title starts with the LLM title (normalized or canonical) -> True
         (LLM only returned a shorter prefix / a truncated title with separators);
      4. original rule: rule title is longer and the LLM returned an abbreviated fund
         short name + the same document suffix (common prefix >= 6 + document suffix)
         -> True;
      5. otherwise False (unrelated LLM titles such as "LLM 标题" / "产品说明书" win).
    """
    llm_n = normalize_name_spaces(llm_title)
    rule_n = normalize_name_spaces(rule_title)
    if not rule_n or not llm_n:
        return False
    llm_c = _canonical_title(llm_n)
    rule_c = _canonical_title(rule_n)
    # 2) punctuation/whitespace-only difference -> deterministic rule title
    if llm_c and rule_c and llm_c == rule_c:
        return True
    # 3) LLM returned a shorter prefix (with or without separator punctuation)
    if rule_n.startswith(llm_n):
        return True
    if llm_c and rule_c and rule_c.startswith(llm_c) and len(rule_c) > len(llm_c):
        return True
    if len(rule_n) <= len(llm_n):
        return False
    k = 0
    while k < len(rule_n) and k < len(llm_n) and rule_n[k] == llm_n[k]:
        k += 1
    if k < 6:
        return False
    # 4) LLM abbreviated fund short name + same document suffix
    return any(rule_c.endswith(s) and llm_c.endswith(s) for s in _DOC_SUFFIXES)


def merge_metadata(
    rule_meta: dict[str, Any],
    llm_meta: dict[str, Any] | None,
    warnings: list[str],
) -> dict[str, Any]:
    """Merge rule metadata with validated LLM output (rules win on high-confidence fields)."""
    rules = {k: rule_meta.get(k) for k in METADATA_KEYS}
    merged = dict(rules)
    if llm_meta is None:
        return merged

    invalid: list[str] = []

    title_value = llm_meta.get("title")
    if isinstance(title_value, str) and title_value.strip():
        llm_title = normalize_name_spaces(title_value.strip())
        rule_title = str(rules.get("title") or "")
        if _prefer_rule_title(llm_title, rule_title):
            merged["title"] = rule_title
        else:
            merged["title"] = llm_title
    elif title_value not in (None, ""):
        invalid.append("title")

    # product_name: a rule-derived full fund name (…基金) is never overridden by an LLM
    # answer (LLMs tend to return the share-class short name such as 易方达纯债债券A).
    pn_value = llm_meta.get("product_name")
    if isinstance(pn_value, str) and pn_value.strip():
        if not is_full_fund_name(rules.get("product_name")):
            merged["product_name"] = normalize_name_spaces(pn_value.strip())
    elif pn_value not in (None, ""):
        invalid.append("product_name")

    def _enum_field(key: str, allowed: tuple[str, ...], *, rule_wins_if_not: Any) -> None:
        value = llm_meta.get(key)
        if value is None or value == "":
            return
        if not isinstance(value, str) or value.strip() not in allowed:
            invalid.append(key)
            return
        value = value.strip()
        if rules.get(key) == rule_wins_if_not:
            merged[key] = value

    # rule high-confidence priority: risk_level / source_type rule hit wins; product_type rules win unless 其他
    _enum_field("risk_level", RISK_LEVELS, rule_wins_if_not="未知")
    _enum_field("source_type", SOURCE_TYPES, rule_wins_if_not="other")
    _enum_field("product_type", PRODUCT_TYPES, rule_wins_if_not="其他")

    # effective_date: rule hit wins; otherwise accept valid LLM date
    raw_date = llm_meta.get("effective_date")
    if not rules.get("effective_date"):
        parsed = _valid_date(raw_date)
        if parsed:
            merged["effective_date"] = parsed
        elif raw_date not in (None, "", "null"):
            invalid.append("effective_date")
    if not merged.get("effective_date"):
        merged["effective_date"] = EMPTY_EFFECTIVE_DATE

    if invalid:
        warnings.append("元数据 LLM 返回字段非法或类型不符，已忽略并回退规则结果: " + ", ".join(sorted(set(invalid))))
    return merged


def _finalize_metadata(meta: dict[str, Any]) -> dict[str, Any]:
    out = {k: meta.get(k) for k in METADATA_KEYS}
    if out["product_type"] not in PRODUCT_TYPES:
        out["product_type"] = "其他"
    if out["risk_level"] not in RISK_LEVELS:
        out["risk_level"] = "未知"
    if out["source_type"] not in SOURCE_TYPES:
        out["source_type"] = "other"
    if not out["effective_date"]:
        out["effective_date"] = EMPTY_EFFECTIVE_DATE
    if not isinstance(out["title"], str) or not out["title"].strip():
        out["title"] = out.get("product_name") or ""
    if not isinstance(out["product_name"], str) or not out["product_name"].strip():
        out["product_name"] = out["title"]
    return out


# --------------------------------------------------------------------- normalized MD
def ensure_h1(markdown: str, title: str) -> str:
    """Prepend ``# {title}`` when the Markdown does not start with a level-1 heading."""
    md = (markdown or "").lstrip()
    if re.match(r"^#\s+\S", md):
        return markdown or ""
    t = (title or "").strip()
    if not t:
        return markdown or ""
    return f"# {t}\n\n{md}"


def write_normalized_md(doc_id: str, md_text: str) -> str:
    key = minio_utils.normalized_md_key(doc_id)
    try:
        minio_utils.put_bytes(
            settings.MINIO_BUCKET_NAME,
            key,
            md_text.encode("utf-8"),
            content_type=MD_CONTENT_TYPE,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("写入 normalized.md 失败 doc_id=%s: %s", doc_id, type(exc).__name__)
        raise ImportPipelineError(MINIO_WRITE_FAILED, f"写入规范化 Markdown 到 MinIO 失败：{type(exc).__name__}") from None
    return key


def metadata_node(state: ImportState, progress_cb: ProgressCb | None = None) -> dict[str, Any]:
    if progress_cb is not None:
        try:
            progress_cb("metadata", 40, "正在抽取文档元数据")
        except Exception:  # noqa: BLE001
            logger.debug("progress_cb 异常（已忽略）", exc_info=True)

    doc_id = str(state.get("doc_id") or "")
    filename = str(state.get("filename") or "")
    cleaned_md = state.get("cleaned_md") or ""
    warnings = ensure_warnings(state)

    rule_meta = extract_rule_metadata(cleaned_md, filename)
    risk_basis = rule_meta.pop("_risk_basis", None)
    date_basis = rule_meta.pop("_date_basis", None)
    is_catalog = bool(rule_meta.pop("_catalog", False))
    if risk_basis and rule_meta.get("risk_level") not in (None, "未知"):
        warnings.append(f"风险等级未在文中明确标注为 R 级，按规则推断为 {rule_meta['risk_level']}（依据：{risk_basis}）")
    if date_basis:
        warnings.append(date_basis)

    llm_meta: dict[str, Any] | None = None
    if not is_catalog:
        try:
            raw = llm_utils.chat_json(
                METADATA_SYSTEM_PROMPT,
                build_metadata_user_prompt(filename, cleaned_md),
                model=settings.LLM_MODEL_LIGHT,
            )
            if isinstance(raw, dict):
                llm_meta = raw
            else:
                raise ValueError(f"LLM 返回顶层类型异常: {type(raw).__name__}")
        except Exception as exc:  # noqa: BLE001 - LLM failure is non-fatal
            detail = str(exc).replace("\n", " ")[:200]
            logger.warning("元数据 LLM 抽取失败，使用规则兜底: %s: %s", type(exc).__name__, detail)
            warnings.append(f"元数据 LLM 抽取失败，已使用规则兜底: {type(exc).__name__}: {detail}")
            llm_meta = None

    metadata = _finalize_metadata(merge_metadata(rule_meta, llm_meta, warnings))

    normalized_md = ensure_h1(cleaned_md, metadata["title"])
    md_object_key = write_normalized_md(doc_id, normalized_md)

    logger.info(
        "元数据抽取完成 doc_id=%s: product_type=%s risk_level=%s source_type=%s effective_date=%s",
        doc_id,
        metadata["product_type"],
        metadata["risk_level"],
        metadata["source_type"],
        metadata["effective_date"] or "-",
    )
    return {
        "metadata": metadata,
        "cleaned_md": normalized_md,
        "md_object_key": md_object_key,
        "warnings": warnings,
    }


__all__ = [
    "METADATA_KEYS",
    "PRODUCT_TYPES",
    "RISK_LEVELS",
    "SOURCE_TYPES",
    "CATALOG_MARKERS",
    "CATALOG_METADATA",
    "extract_rule_metadata",
    "extract_explicit_risk_level",
    "infer_risk_level",
    "extract_effective_date",
    "extract_effective_date_with_basis",
    "extract_date_from_filename",
    "parse_cn_date",
    "extract_product_type",
    "extract_source_type",
    "extract_title",
    "derive_product_name",
    "normalize_name_spaces",
    "is_full_fund_name",
    "extend_product_name_from_body",
    "is_catalog_document",
    "catalog_rule_metadata",
    "merge_metadata",
    "ensure_h1",
    "metadata_node",
]
