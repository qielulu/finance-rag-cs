"""Node g: deterministic citation validation/renumbering + disclaimer + compliance.

Zero valid citations → the whole answer is replaced with the no-evidence
refusal (``done.result`` carries the replacement; already-emitted deltas are
not retracted). Otherwise citations are rebuilt 1..m from the cited top chunks.
"""

from __future__ import annotations

from config.settings import settings

from ..compliance import finalize_generated_answer, no_evidence_fields
from ..observability import Trace
from ..state import QueryState


def run(state: QueryState) -> dict:
    raw_answer = state.get("llm_answer") or ""
    top_chunks = state.get("top_chunks") or []
    trace: Trace = state.get("trace") or Trace.disabled()
    warnings = list(state.get("warnings") or [])

    span = trace.span(
        "compliance",
        input={"answer_chars": len(raw_answer), "num_chunks": len(top_chunks)},
    )
    finalized = finalize_generated_answer(raw_answer, top_chunks)
    if finalized is None:
        span.end(output={"valid_citations": 0, "replaced": True})
        trace.set_metadata(refused=True, refusal_type="no_evidence", citations_count=0)
        return {**no_evidence_fields(), "warnings": warnings}

    answer, citations = finalized
    span.end(
        output={
            "valid_citations": len(citations),
            "replaced": False,
            "chunk_ids": [c.chunk_id for c in citations],
            "answer_chars": len(answer),
        }
    )
    trace.set_metadata(refused=False, refusal_type=None, citations_count=len(citations))
    return {
        "answer": answer,
        "refused": False,
        "refusal_type": None,
        "citations": citations,
        "intent": "product_qa",
        "model": settings.LLM_MODEL_ANSWER,
        "warnings": warnings,
    }


__all__ = ["run"]
