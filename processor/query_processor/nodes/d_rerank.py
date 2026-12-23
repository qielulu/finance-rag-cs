"""Node d: DashScope TextReRank precision rerank with RRF fallback.

Documents are truncated to 2000 chars before calling ``utils.rerank_utils.rerank``.
Any failure (call error, parse error, empty result) degrades to the top-N
candidates ordered by ``rrf_score`` with ``score = rrf_score``; never raises.

Additional recall behavior:
- soft-filter supplement hits (``is_supplement=True``, appended after filtered
  recall) are demoted by ``SOFT_SUPPLEMENT_PENALTY`` during top-N selection so
  filtered product evidence is preferred on close calls while a clearly better
  supplement hit can still enter; the reported ``score`` stays the raw
  relevance_score / RRF score.
- multi-product questions (e.g. A vs B comparisons) rerank each product's pool
  separately with a product-focused sub-query (``"{product} {aspect keywords}"``)
  and combine the per-product rankings round-robin so every matched product is
  represented in the final Top-N.
"""

from __future__ import annotations

from config.settings import settings
from utils.logger import get_logger
from utils.rerank_utils import rerank

from ..compliance import no_evidence_fields
from ..events import emit_stage
from ..observability import Trace
from ..state import QueryState

logger = get_logger(__name__)

MAX_DOC_CHARS = 2000
#: score penalty applied to unfiltered supplement hits during top-N selection (not reported)
SOFT_SUPPLEMENT_PENALTY = 0.15


def _selection_key(chunk: dict) -> tuple:
    score = float(chunk.get("score") or 0.0)
    if chunk.get("is_supplement"):
        score -= SOFT_SUPPLEMENT_PENALTY
    return (-score, 0 if (chunk.get("source") or "kb") == "kb" else 1)


def _degraded_fallback(candidates: list[dict], top_n: int) -> list[dict]:
    """RRF order fallback: filtered KB candidates first, then supplement hits."""
    ordered = sorted(
        enumerate(candidates),
        key=lambda pair: (
            1 if pair[1].get("is_supplement") else 0,
            -float(pair[1].get("rrf_score") or 0.0),
            pair[0],
        ),
    )
    fallback: list[dict] = []
    for _, cand in ordered[:top_n]:
        chunk = dict(cand)
        chunk["score"] = float(cand.get("rrf_score") or 0.0)
        chunk["rerank_score"] = None
        fallback.append(chunk)
    return fallback


def _rerank_pool(
    query: str, pool: list[dict], top_n: int
) -> list[dict]:
    """Call ``utils.rerank_utils.rerank`` on one candidate pool; raises on any problem."""
    if not pool:
        return []
    documents = [str(c.get("text") or "")[:MAX_DOC_CHARS] for c in pool]
    raw = rerank(
        query=query,
        documents=documents,
        top_n=max(1, min(int(top_n), len(pool))),
        instruct=settings.TEXT_RERANK_INSTRUCT,
    )
    if not raw:
        raise RuntimeError("rerank 返回空结果")
    ranked: list[dict] = []
    seen: set[int] = set()
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError("rerank 结果项不是 dict")
        idx = int(item["index"])
        score = float(item["relevance_score"])
        if idx < 0 or idx >= len(pool):
            raise ValueError(f"rerank 返回越界 index={idx}")
        if idx in seen:
            continue
        seen.add(idx)
        chunk = dict(pool[idx])
        chunk["score"] = score
        chunk["rerank_score"] = score
        ranked.append(chunk)
    if not ranked:
        raise RuntimeError("rerank 结果无有效条目")
    # relevance desc; on equal scores KB original text ranks before web results
    ranked.sort(
        key=lambda c: (
            -float(c.get("score") or 0.0),
            0 if (c.get("source") or "kb") == "kb" else 1,
        )
    )
    return ranked


