"""Node c: filter expression + local BGE-M3 encoding + Milvus hybrid search + Mongo chunk fetch.

Read-only: only ``documents.distinct`` / ``documents.find`` /
``chunks.find({"_id": {"$in": ...}})`` are issued. Nothing is written.

RW-005 recall fixes (v1.5.1):
- product matching understands share-class short names derived from the completed
  documents (e.g. ``易方达货币A`` → ``易方达货币市场基金``); multi-product
  questions keep all matched products (``product_name in [...]``);
- deterministic domain expansion queries (fee/risk/profile section headings of
  fund disclosure documents) are issued in addition to the primary query and
  merged by RRF order;
- soft filtering: when the product filter comes from a share-class alias (or the
  filtered hits contain no product-summary document), one unfiltered recall is
  merged (filtered hits first, de-duplicated) and a warning is recorded
  (log + Langfuse span/attributes);
- multi-product questions recall per product so each product's chunks compete
  in their own pool before the per-product rerank.
"""

from __future__ import annotations

import threading
from typing import Any, Callable, Iterable

from config.settings import settings
from utils.embedding_utils import embed_query
from utils.logger import get_logger
from utils.milvus_utils import (
    build_hybrid_requests,
    escape_milvus_string,
    get_milvus_client,
    get_rrf_ranker,
)
from utils.mongo_utils import get_collection

from ..compliance import PRODUCT_TYPES, RISK_LEVELS, no_evidence_fields
from ..errors import EMBEDDING_UNAVAILABLE, INVALID_FILTER, MILVUS_UNAVAILABLE, RetrievalPipelineError
from ..events import emit_stage
from ..observability import Span, Trace
from ..state import QueryState

logger = get_logger(__name__)

#: ``utils.embedding_utils`` guards lazy model loading with a lock but the BGE-M3
#: ``encode_queries`` inference itself is not guaranteed re-entrant across threads
#: (FlagEmbedding / torch model). Serialize every query_processor embedding call
#: (c_retrieve primary + expansions, O4 prefetch, across concurrent requests)
#: without modifying ``utils/``.
_EMBED_LOCK = threading.Lock()


def embed_query_locked(text: str) -> tuple[Any, Any]:
    """Call c_retrieve's module-level ``embed_query`` under the model lock."""
    with _EMBED_LOCK:
        return embed_query(text)

OUTPUT_FIELDS: tuple[str, ...] = (
    "chunk_id",
    "doc_id",
    "product_name",
    "product_type",
    "risk_level",
)
MIN_PRODUCT_NAME_LEN = 3
#: max number of unfiltered supplement hits appended after filtered recall
SOFT_FILTER_SUPPLEMENT_LIMIT = 20
#: upper bound for the merged candidate pool handed to rerank
MAX_MERGED_CANDIDATES = 90

# Domain expansion rules for Chinese fund-disclosure documents: the section headings
# used by 产品资料概要/招募说明书 (fee tables, risk profile, product overview) are
# generic fund-domain vocabulary, not question-specific.
EXPANSION_RULES: tuple[dict, ...] = (
    {
        "keywords": ("管理费", "托管费", "销售服务费", "运作费", "审计费", "信息披露费"),
        "phrase": "基金运作相关费用 管理费 托管费 年费率",
        "terms": ("管理费", "托管费"),
    },
    {
        "keywords": ("申购费", "赎回费", "申购", "赎回", "申赎"),
        "phrase": "基金销售相关费用 申购费 赎回费 费率",
        "terms": ("申购费", "赎回费", "申购", "赎回"),
    },
    {
        "keywords": ("风险等级", "风险收益特征"),
        "phrase": "风险等级 风险收益特征",
        "terms": ("风险等级", "风险收益特征"),
    },
    {
        "keywords": ("业绩比较基准",),
        "phrase": "业绩比较基准",
        "terms": ("业绩比较基准",),
    },
    {
        "keywords": ("基金代码", "基金类型", "基金管理人", "产品概况"),
        "phrase": "产品概况 基金代码 基金简称 基金管理人 基金类型",
        "terms": ("基金代码", "基金类型", "基金管理人"),
    },
)


