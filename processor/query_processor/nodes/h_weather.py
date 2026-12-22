"""Node h (v1.5): weather tool node.

Calls ``utils.weather_utils.get_weather_answer(question)`` (Open-Meteo primary +
wttr.in city-level fallback; deterministic template). Emits the best-effort
``weather`` stage before the call, records the ``weather_tool`` trace span
(city / dates / status / provider / elapsed) and streams the deterministic
answer as one delta.

Weather-tool failures never raise infrastructure errors: the node returns a
weather explanation text with ``answer_source="weather"``, ``refused=False``.
"""

from __future__ import annotations

import time

from utils.logger import get_logger
from utils.weather_utils import WEATHER_DISCLAIMER, get_weather_answer

from ..compliance import (
    build_weather_citations,
    ensure_weather_disclaimer,
    normalize_answer,
)
from ..events import emit_delta, emit_stage
from ..observability import Trace
from ..state import QueryState

logger = get_logger(__name__)


def _fallback_answer() -> str:
    return normalize_answer(
        ensure_weather_disclaimer(f"抱歉，暂时无法获取天气信息，请稍后再试。\n\n{WEATHER_DISCLAIMER}")
    )


def run(state: QueryState) -> dict:
    question = state.get("rewritten_query") or state.get("question") or ""
    trace: Trace = state.get("trace") or Trace.disabled()
    warnings = list(state.get("warnings") or [])

    # meta was already emitted by the forced rewrite node.
    try:
        emit_stage("weather")
    except Exception:  # noqa: BLE001 - stage progress must never break the pipeline
        pass

    span = trace.span("weather_tool", input={"question": question})
    started = time.perf_counter()
    try:
        result = get_weather_answer(question)
        if not isinstance(result, dict):
            raise ValueError("weather result is not a dict")
    except Exception as exc:  # noqa: BLE001 - weather failure must not raise infra errors
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        logger.warning("天气工具调用失败: %s", type(exc).__name__)
        warnings.append("weather_tool_failed")
        span.end(
            output={"status": "error", "elapsed_ms": elapsed_ms, "citations": 0},
            metadata={"status": "error", "city": None, "dates": [], "provider": None, "elapsed_ms": elapsed_ms},
            level="ERROR",
            status_message="weather_tool_error",
        )
        answer = _fallback_answer()
        trace.set_metadata(answer_source="weather", weather_status="error", weather_provider=None, weather_city=None)
        emit_delta(answer)
        return {
            "intent": "weather",
            "rewritten_query": question,
            "answer": answer,
            "refused": False,
            "refusal_type": None,
            "citations": [],
            "answer_source": "weather",
            "model": "rule",
            "weather_status": "error",
            "weather_provider": None,
            "weather_city": None,
            "warnings": warnings,
        }

    elapsed_ms = int((time.perf_counter() - started) * 1000)
    status = str(result.get("status") or "ok")
    location = result.get("location") or {}
    days = result.get("days") or []
    provider = result.get("provider")
    raw_citations = result.get("citations") or []
    citations = build_weather_citations(raw_citations)
    answer = normalize_answer(ensure_weather_disclaimer(str(result.get("answer") or "")))

    span.end(
        output={
            "status": status,
            "provider": provider,
            "days": len(days),
            "citations": len(citations),
            "elapsed_ms": elapsed_ms,
        },
        metadata={
            "status": status,
            "city": location.get("city"),
            "district": location.get("district"),
            "dates": [str(d.get("date") or "") for d in days if isinstance(d, dict)],
            "provider": provider,
            "elapsed_ms": elapsed_ms,
        },
        level="WARNING" if status not in ("ok",) else None,
    )
    trace.set_metadata(
        answer_source="weather",
        weather_status=status,
        weather_provider=provider,
        weather_city=location.get("city"),
    )
    emit_delta(answer)
    return {
        "intent": "weather",
        "rewritten_query": question,
        "answer": answer,
        "refused": False,
        "refusal_type": None,
        "citations": citations,
        "answer_source": "weather",
        "model": "rule",
        "weather_status": status,
        "weather_provider": provider,
        "weather_city": location.get("city"),
        "warnings": warnings,
    }


__all__ = ["run"]
