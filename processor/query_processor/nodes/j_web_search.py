"""Node j (v1.5): web search for ``product_qa`` when ``web_search=True``.

Calls ``utils.web_search_utils.web_search`` (EnhancedSearch MCP ``search_pro``)
before rerank, emits the best-effort ``web_search`` stage, and merges the
untrusted web results with the KB candidates for rerank → judge → generate.

Failure / timeout / empty results degrade to KB-only (warning
``web_search_failed``); only when neither KB nor web has any candidate does the
pipeline return the no-evidence refusal. Never raises infrastructure errors.
"""

from __future__ import annotations

import time

from config.settings import settings
from utils.logger import get_logger
from utils.web_search_utils import web_search

from ..compliance import no_evidence_fields
from ..events import emit_stage
from ..observability import Trace
from ..state import QueryState
from ..web_support import normalize_web_results, web_results_to_candidates

logger = get_logger(__name__)


def run(state: QueryState) -> dict:
    trace: Trace = state.get("trace") or Trace.disabled()
    warnings = list(state.get("warnings") or [])
    rewritten_query = state.get("rewritten_query") or state.get("question") or ""
    kb_candidates = list(state.get("candidates") or [])

    # Progress hint (contract v1.5): best-effort, emitted before the search call.
    try:
        emit_stage("web_search")
    except Exception:  # noqa: BLE001 - stage progress must never break the pipeline
        pass

    category = (settings.WEB_SEARCH_CATEGORY or "").strip() or None
    span = trace.span(
        "web_search",
        input={"query": rewritten_query, "flag": True, "purpose": "product_qa", "category": category or ""},
    )
    started = time.perf_counter()
    web_results: list[dict] = []
    degraded = False
    try:
        raw = web_search(
            query=rewritten_query,
            top_n=int(settings.WEB_SEARCH_TOP_N or 5),
            category=category,
            timeout=float(settings.WEB_SEARCH_TIMEOUT_SECONDS or 8),
        )
        web_results = normalize_web_results(raw)
        if not web_results:
            degraded = True
            warnings.append("web_search_failed")
    except Exception as exc:  # noqa: BLE001 - web search failure degrades to KB only
        degraded = True
        warnings.append("web_search_failed")
        logger.warning("联网搜索失败，降级为仅知识库: %s", type(exc).__name__)
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    span.end(
        output={
            "count": len(web_results),
            "degraded": degraded,
            "hostnames": [r.get("hostname") for r in web_results],
            "elapsed_ms": elapsed_ms,
        },
        metadata={
            "web_search": True,
            "purpose": "product_qa",
            "category": category or "",
            "degraded": degraded,
            "count": len(web_results),
        },
        level="WARNING" if degraded else None,
    )

    web_candidates = web_results_to_candidates(web_results)
    merged = list(kb_candidates) + web_candidates
    if not merged:
        return {
            **no_evidence_fields(),
            "candidates": [],
            "top_chunks": [],
            "web_results": web_results,
            "web_search_degraded": degraded,
            "warnings": warnings,
        }
    return {
        "candidates": merged,
        "web_results": web_results,
        "web_search_degraded": degraded,
        "warnings": warnings,
    }


__all__ = ["run"]