# ------------------------------------------------------------ pure helpers
def validate_filters(filters: Any) -> dict:
    """Validate ``filters``; returns ``{}`` or a dict with only valid set keys.

    ``None`` / ``""`` values mean "unset"; unknown keys are ignored; invalid
    enum values (or non-string values) raise ``INVALID_FILTER``.
    """
    if filters is None:
        return {}
    if not isinstance(filters, dict):
        raise RetrievalPipelineError(INVALID_FILTER, "filters 必须是字典")
    validated: dict = {}
    for key, allowed in (("product_type", PRODUCT_TYPES), ("risk_level", RISK_LEVELS)):
        if key not in filters:
            continue
        value = filters.get(key)
        if value is None:
            continue
        if not isinstance(value, str):
            raise RetrievalPipelineError(INVALID_FILTER, f"{key} 不合法：需为字符串")
        cleaned = value.strip()
        if cleaned == "":
            continue
        if cleaned not in allowed:
            raise RetrievalPipelineError(INVALID_FILTER, f"{key} 不合法：{cleaned}")
        validated[key] = cleaned
    return validated


def derive_alias_from_filename(filename: str, product_name: str) -> str | None:
    """Derive a share-class alias from a completed document filename.

    ``易方达货币A-基金产品资料概要更新-20261118.pdf`` → ``易方达货币A``.
    Returns ``None`` for filenames that do not yield a distinct alias.
    """
    fn = (filename or "").strip()
    pn = (product_name or "").strip()
    if not fn:
        return None
    stem = fn.rsplit(".", 1)[0] if "." in fn else fn
    prefix = stem.split("-", 1)[0].strip()
    if len(prefix) < 4 or prefix == pn or prefix == "未知":
        return None
    return prefix


def match_products(
    query: str,
    product_names: Iterable[str],
    alias_map: dict[str, Iterable[str]] | None = None,
) -> dict:
    """Match full product names and share-class aliases mentioned in ``query``.

    Returns ``{"products": [full names, longest first], "aliases": [matched alias strings], "via_alias": bool}``.
    When a shorter matched name is contained in a longer matched name only the longer is kept.
    """
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in product_names or []:
        if not isinstance(raw, str):
            continue
        name = raw.strip()
        if len(name) < MIN_PRODUCT_NAME_LEN or name == "未知":
            continue
        if name in seen:
            continue
        seen.add(name)
        cleaned.append(name)
    cleaned.sort(key=len, reverse=True)
    haystack = (query or "").lower()

    matched: list[str] = []
    via_alias = False
    for name in cleaned:
        if name.lower() in haystack:
            matched.append(name)

    matched_aliases: list[str] = []
    if alias_map:
        for alias in sorted(alias_map.keys(), key=len, reverse=True):
            if len(alias) < 4:
                continue
            if alias.lower() not in haystack:
                continue
            matched_aliases.append(alias)
            via_alias = True
            for target in alias_map.get(alias) or []:
                if isinstance(target, str) and target.strip() and target.strip() not in matched:
                    matched.append(target.strip())

    kept: list[str] = []
    for name in matched:
        low = name.lower()
        if any(low in longer.lower() for longer in kept):
            continue
        kept.append(name)
    return {"products": kept, "aliases": matched_aliases, "via_alias": via_alias}


def match_product_names(
    query: str,
    product_names: Iterable[str],
    alias_map: dict[str, Iterable[str]] | None = None,
) -> list[str]:
    """Return matched full product names (backwards-compatible wrapper around :func:`match_products`)."""
    return match_products(query, product_names, alias_map)["products"]


def build_filter_clauses(
    page_filters: dict | None,
    product_names: list[str] | None = None,
) -> list[str]:
    """Build Milvus boolean-expression clauses (page filters first, then product)."""
    filters = validate_filters(page_filters)
    clauses: list[str] = []
    if filters.get("product_type"):
        clauses.append(f'product_type == "{escape_milvus_string(filters["product_type"])}"')
    if filters.get("risk_level"):
        clauses.append(f'risk_level == "{escape_milvus_string(filters["risk_level"])}"')
    clauses.extend(build_product_clauses(product_names))
    return clauses


def build_product_clauses(product_names: list[str] | None) -> list[str]:
    """Milvus clauses for matched product names: one → ``==``; many → ``in [...]``."""
    names = [n.strip() for n in (product_names or []) if isinstance(n, str) and n.strip()]
    if len(names) == 1:
        return [f'product_name == "{escape_milvus_string(names[0])}"']
    if len(names) > 1:
        joined = ", ".join(f'"{escape_milvus_string(n)}"' for n in names)
        return [f"product_name in [{joined}]"]
    return []