def _rerank_multi_product(
    query: str,
    candidates: list[dict],
    matched_products: list[str],
    aspect_keywords: list[str] | None,
    top_n: int,
) -> tuple[list[dict], bool]:
    """Per-product rerank + round-robin merge for multi-product questions."""
    pools: list[tuple[str, list[dict]]] = []
    for product in matched_products:
        pool = [
            c
            for c in candidates
            if c.get("product_name") == product and not c.get("is_supplement")
        ]
        if pool:
            pools.append((product, pool))
    if len(pools) < 2:
        return [], False
    keywords = " ".join(k for k in (aspect_keywords or []) if k)
    ranked_pools: list[list[dict]] = []
    try:
        for product, pool in pools:
            sub_query = f"{product} {keywords}".strip() if keywords else f"{product} {query}".strip()
            ranked = _rerank_pool(sub_query, pool, top_n)
            if not ranked:
                raise RuntimeError(f"rerank 结果无有效条目: {product}")
            ranked_pools.append(ranked)
    except Exception as exc:  # noqa: BLE001 - degrade to RRF order
        logger.warning("多产品精排失败，降级为 RRF 顺序: %s", type(exc).__name__)
        return _degraded_fallback(candidates, top_n), True

    # Round-robin: rank 1 of each product (by its top score), then rank 2 of each, ...
    order = sorted(range(len(ranked_pools)), key=lambda i: -float(ranked_pools[i][0].get("score") or 0.0))
    merged: list[dict] = []
    depth = max(len(p) for p in ranked_pools)
    for rank in range(depth):
        for i in order:
            pool = ranked_pools[i]
            if rank < len(pool):
                merged.append(pool[rank])
                if len(merged) >= top_n:
                    return merged, False
    return merged, False


def rerank_candidates(
    query: str,
    candidates: list[dict],
    *,
    matched_products: list[str] | None = None,
    aspect_keywords: list[str] | None = None,
) -> tuple[list[dict], bool]:
    """Return ``(top_chunks, degraded)``; ``top_chunks`` carry ``score``."""
    if not candidates:
        return [], False
    top_n = max(1, min(int(settings.RERANK_TOP_N), len(candidates)))
    if matched_products and len(matched_products) >= 2:
        multi_top, multi_degraded = _rerank_multi_product(
            query, candidates, matched_products, aspect_keywords, top_n
        )
        if multi_top or multi_degraded:
            return multi_top, multi_degraded
        # Pools were not available for all products → fall through to the global rerank.

    try:
        ranked = _rerank_pool(query, candidates, top_n)
        ranked.sort(key=_selection_key)
        return ranked[:top_n], False
    except Exception as exc:  # noqa: BLE001 - degrade to RRF order
        logger.warning("精排失败，降级为 RRF 前 %s: %s", settings.RERANK_TOP_N, type(exc).__name__)
        return _degraded_fallback(candidates, top_n), True


def run(state: QueryState) -> dict:
    candidates = state.get("candidates") or []
    query = state.get("rewritten_query") or state.get("question") or ""
    trace: Trace = state.get("trace") or Trace.disabled()
    warnings = list(state.get("warnings") or [])
    matched_products = list(state.get("matched_products") or [])
    aspect_keywords = list(state.get("aspect_keywords") or [])

    if not candidates:
        return {
            **no_evidence_fields(),
            "top_chunks": [],
            "rerank_degraded": False,
            "warnings": warnings,
        }

    # Progress hint (contract v1.4): best-effort, emitted before rerank starts
    # (also emitted when rerank later degrades to RRF order).
    try:
        emit_stage("reranking")
    except Exception:  # noqa: BLE001 - stage progress must never break the pipeline
        pass

    top_n = max(1, min(int(settings.RERANK_TOP_N), len(candidates)))
    multi_mode = len(matched_products) >= 2
    span = trace.span(
        "rerank",
        input={
            "query": query,
            "candidates": len(candidates),
            "top_n": top_n,
            "model": settings.TEXT_RERANK_MODEL,
            "matched_products": matched_products,
            "aspect_keywords": aspect_keywords,
        },
    )
    top_chunks, degraded = rerank_candidates(
        query,
        candidates,
        matched_products=matched_products,
        aspect_keywords=aspect_keywords,
    )
    if degraded:
        warnings.append("rerank_degraded")
    span.end(
        output={
            "returned": len(top_chunks),
            "degraded": degraded,
            "mode": "multi_product" if multi_mode and not degraded else "global",
            "scores": [round(float(c.get("score") or 0.0), 6) for c in top_chunks],
            "chunk_ids": [c.get("chunk_id") for c in top_chunks],
            "products": [c.get("product_name") for c in top_chunks],
        },
        level="WARNING" if degraded else None,
    )
    if not top_chunks:
        return {
            **no_evidence_fields(),
            "top_chunks": [],
            "rerank_degraded": degraded,
            "warnings": warnings,
        }
    return {"top_chunks": top_chunks, "rerank_degraded": degraded, "warnings": warnings}


__all__ = [
    "MAX_DOC_CHARS",
    "SOFT_SUPPLEMENT_PENALTY",
    "rerank_candidates",
    "run",
]
