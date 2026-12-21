"""Node f: streaming answer generation via ``utils.llm_utils.stream_chat``.

Every non-empty delta is forwarded immediately as a ``delta`` event and
accumulated; the raw accumulated text is handed to the compliance node.
Stream failure / mid-stream interruption / empty output → ``GENERATION_FAILED``
(partial deltas already emitted are not retracted).
"""

from __future__ import annotations

import time

from config.settings import settings
from utils.llm_utils import stream_chat
from utils.logger import get_logger

from ..errors import GENERATION_FAILED, RetrievalPipelineError
from ..events import emit_delta, emit_stage
from ..observability import Trace
from ..prompts.answer_prompt import build_answer_messages
from ..state import QueryState

logger = get_logger(__name__)

MAX_ANSWER_TOKENS = 900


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
    parts: list[str] = []
    delta_count = 0
    try:
        for piece in stream_chat(
            messages,
            model=settings.LLM_MODEL_ANSWER,
            temperature=settings.LLM_TEMPERATURE,
            max_tokens=MAX_ANSWER_TOKENS,
        ):
            if not piece:
                continue
            parts.append(piece)
            delta_count += 1
            emit_delta(piece)
    except RetrievalPipelineError:
        raise
    except Exception as exc:  # noqa: BLE001 - stream failure / interruption
        elapsed = int((time.perf_counter() - started) * 1000)
        logger.warning("流式生成失败: %s", type(exc).__name__)
        span.end(
            output={"error": type(exc).__name__, "delta_count": delta_count, "elapsed_ms": elapsed},
            level="ERROR",
            status_message=GENERATION_FAILED,
        )
        raise RetrievalPipelineError(
            GENERATION_FAILED, f"生成失败：{type(exc).__name__}: {exc}"
        ) from exc

    text = "".join(parts)
    elapsed = int((time.perf_counter() - started) * 1000)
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
