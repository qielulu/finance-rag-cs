"""Node d: DashScope TextReRank precision rerank with RRF fallback.

Documents are truncated to 2000 chars before calling ``utils.rerank_utils.rerank``.
Any failure (call error, parse error, empty result) degrades to the top-N
candidates ordered by ``rrf_score`` with ``score = rrf_score``; never raises.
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


def rerank_candidates(query: str, candidates: list[dict]) -> tuple[list[dict], bool]:
    """Return ``(top_chunks, degraded)``; ``top_chunks`` carry ``score``."""
    top_n = max(1, min(int(settings.RERANK_TOP_N), len(candidates)))
    documents = [str(c.get("text") or "")[:MAX_DOC_CHARS] for c in candidates]
    try:
        raw = rerank(
            query=query,
            documents=documents,
            top_n=top_n,
            instruct=settings.TEXT_RERANK_INSTRUCT,
        )
        if not raw:
            raise RuntimeError("rerank 返回空结果")
        top: list[dict] = []
        seen: set[int] = set()
        for item in raw:
            if not isinstance(item, dict):
                raise ValueError("rerank 结果项不是 dict")
            idx = int(item["index"])
            score = float(item["relevance_score"])
            if idx < 0 or idx >= len(candidates):
                raise ValueError(f"rerank 返回越界 index={idx}")
            if idx in seen:
                continue
            seen.add(idx)
            chunk = dict(candidates[idx])
            chunk["score"] = score
            chunk["rerank_score"] = score
            top.append(chunk)
        if not top:
            raise RuntimeError("rerank 结果无有效条目")
        # Sort by relevance desc; on equal scores KB original text ranks before web results.
        top.sort(
            key=lambda c: (
                -float(c.get("score") or 0.0),
                0 if (c.get("source") or "kb") == "kb" else 1,
            )
        )
        return top[:top_n], False
    except Exception as exc:  # noqa: BLE001 - degrade to RRF order
        logger.warning("精排失败，降级为 RRF 前 %s: %s", settings.RERANK_TOP_N, type(exc).__name__)
        ordered = sorted(
            enumerate(candidates),
            key=lambda pair: (-float(pair[1].get("rrf_score") or 0.0), pair[0]),
        )
        fallback: list[dict] = []
        for _, cand in ordered[:top_n]:
            chunk = dict(cand)
            chunk["score"] = float(cand.get("rrf_score") or 0.0)
            chunk["rerank_score"] = None
            fallback.append(chunk)
        return fallback, True


def run(state: QueryState) -> dict:
    candidates = state.get("candidates") or []
    query = state.get("rewritten_query") or state.get("question") or ""
    trace: Trace = state.get("trace") or Trace.disabled()
    warnings = list(state.get("warnings") or [])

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
    span = trace.span(
        "rerank",
        input={
            "query": query,
            "candidates": len(candidates),
            "top_n": top_n,
            "model": settings.TEXT_RERANK_MODEL,
        },
    )
    top_chunks, degraded = rerank_candidates(query, candidates)
    if degraded:
        warnings.append("rerank_degraded")
    span.end(
        output={
            "returned": len(top_chunks),
            "degraded": degraded,
            "scores": [round(float(c.get("score") or 0.0), 6) for c in top_chunks],
            "chunk_ids": [c.get("chunk_id") for c in top_chunks],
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


__all__ = ["MAX_DOC_CHARS", "rerank_candidates", "run"]
