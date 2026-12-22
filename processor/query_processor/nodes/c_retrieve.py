"""Node c: filter expression + local BGE-M3 encoding + Milvus hybrid search + Mongo chunk fetch.

Read-only: only ``documents.distinct("product_name", {"status": "completed"})``
and ``chunks.find({"_id": {"$in": ...}})`` are issued. Nothing is written.
"""

from __future__ import annotations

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

OUTPUT_FIELDS: tuple[str, ...] = (
    "chunk_id",
    "doc_id",
    "product_name",
    "product_type",
    "risk_level",
)
MIN_PRODUCT_NAME_LEN = 3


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


def match_product_names(query: str, product_names: Iterable[str]) -> list[str]:
    """Find ingested product names mentioned in ``query`` (case-insensitive contains).

    - ignores non-strings, empty strings, names shorter than 3 chars and ``未知``;
    - longest names first; when a shorter matched name is contained in a longer
      matched name only the longer one is kept.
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
    hits = [name for name in cleaned if name.lower() in haystack]
    kept: list[str] = []
    for name in hits:
        low = name.lower()
        if any(low in longer.lower() for longer in kept):
            continue
        kept.append(name)
    return kept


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
    names = [n.strip() for n in (product_names or []) if isinstance(n, str) and n.strip()]
    if len(names) == 1:
        clauses.append(f'product_name == "{escape_milvus_string(names[0])}"')
    elif len(names) > 1:
        joined = ", ".join(f'"{escape_milvus_string(n)}"' for n in names)
        clauses.append(f"product_name in [{joined}]")
    return clauses


def get_completed_product_names() -> list[str]:
    """Read-only ``documents.distinct("product_name", {"status": "completed"})``."""
    documents = get_collection("documents")
    values = documents.distinct("product_name", {"status": "completed"})
    return [v for v in (values or []) if isinstance(v, str)]


def resolve_filter_expr(
    rewritten_query: str,
    page_filters: dict | None = None,
    product_names_getter: Callable[[], list[str]] | None = None,
) -> str | None:
    """Combine page filters with auto product-name filtering into one expr."""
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
        candidates.append(
            {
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
        )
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
) -> dict:
    """No KB candidates: when web search is enabled keep going (web may still answer)."""
    if web_search:
        return {
            "candidates": [],
            "top_chunks": [],
            "filter_expr": filter_expr,
            "recall_count": recall_count,
            "warnings": warnings,
        }
    return _no_evidence_result(
        filter_expr=filter_expr, recall_count=recall_count, warnings=warnings
    )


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
    filter_expr = resolve_filter_expr(rewritten_query, page_filters)
    trace.set_metadata(rewritten_query=rewritten_query, intent="product_qa")

    # ---- 1) local BGE-M3 query encoding --------------------------------
    embed_span = trace.span("embedding", input={"query": rewritten_query})
    try:
        dense_vec, sparse_vec = embed_query(rewritten_query)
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

    # ---- 2) Milvus dense + sparse hybrid search ------------------------
    search_span: Span = trace.span(
        "milvus_search",
        input={
            "filter_expr": filter_expr,
            "recall_top_k": int(settings.RECALL_TOP_K),
            "rrf_k": int(settings.RRF_K),
            "metric_type": settings.MILVUS_METRIC_TYPE,
        },
    )
    hits: list[dict] = []
    try:
        client = get_milvus_client()
        if not client.has_collection(settings.CHUNKS_COLLECTION):
            # Collection not created yet → treat as zero recall (no-evidence, not an error).
            hits = []
        else:
            requests = build_hybrid_requests(
                dense_vec,
                sparse_vec,
                expr=filter_expr,
                limit=int(settings.RECALL_TOP_K),
            )
            raw_results = client.hybrid_search(
                collection_name=settings.CHUNKS_COLLECTION,
                reqs=requests,
                ranker=get_rrf_ranker(),
                limit=int(settings.RECALL_TOP_K),
                output_fields=list(OUTPUT_FIELDS),
            )
            hits = parse_hybrid_results(raw_results)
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
    search_span.end(
        output={
            "filter_expr": filter_expr,
            "recall_count": len(hits),
            "chunk_ids": [h["chunk_id"] for h in hits],
        }
    )
    if not hits:
        return _empty_retrieval_result(
            web_search=bool(state.get("web_search")),
            filter_expr=filter_expr,
            recall_count=0,
            warnings=warnings,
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
        )

    return {
        "candidates": candidates,
        "top_chunks": [],
        "filter_expr": filter_expr,
        "recall_count": len(hits),
        "warnings": warnings,
    }


__all__ = [
    "OUTPUT_FIELDS",
    "validate_filters",
    "match_product_names",
    "build_filter_clauses",
    "get_completed_product_names",
    "resolve_filter_expr",
    "parse_hybrid_results",
    "build_candidates",
    "run",
]
