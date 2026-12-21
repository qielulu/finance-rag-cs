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
_DATE_AFTER_KW_RE = re.compile(r"[^\d\n]{0,12}" + _DATE_BODY)
# Document-level date keywords are checked before generic "生效日/生效" so that
# "基金合同生效日 2013年…" is not mistaken for the document's update/effective date.
_DATE_KEYWORDS: tuple[str, ...] = (
    "更新日期",
    "公告日期",
    "发布日期",
    "生效日期",
    "送出日期",
    "编制日期",
    "生效日",
    "生效",
)

# Product-name suffix handling: cut at the earliest document-type keyword, then trim tails.
_PRODUCT_CUT_KEYWORDS: tuple[str, ...] = (
    "基金产品资料概要",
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


def extract_title(markdown: str, filename: str) -> str:
    h1 = extract_first_h1(markdown)
    if h1:
        return h1
    return strip_extension(filename)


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


def derive_product_name(raw: str, filename: str) -> str:
    candidate = _strip_product_suffixes(raw)
    if len(candidate) < 2 or candidate in _GENERIC_NAME_TOKENS:
        candidate = _strip_product_suffixes(strip_extension(filename))
    if len(candidate) < 2 or candidate in _GENERIC_NAME_TOKENS:
        fallback = strip_extension(filename) or (filename or "")
        candidate = fallback.strip()
    return candidate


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
def _normalize_date(year: str, month: str, day: str) -> str | None:
    try:
        d = _dt.date(int(year), int(month), int(day))
    except ValueError:
        return None
    return d.isoformat()


def extract_effective_date(text: str, filename: str = "") -> str | None:
    """Find a date near 生效/更新/公告 keywords; returns YYYY-MM-DD or None."""
    src = text or ""
    for kw in _DATE_KEYWORDS:
        for m in re.finditer(re.escape(kw), src):
            window = src[m.end() : m.end() + 40]
            dm = _DATE_AFTER_KW_RE.match(window)
            if not dm:
                continue
            # "生效日" followed by a word boundary check isn't needed; first valid date wins.
            iso = _normalize_date(dm.group(1), dm.group(2), dm.group(3))
            if iso:
                return iso
    return None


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


def infer_risk_level(text: str, filename: str, product_type: str) -> tuple[str, str | None]:
    """Return ``(risk_level, basis_or_None)``.

    ``basis`` is None when the level was stated explicitly in the text; otherwise it
    describes the conservative inference (to be surfaced as a warning).
    """
    explicit = extract_explicit_risk_level(text)
    if explicit:
        return explicit, None

    t = text or ""
    combined = f"{filename}\n{t[:8000]}"

    # Explicit risk wording (check longer phrases first).
    if "中低风险" in t:
        return "R2", "文中出现「中低风险」"
    if "中高风险" in t:
        return "R4", "文中出现「中高风险」"
    if "中等风险" in t or re.search(r"风险(?:等级|评级|水平|程度)?\s*(?:为|是|[:：])?\s*中风险", t):
        return "R3", "文中出现「中等风险/中风险」"
    if "较低风险" in t:
        return "R2", "文中出现「较低风险」"
    if re.search(r"(?<!较)(?<!中)低风险", t):
        if product_type == "现金管理类" or any(k in combined for k in ("货币市场基金", "货币基金", "现金管理")):
            return "R1", "文中出现「低风险」且为货币/现金管理类产品"
        if product_type == "固收类" or any(k in combined for k in ("纯债", "短债", "债券型")):
            return "R2", "文中出现「低风险」且为债券/固收类产品"
        return "R2", "文中出现「低风险」"
    if re.search(r"(?<!较)(?<!中)高风险", t):
        return "R5", "文中出现「高风险」"

    # Product-type fallback (conservative mapping per PRD 5.3).
    if product_type == "现金管理类":
        return "R1", "产品类型为现金管理类"
    if product_type == "固收类":
        if any(k in combined for k in ("二级债", "一级债", "可转债", "转债", "增强")):
            return "R3", "固收类中含二级债/可转债/增强策略关键词"
        return "R2", "产品类型为固收类"
    if product_type == "混合类":
        return "R4", "产品类型为混合类"
    if product_type == "权益类":
        if any(k in combined for k in ("科创板", "创业板", "北交所", "QDII", "商品", "杠杆")):
            return "R5", "权益类中含科创板/创业板/北交所/QDII 等高风险品种关键词"
        return "R4", "产品类型为权益类"
    # product_type == "其他": fall back to text keywords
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
def extract_rule_metadata(markdown: str, filename: str) -> dict[str, Any]:
    """Rule-only extraction (no network); always returns the 6 metadata keys."""
    md = markdown or ""
    title = extract_title(md, filename)
    h1 = extract_first_h1(md)
    product_type = extract_product_type(filename, md, title=title)
    risk_level, risk_basis = infer_risk_level(md, filename, product_type)
    effective_date = extract_effective_date(md, filename) or EMPTY_EFFECTIVE_DATE
    source_type = extract_source_type(filename, title, md)
    product_name = derive_product_name(h1 if h1 else strip_extension(filename), filename)
    return {
        "title": title,
        "product_name": product_name,
        "product_type": product_type,
        "risk_level": risk_level,
        "effective_date": effective_date,
        "source_type": source_type,
        # internal flags (stripped before returning metadata)
        "_risk_basis": risk_basis,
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

    for key in ("title", "product_name"):
        value = llm_meta.get(key)
        if isinstance(value, str) and value.strip():
            merged[key] = value.strip()
        elif value not in (None, ""):
            invalid.append(key)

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
    if risk_basis and rule_meta.get("risk_level") not in (None, "未知"):
        warnings.append(f"风险等级未在文中明确标注为 R 级，按规则推断为 {rule_meta['risk_level']}（依据：{risk_basis}）")

    llm_meta: dict[str, Any] | None = None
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
    "extract_rule_metadata",
    "extract_explicit_risk_level",
    "infer_risk_level",
    "extract_effective_date",
    "extract_product_type",
    "extract_source_type",
    "extract_title",
    "derive_product_name",
    "merge_metadata",
    "ensure_h1",
    "metadata_node",
]