def combine_clauses(*groups: Iterable[str] | None) -> str | None:
    parts: list[str] = []
    for group in groups:
        if not group:
            continue
        for clause in group:
            if clause and clause not in parts:
                parts.append(clause)
    return " and ".join(parts) if parts else None


def build_expansion_phrases(query: str) -> list[str]:
    """Deterministic domain expansion phrases for fee/risk/profile section headings."""
    text = query or ""
    return [rule["phrase"] for rule in EXPANSION_RULES if any(k in text for k in rule["keywords"])]


def extract_aspect_keywords(query: str) -> list[str]:
    """Aspect keywords present in ``query`` (used for per-product rerank sub-queries)."""
    text = query or ""
    keywords: list[str] = []
    for rule in EXPANSION_RULES:
        if not any(k in text for k in rule["keywords"]):
            continue
        for term in rule["terms"]:
            if term in text and term not in keywords:
                keywords.append(term)
    return keywords


def get_completed_product_names() -> list[str]:
    """Read-only ``documents.distinct("product_name", {"status": "completed"})``."""
    documents = get_collection("documents")
    values = documents.distinct("product_name", {"status": "completed"})
    return [v for v in (values or []) if isinstance(v, str)]


def get_product_directory() -> tuple[list[str], dict[str, list[str]], dict[str, str]]:
    """Read-only product directory: ``(full_names, alias_map, doc_filenames)``.

    - ``full_names`` from ``documents.distinct("product_name", {"status": "completed"})``;
    - ``alias_map`` derived from completed document filenames (share-class short names
      such as ``易方达货币A`` → their ``product_name``);
    - ``doc_filenames`` maps ``doc_id`` → filename (used to detect product-summary docs).
    """
    documents = get_collection("documents")
    raw_names = documents.distinct("product_name", {"status": "completed"}) or []
    full_names = sorted({v.strip() for v in raw_names if isinstance(v, str) and v.strip() and v.strip() != "未知"})
    alias_map: dict[str, list[str]] = {}
    doc_filenames: dict[str, str] = {}
    for doc in documents.find({"status": "completed"}, {"product_name": 1, "filename": 1}) or []:
        if not isinstance(doc, dict):
            continue
        if doc.get("_id") is not None:
            doc_filenames[str(doc["_id"])] = str(doc.get("filename") or "")
        product_name = str(doc.get("product_name") or "").strip()
        alias = derive_alias_from_filename(str(doc.get("filename") or ""), product_name)
        if alias and product_name and product_name != "未知":
            alias_map.setdefault(alias, [])
            if product_name not in alias_map[alias]:
                alias_map[alias].append(product_name)
    return full_names, alias_map, doc_filenames


def resolve_filter_plan(
    rewritten_query: str,
    page_filters: dict | None = None,
    directory_getter: Callable[[], tuple[list[str], dict[str, list[str]], dict[str, str]]] | None = None,
) -> dict:
    """Combine page filters with auto product-name filtering (incl. share-class aliases).

    Returns a plan dict with ``filter_expr`` (full), ``page_expr`` (page filters only),
    ``matched_products``, ``matched_aliases``, ``via_alias`` and ``doc_filenames``.
    Directory read failures skip auto product filtering (page filters are kept).
    """
    filters = validate_filters(page_filters)
    getter = directory_getter or get_product_directory
    full_names: list[str] = []
    alias_map: dict[str, list[str]] = {}
    doc_filenames: dict[str, str] = {}
    try:
        loaded = getter()
        if isinstance(loaded, tuple) and len(loaded) == 3:
            full_names, alias_map, doc_filenames = loaded[0] or [], dict(loaded[1] or {}), dict(loaded[2] or {})
        elif isinstance(loaded, (list, tuple, set)):
            full_names = [n for n in loaded if isinstance(n, str)]
        elif isinstance(loaded, dict):
            full_names = [n for n in loaded.get("full_names", []) if isinstance(n, str)]
            alias_map = dict(loaded.get("alias_map", {}))
            doc_filenames = dict(loaded.get("doc_filenames", {}))
    except Exception as exc:  # noqa: BLE001 - skip auto filter, keep page filters
        logger.warning("读取 documents 产品目录失败，跳过自动产品名过滤: %s", type(exc).__name__)
        full_names, alias_map, doc_filenames = [], {}, {}
    match = match_products(rewritten_query, full_names, alias_map)
    page_clauses = build_filter_clauses(filters, [])
    product_clauses = build_product_clauses(match["products"])
    return {
        "filter_expr": combine_clauses(page_clauses, product_clauses),
        "page_expr": combine_clauses(page_clauses),
        "matched_products": match["products"],
        "matched_aliases": match["aliases"],
        "via_alias": bool(match["via_alias"]),
        "doc_filenames": doc_filenames,
    }


