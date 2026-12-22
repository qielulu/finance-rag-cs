"""Node f: streaming answer generation via ``utils.llm_utils.stream_chat``.

Every non-empty delta is checked by the incremental output guard (O3, contract
v1.6 §3.5) *before* it is appended and forwarded: clean pieces are emitted as
``delta`` events and accumulated; a piece that makes the accumulated candidate
violate the guard is neither emitted nor kept, the stream is closed and the
node returns the final refusal / safe reply directly (``guard_aborted=True``),
bypassing ``g_compliance``. ``llm_answer`` is empty on early stop.
Stream failure / mid-stream interruption / empty output → ``GENERATION_FAILED``
(partial deltas already emitted are not retracted).
"""

from __future__ import annotations

import time

from config.settings import settings
from utils.llm_utils import stream_chat
from utils.logger import get_logger

from ..compliance import (
    build_rule_answer,
    ensure_disclaimer,
    get_refusal_advice_text,
    get_refusal_guarantee_text,
    normalize_answer,
)
from ..errors import GENERATION_FAILED, RetrievalPipelineError
from ..events import emit_delta, emit_stage
from ..observability import Trace
from ..output_guard import SAFE_REPLY_TEXT
from ..prompts.answer_prompt import build_answer_messages
from ..state import QueryState
from ..stream_guard import consume_guarded

logger = get_logger(__name__)

MAX_ANSWER_TOKENS = 900


def _guard_abort_update(
    *,
    violation: str,
    intent: str,
    warnings: list[str],
) -> dict:
    """Final state update for an early-stopped product_qa answer.

    Fields mirror the corresponding ``g_compliance`` branch item by item; the
    violating prefix is never stored (``llm_answer=""``).
    """
    warnings.append(f"output_guard_early:{violation}")
    if violation == "guarantee":
        return {
            "answer": build_rule_answer(get_refusal_guarantee_text()),
            "refused": True,
            "refusal_type": "return_guarantee",
            "citations": [],
            "intent": intent,
            "answer_source": "refusal",
            "model": "rule",
            "llm_answer": "",
            "guard_aborted": True,
            "warnings": warnings,
        }
    if violation == "advice":
        return {
            "answer": build_rule_answer(get_refusal_advice_text()),
            "refused": True,
            "refusal_type": "investment_advice",
            "citations": [],
            "intent": intent,
            "answer_source": "refusal",
            "model": "rule",
            "llm_answer": "",
            "guard_aborted": True,
            "warnings": warnings,
        }
    return {
        "answer": normalize_answer(ensure_disclaimer(SAFE_REPLY_TEXT)),
        "refused": False,
        "refusal_type": None,
        "citations": [],
        "intent": intent,
        "answer_source": "refusal",
        "model": settings.LLM_MODEL_ANSWER,
        "llm_answer": "",
        "guard_aborted": True,
        "warnings": warnings,
    }


def run(state: QueryState) -> dict:
    top_chunks = state.get("top_chunks") or []
    rewritten_query = state.get("rewritten_query") or state.get("question") or ""
    trace: Trace = state.get("trace") or Trace.disabled()
    warnings = list(state.get("warnings") or [])

    # Progress hint (contract v1.4): best-effort, emitted before the stream call
    # so it always precedes the first ``delta``.
    try:
        emit_stage("generating")
    except Exception:  # noqa: BLE001 - stage progress must never break the pipeline
        pass

    messages = build_answer_messages(rewritten_query, top_chunks)
    span = trace.span(
        "generation",
        input={
            "model": settings.LLM_MODEL_ANSWER,
            "context_chunks": len(top_chunks),
            "query": rewritten_query,
        },
        metadata={"model": settings.LLM_MODEL_ANSWER},
        as_type="generation",
        model=settings.LLM_MODEL_ANSWER,
    )

    started = time.perf_counter()
    outcome = None
    try:
        stream = stream_chat(
            messages,
            model=settings.LLM_MODEL_ANSWER,
            temperature=settings.LLM_TEMPERATURE,
            max_tokens=MAX_ANSWER_TOKENS,
        )
        outcome = consume_guarded(stream, emit_delta)
    except RetrievalPipelineError:
        raise
    except Exception as exc:  # noqa: BLE001 - stream failure / interruption
        elapsed = int((time.perf_counter() - started) * 1000)
        logger.warning("流式生成失败: %s", type(exc).__name__)
        span.end(
            output={
                "error": type(exc).__name__,
                "delta_count": outcome.delta_count if outcome is not None else 0,
                "elapsed_ms": elapsed,
            },
            level="ERROR",
            status_message=GENERATION_FAILED,
        )
        raise RetrievalPipelineError(
            GENERATION_FAILED, f"生成失败：{type(exc).__name__}: {exc}"
        ) from exc

    elapsed = int((time.perf_counter() - started) * 1000)
    if outcome.violation is not None:
        violation = outcome.violation
        logger.warning(
            "流式输出守卫早停: violation=%s delta_count=%d elapsed_ms=%d",
            violation,
            outcome.delta_count,
            elapsed,
        )
        span.end(
            output={
                "guard": violation,
                "aborted": True,
                "delta_count": outcome.delta_count,
                "elapsed_ms": elapsed,
            },
            level="ERROR",
        )
        if violation == "guarantee":
            trace.set_metadata(
                guard_aborted=True,
                refused=True,
                refusal_type="return_guarantee",
                citations_count=0,
                answer_source="refusal",
            )
        elif violation == "advice":
            trace.set_metadata(
                guard_aborted=True,
                refused=True,
                refusal_type="investment_advice",
                citations_count=0,
                answer_source="refusal",
            )
        else:
            trace.set_metadata(
                guard_aborted=True,
                refused=False,
                refusal_type=None,
                citations_count=0,
                answer_source="refusal",
            )
        return _guard_abort_update(
            violation=violation,
            intent=str(state.get("intent") or "product_qa"),
            warnings=warnings,
        )

    text = outcome.text
    delta_count = outcome.delta_count
    if not text.strip():
        span.end(
            output={"error": "empty_output", "delta_count": delta_count, "elapsed_ms": elapsed},
            level="ERROR",
            status_message=GENERATION_FAILED,
        )
        raise RetrievalPipelineError(GENERATION_FAILED, "生成失败：模型未返回内容")

    span.end(
        output={"answer_chars": len(text), "delta_count": delta_count, "elapsed_ms": elapsed},
        metadata={"model": settings.LLM_MODEL_ANSWER, "elapsed_ms": elapsed},
    )
    return {"llm_answer": text, "warnings": warnings}


__all__ = ["MAX_ANSWER_TOKENS", "run"]
