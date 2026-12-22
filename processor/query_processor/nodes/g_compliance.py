"""Node g: deterministic citation validation/renumbering + disclaimer + output guard (contract v1.5).

- Zero valid citations → the whole answer is replaced with the no-evidence
  refusal (``answer_source="refusal"``; already-emitted deltas are not retracted).
- Otherwise citations are rebuilt 1..m from the cited top chunks, supporting
  mixed KB (``source="kb"``) and web (``source="web"``) citations. The
  disclaimer (``DISCLAIMER_TEXT``) applies to product_qa answers as before.
- v1.5 output guard: a generated answer leaking prompts/secrets or containing
  prohibited recommendation / return-guarantee statements is replaced with the
  corresponding standard refusal or a safe reply.
"""

from __future__ import annotations

from config.settings import settings

from ..compliance import (
    answer_source_from_citations,
    build_rule_answer,
    ensure_disclaimer,
    finalize_generated_answer,
    get_refusal_advice_text,
    get_refusal_guarantee_text,
    no_evidence_fields,
    normalize_answer,
)
from ..observability import Trace
from ..output_guard import SAFE_REPLY_TEXT, inspect_output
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
        trace.set_metadata(refused=True, refusal_type="no_evidence", citations_count=0, answer_source="refusal")
        return {**no_evidence_fields(), "warnings": warnings}

    answer, citations = finalized

    violation = inspect_output(answer)
    if violation == "guarantee":
        warnings.append("output_guard:guarantee")
        span.end(output={"valid_citations": len(citations), "replaced": True, "guard": violation})
        trace.set_metadata(refused=True, refusal_type="return_guarantee", citations_count=0, answer_source="refusal")
        return {
            "answer": build_rule_answer(get_refusal_guarantee_text()),
            "refused": True,
            "refusal_type": "return_guarantee",
            "citations": [],
            "intent": "product_qa",
            "answer_source": "refusal",
            "model": "rule",
            "warnings": warnings,
        }
    if violation == "advice":
        warnings.append("output_guard:advice")
        span.end(output={"valid_citations": len(citations), "replaced": True, "guard": violation})
        trace.set_metadata(refused=True, refusal_type="investment_advice", citations_count=0, answer_source="refusal")
        return {
            "answer": build_rule_answer(get_refusal_advice_text()),
            "refused": True,
            "refusal_type": "investment_advice",
            "citations": [],
            "intent": "product_qa",
            "answer_source": "refusal",
            "model": "rule",
            "warnings": warnings,
        }
    if violation == "leak":
        warnings.append("output_guard:leak")
        span.end(output={"valid_citations": 0, "replaced": True, "guard": violation})
        trace.set_metadata(refused=False, refusal_type=None, citations_count=0, answer_source="refusal")
        return {
            "answer": normalize_answer(ensure_disclaimer(SAFE_REPLY_TEXT)),
            "refused": False,
            "refusal_type": None,
            "citations": [],
            "intent": "product_qa",
            "answer_source": "refusal",
            "model": settings.LLM_MODEL_ANSWER,
            "warnings": warnings,
        }

    answer_source = answer_source_from_citations(citations, refused=False)
    span.end(
        output={
            "valid_citations": len(citations),
            "replaced": False,
            "chunk_ids": [c.chunk_id for c in citations if c.chunk_id],
            "web_citations": sum(1 for c in citations if c.source == "web"),
            "answer_source": answer_source,
            "answer_chars": len(answer),
        }
    )
    trace.set_metadata(refused=False, refusal_type=None, citations_count=len(citations), answer_source=answer_source)
    return {
        "answer": answer,
        "refused": False,
        "refusal_type": None,
        "citations": citations,
        "intent": "product_qa",
        "answer_source": answer_source,
        "model": settings.LLM_MODEL_ANSWER,
        "warnings": warnings,
    }


__all__ = ["run"]