def resolve_filter_expr(
    rewritten_query: str,
    page_filters: dict | None = None,
    product_names_getter: Callable[[], list[str]] | None = None,
) -> str | None:
    """Backwards-compatible wrapper returning only the Milvus filter expression."""
    filters = validate_filters(page_filters)
    getter = product_names_getter or get_completed_product_names
    try:
        names = list(getter() or [])
    except Exception as exc:  # noqa: BLE001 - skip auto filter, keep page filters
        logger.warning("读取 documents 产品名失败，跳过自动产品名过滤: %s", type(exc).__name__)
        names = []
    matched = match_product_names(rewritten_query, names)
    clauses = build_filter_clauses(filters, matched)
    return " and ".join(clauses) if clauses else None


def _field(obj: Any, key: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        value = obj.get(key, default)
    else:
        value = getattr(obj, key, default)
        if value is default or value is None:
            try:
                value = obj[key]
            except Exception:  # noqa: BLE001
                value = default
    return default if value is None else value


def parse_hybrid_results(res: Any) -> list[dict]:
    """Parse ``MilvusClient.hybrid_search`` output into de-duplicated hits (order kept)."""
    if not res:
        return []
    hits_container = res[0] if isinstance(res, (list, tuple)) else res
    if isinstance(hits_container, dict):
        hits_container = [hits_container]
    if not hits_container:
        return []
    parsed: list[dict] = []
    seen: set[str] = set()
    for hit in hits_container:
        entity = _field(hit, "entity", {})
        if not isinstance(entity, dict):
            entity = {}
        chunk_id = entity.get("chunk_id") or _field(hit, "id")
        if not chunk_id:
            continue
        chunk_id = str(chunk_id)
        if chunk_id in seen:
            continue
        seen.add(chunk_id)
        raw_score = _field(hit, "distance")
        if raw_score is None:
            raw_score = _field(hit, "score", 0.0)
        try:
            rrf_score = float(raw_score)
        except (TypeError, ValueError):
            rrf_score = 0.0
        parsed.append(
            {
                "chunk_id": chunk_id,
                "rrf_score": rrf_score,
                "doc_id": str(entity.get("doc_id") or ""),
                "product_name": str(entity.get("product_name") or ""),
                "product_type": str(entity.get("product_type") or ""),
                "risk_level": str(entity.get("risk_level") or ""),
            }
        )
    return parsed


def build_candidates(hits: list[dict], docs: Iterable[dict]) -> list[dict]:
    """Join hybrid hits with Mongo chunk documents (hit order preserved; missing dropped)."""
    by_id: dict[str, dict] = {}
    for doc in docs or []:
        if isinstance(doc, dict) and doc.get("_id") is not None:
            by_id[str(doc["_id"])] = doc
    candidates: list[dict] = []
    for hit in hits:
        doc = by_id.get(str(hit.get("chunk_id")))
        if doc is None:
            continue
        candidate = {
            "source": "kb",
            "chunk_id": str(hit["chunk_id"]),
            "doc_id": str(doc.get("doc_id") or hit.get("doc_id") or ""),
            "text": str(doc.get("text") or ""),
            "filename": str(doc.get("filename") or ""),
            "title": str(doc.get("title") or ""),
            "product_name": str(doc.get("product_name") or hit.get("product_name") or ""),
            "product_type": str(doc.get("product_type") or hit.get("product_type") or "其他"),
            "risk_level": str(doc.get("risk_level") or hit.get("risk_level") or "未知"),
            "section_path": str(doc.get("section_path") or ""),
            "rrf_score": float(hit.get("rrf_score") or 0.0),
        }
        if hit.get("is_supplement"):
            candidate["is_supplement"] = True
            candidate["rrf_score"] = float(hit.get("rrf_score") or 0.0)
        candidates.append(candidate)
    return candidates


# ------------------------------------------------------------------- node
def _no_evidence_result(
    *,
    filter_expr: str | None,
    recall_count: int,
    warnings: list[str],
    extra: dict | None = None,
) -> dict:
    result = {
        **no_evidence_fields(),
        "candidates": [],
        "top_chunks": [],
        "filter_expr": filter_expr,
        "recall_count": recall_count,
        "warnings": warnings,
    }
    if extra:
        result.update(extra)
    return result


def _empty_retrieval_result(
    *,
    web_search: bool,
    filter_expr: str | None,
    recall_count: int,
    warnings: list[str],
    extra: dict | None = None,
) -> dict:
    """No KB candidates: when web search is enabled keep going (web may still answer)."""
    if web_search:
        result = {
            "candidates": [],
            "top_chunks": [],
            "filter_expr": filter_expr,
            "recall_count": recall_count,
            "warnings": warnings,
        }
        if extra:
            result.update(extra)
        return result
    return _no_evidence_result(
        filter_expr=filter_expr, recall_count=recall_count, warnings=warnings, extra=extra
    )


def _hits_include_summary_doc(hits: list[dict], doc_filenames: dict[str, str]) -> bool:
    for hit in hits:
        filename = doc_filenames.get(str(hit.get("doc_id") or ""), "")
        if "概要" in filename:
            return True
    return False


def _merge_hits(target: list[dict], incoming: list[dict], *, is_supplement: bool = False) -> int:
    """Append hits not already present (by chunk_id), preserving order. Returns added count."""
    seen = {str(h.get("chunk_id")) for h in target}
    added = 0
    for hit in incoming:
        cid = str(hit.get("chunk_id"))
        if not cid or cid in seen:
            continue
        seen.add(cid)
        if is_supplement:
            hit = dict(hit)
            hit["is_supplement"] = True
        target.append(hit)
        added += 1
    return added


def _hybrid(client: Any, dense: list[float], sparse: dict[int, float], expr: str | None) -> list[dict]:
    top_k = int(settings.RECALL_TOP_K)
    requests = build_hybrid_requests(dense, sparse, expr=expr, limit=top_k)
    raw_results = client.hybrid_search(
        collection_name=settings.CHUNKS_COLLECTION,
        reqs=requests,
        ranker=get_rrf_ranker(),
        limit=top_k,
        output_fields=list(OUTPUT_FIELDS),
    )
    return parse_hybrid_results(raw_results)


def run(state: QueryState) -> dict:
    trace: Trace = state.get("trace") or Trace.disabled()
    warnings = list(state.get("warnings") or [])
    rewritten_query = state.get("rewritten_query") or state.get("question") or ""

    # Progress hint (contract v1.4): best-effort, emitted before retrieval starts.
    try:
        emit_stage("retrieving")
    except Exception:  # noqa: BLE001 - stage progress must never break the pipeline
        pass

    page_filters = validate_filters(state.get("filters"))
    plan = resolve_filter_plan(rewritten_query, page_filters)
    filter_expr: str | None = plan["filter_expr"]
    page_expr: str | None = plan["page_expr"]
    matched_products: list[str] = plan["matched_products"]
    via_alias: bool = plan["via_alias"]
    doc_filenames: dict[str, str] = plan["doc_filenames"]
    trace.set_metadata(rewritten_query=rewritten_query, intent="product_qa")
    if matched_products:
        trace.set_metadata(
            matched_products=matched_products,
            product_filter_via_alias=via_alias,
            product_filter_expr=filter_expr,
        )

    page_clauses = [page_expr] if page_expr else []
    expansion_phrases = build_expansion_phrases(rewritten_query)
    aspect_keywords = extract_aspect_keywords(rewritten_query)
    plan_meta = {
        "matched_products": matched_products,
        "alias_used": via_alias,
        "expansion_phrases": len(expansion_phrases),
        "soft_filter_merged": False,
    }

    # ---- 1) local BGE-M3 query encoding --------------------------------
    embed_span = trace.span("embedding", input={"query": rewritten_query})
    prefetch = state.get("embed_prefetch")
    dense_vec: Any = None
    sparse_vec: Any = None
    reused_prefetch = False
    # O4: reuse the first-turn prefetch only when it was computed for exactly this
    # query (no history → rewrite returns the question unchanged; with history or a
    # rewritten query mismatch the prefetch is ignored and the query is encoded normally).
    if (
        isinstance(prefetch, dict)
        and prefetch.get("query") == rewritten_query
        and prefetch.get("dense") is not None
        and isinstance(prefetch.get("sparse"), dict)
    ):
        dense_vec = prefetch["dense"]
        sparse_vec = prefetch["sparse"]
        reused_prefetch = True
    if not reused_prefetch:
        try:
            dense_vec, sparse_vec = embed_query_locked(rewritten_query)
        except Exception as exc:  # noqa: BLE001 - infra failure → EMBEDDING_UNAVAILABLE
            logger.warning("本地 BGE-M3 编码失败: %s", type(exc).__name__)
            embed_span.end(
                output={"error": type(exc).__name__},
                level="ERROR",
                status_message=EMBEDDING_UNAVAILABLE,
            )
            raise RetrievalPipelineError(
                EMBEDDING_UNAVAILABLE, f"向量编码失败：{type(exc).__name__}: {exc}"
            ) from exc
    embed_span.end(
        output={
            "dense_dim": len(dense_vec) if dense_vec is not None else 0,
            "sparse_terms": len(sparse_vec) if isinstance(sparse_vec, dict) else 0,
        }
    )

    # ---- 2) Milvus dense + sparse hybrid search (+ expansions / soft filter) ----
    search_span: Span = trace.span(
        "milvus_search",
        input={
            "filter_expr": filter_expr,
            "recall_top_k": int(settings.RECALL_TOP_K),
            "rrf_k": int(settings.RRF_K),
            "metric_type": settings.MILVUS_METRIC_TYPE,
            "matched_products": matched_products,
            "alias_used": via_alias,
            "expansion_phrases": expansion_phrases,
        },
    )
    hits: list[dict] = []
    search_count = 0
    soft_merged = False
    supplement_added = 0
    try:
        client = get_milvus_client()
        if not client.has_collection(settings.CHUNKS_COLLECTION):
            # Collection not created yet → treat as zero recall (no-evidence, not an error).
            hits = []
        elif not matched_products:
            hits = _hybrid(client, dense_vec, sparse_vec, page_expr)
            search_count += 1
            for phrase in expansion_phrases:
                exp_dense, exp_sparse = embed_query_locked(f"{rewritten_query} {phrase}")
                _merge_hits(hits, _hybrid(client, exp_dense, exp_sparse, page_expr))
                search_count += 1
        elif len(matched_products) == 1:
            product = matched_products[0]
            expr_p = combine_clauses(page_clauses, build_product_clauses([product]))
            hits = _hybrid(client, dense_vec, sparse_vec, expr_p)
            search_count += 1
            for phrase in expansion_phrases:
                exp_dense, exp_sparse = embed_query_locked(f"{product} {phrase}")
                _merge_hits(hits, _hybrid(client, exp_dense, exp_sparse, expr_p))
                search_count += 1
            if via_alias or not _hits_include_summary_doc(hits, doc_filenames):
                supplement = _hybrid(client, dense_vec, sparse_vec, page_expr)
                search_count += 1
                supplement_added = _merge_hits(
                    hits, supplement[:SOFT_FILTER_SUPPLEMENT_LIMIT], is_supplement=True
                )
                if supplement_added:
                    soft_merged = True
        else:
            # Multi-product question: combined primary + per-product (primary + expansions).
            expr_all = combine_clauses(page_clauses, build_product_clauses(matched_products))
            hits = _hybrid(client, dense_vec, sparse_vec, expr_all)
            search_count += 1
            for product in matched_products:
                expr_p = combine_clauses(page_clauses, build_product_clauses([product]))
                _merge_hits(hits, _hybrid(client, dense_vec, sparse_vec, expr_p))
                search_count += 1
                for phrase in expansion_phrases:
                    exp_dense, exp_sparse = embed_query_locked(f"{product} {phrase}")
                    _merge_hits(hits, _hybrid(client, exp_dense, exp_sparse, expr_p))
                    search_count += 1
            if via_alias or not _hits_include_summary_doc(hits, doc_filenames):
                supplement = _hybrid(client, dense_vec, sparse_vec, page_expr)
                search_count += 1
                supplement_added = _merge_hits(
                    hits, supplement[:SOFT_FILTER_SUPPLEMENT_LIMIT], is_supplement=True
                )
                if supplement_added:
                    soft_merged = True
    except RetrievalPipelineError:
        raise
    except Exception as exc:  # noqa: BLE001 - Milvus/connection failure
        logger.warning("Milvus 检索失败: %s", type(exc).__name__)
        search_span.end(
            output={"error": type(exc).__name__, "filter_expr": filter_expr},
            level="ERROR",
            status_message=MILVUS_UNAVAILABLE,
        )
        raise RetrievalPipelineError(
            MILVUS_UNAVAILABLE, f"Milvus 检索失败：{type(exc).__name__}: {exc}"
        ) from exc

    if soft_merged:
        warnings.append("soft_filter_merged_unfiltered")
        logger.warning(
            "product_name 过滤来自份额简称或缺少产品概要文档，已合并无过滤召回补充 %d 条（去重后）",
            supplement_added,
        )
    if matched_products and via_alias:
        logger.info(
            "自动产品过滤（份额简称→基金全称）: products=%s aliases=%s expr=%s",
            matched_products,
            plan["matched_aliases"],
            filter_expr,
        )

    hits = hits[:MAX_MERGED_CANDIDATES]
    plan_meta["soft_filter_merged"] = soft_merged
    search_span.end(
        output={
            "filter_expr": filter_expr,
            "matched_products": matched_products,
            "alias_used": via_alias,
            "search_count": search_count,
            "expansion_phrases": len(expansion_phrases),
            "soft_filter_merged": soft_merged,
            "supplement_added": supplement_added,
            "recall_count": len(hits),
            "chunk_ids": [h["chunk_id"] for h in hits],
        },
        metadata={
            "alias_used": via_alias,
            "soft_filter_merged": soft_merged,
            "matched_products": matched_products,
        },
        level="WARNING" if soft_merged else None,
    )
    if not hits:
        return _empty_retrieval_result(
            web_search=bool(state.get("web_search")),
            filter_expr=filter_expr,
            recall_count=0,
            warnings=warnings,
            extra={
                **plan_meta,
                "aspect_keywords": aspect_keywords,
            },
        )

    # ---- 3) fetch chunk text from Mongo (read-only) --------------------
    chunk_ids = [h["chunk_id"] for h in hits]
    fetch_span = trace.span("fetch_chunks", input={"chunk_ids": chunk_ids})
    try:
        chunks_collection = get_collection("chunks")
        docs = list(chunks_collection.find({"_id": {"$in": chunk_ids}}))
    except Exception as exc:  # noqa: BLE001 - Mongo failure on chunks
        logger.warning("读取 Mongo chunks 失败: %s", type(exc).__name__)
        fetch_span.end(
            output={"error": type(exc).__name__},
            level="ERROR",
            status_message=MILVUS_UNAVAILABLE,
        )
        raise RetrievalPipelineError(
            MILVUS_UNAVAILABLE, f"读取分块数据失败：{type(exc).__name__}: {exc}"
        ) from exc
    candidates = build_candidates(hits, docs)
    fetch_span.end(
        output={
            "requested": len(chunk_ids),
            "found": len(candidates),
            "missing": max(0, len(chunk_ids) - len(candidates)),
        }
    )
    if not candidates:
        return _empty_retrieval_result(
            web_search=bool(state.get("web_search")),
            filter_expr=filter_expr,
            recall_count=len(hits),
            warnings=warnings,
            extra={
                **plan_meta,
                "aspect_keywords": aspect_keywords,
            },
        )

    return {
        "candidates": candidates,
        "top_chunks": [],
        "filter_expr": filter_expr,
        "recall_count": len(candidates),
        "matched_products": matched_products,
        "alias_used": via_alias,
        "expansion_phrases": expansion_phrases,
        "aspect_keywords": aspect_keywords,
        "soft_filter_merged": soft_merged,
        "warnings": warnings,
    }


__all__ = [
    "OUTPUT_FIELDS",
    "SOFT_FILTER_SUPPLEMENT_LIMIT",
    "MAX_MERGED_CANDIDATES",
    "EXPANSION_RULES",
    "validate_filters",
    "derive_alias_from_filename",
    "match_products",
    "match_product_names",
    "build_filter_clauses",
    "build_product_clauses",
    "combine_clauses",
    "build_expansion_phrases",
    "extract_aspect_keywords",
    "get_completed_product_names",
    "get_product_directory",
    "resolve_filter_plan",
    "resolve_filter_expr",
    "parse_hybrid_results",
    "build_candidates",
    "run",
]
