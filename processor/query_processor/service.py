"""Public entry points for the retrieval workflow.

Contract (``contracts/api.md`` §2.2 / ``contracts/data-model.md``)::

    from processor.query_processor.service import (
        answer_question, stream_answer, AnswerResult, Citation, RetrievalPipelineError,
    )

``answer_question`` and ``stream_answer`` share one implementation
(``answer_question`` simply consumes ``stream_answer``'s ``done.result``).
"""

from __future__ import annotations

import time
from typing import Any, Iterator

from config.settings import is_placeholder, settings
from utils.logger import get_logger

from . import compliance, observability
from . import dialogue
from .compliance import (
    ANSWER_SOURCES,
    LOGIN_REQUIRED_INTENTS,
    REFUSAL_TYPES,
    ensure_disclaimer,
    ensure_reminder,
    ensure_weather_disclaimer,
    login_required_fields,
)
from .errors import (
    CONFIG_ERROR,
    GENERATION_FAILED,
    INVALID_QUESTION,
    RetrievalPipelineError,
)
from .events import STAGE_MESSAGES
from .graph import run_graph
from .models import AnswerResult, Citation
from .nodes.c_retrieve import validate_filters
from .state import QueryState

logger = get_logger(__name__)

# Keys required at runtime for a retrieval-answer request (names only, never values).
REQUIRED_RUNTIME_KEYS: tuple[str, ...] = (
    "OPENAI_API_KEY",
    "MILVUS_URL",
    "MONGO_URL",
    "BGE_M3_PATH",
)

MAX_QUESTION_CHARS = 1000
MAX_ANSWER_TRACE_CHARS = 2000


def normalize_question(question: Any) -> str:
    """Collapse whitespace; require 1..1000 characters (``INVALID_QUESTION``)."""
    if not isinstance(question, str):
        raise RetrievalPipelineError(INVALID_QUESTION, "问题不能为空")
    normalized = " ".join(question.split())
    if not normalized:
        raise RetrievalPipelineError(INVALID_QUESTION, "问题不能为空")
    if len(normalized) > MAX_QUESTION_CHARS:
        raise RetrievalPipelineError(
            INVALID_QUESTION,
            f"问题过长（最多 {MAX_QUESTION_CHARS} 字符，当前 {len(normalized)} 字符）",
        )
    return normalized


def normalize_history(history: Any) -> list[dict]:
    """Keep well-formed ``{role: user|assistant, content: str}`` entries only."""
    if not isinstance(history, list):
        return []
    cleaned: list[dict] = []
    for item in history:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        content = item.get("content")
        if role not in ("user", "assistant"):
            continue
        if not isinstance(content, str) or not content.strip():
            continue
        cleaned.append({"role": role, "content": content})
    return cleaned


def trim_history(history: list[dict]) -> list[dict]:
    """Keep the most recent ``HISTORY_MAX_TURNS`` turns (= 2N messages)."""
    try:
        turns = max(0, int(settings.HISTORY_MAX_TURNS or 0))
    except (TypeError, ValueError):
        turns = 0
    max_messages = 2 * turns
    if max_messages <= 0:
        return []
    return history[-max_messages:]


def check_config() -> None:
    """Raise ``CONFIG_ERROR`` listing missing key names (never values)."""
    missing = [
        key
        for key in REQUIRED_RUNTIME_KEYS
        if is_placeholder(getattr(settings, key, ""))
    ]
    if missing:
        raise RetrievalPipelineError(CONFIG_ERROR, "缺少配置项：" + ", ".join(missing))


def _resolve_answer_source(state: dict[str, Any], *, refused: bool, intent: str, citations: list) -> str:
    """Contract v1.5: refusal → refusal; weather → weather; general/small_talk → general;
    product_qa → kb if any kb citation, web if only web citations, else kb."""
    if refused:
        return "refusal"
    raw = state.get("answer_source")
    if isinstance(raw, str) and raw in ANSWER_SOURCES:
        return raw
    if intent == "weather":
        return "weather"
    if intent in ("general_qa", "small_talk"):
        return "general"
    sources = {getattr(c, "source", "kb") for c in citations}
    if "kb" in sources:
        return "kb"
    if "web" in sources:
        return "web"
    return "kb"


def _finalize_answer_text(answer: str, answer_source: str) -> str:
    """Append the right closing block exactly once for the given answer_source."""
    if answer_source in ("handoff", "login_required"):
        return compliance.normalize_answer(answer)
    if answer_source == "weather":
        return compliance.normalize_answer(ensure_weather_disclaimer(answer))
    if answer_source == "general":
        return compliance.normalize_answer(ensure_reminder(answer))
    return compliance.normalize_answer(ensure_disclaimer(answer))


def _build_result(state: dict[str, Any], trace: observability.Trace, started: float) -> AnswerResult:
    refused = bool(state.get("refused"))
    refusal_type = state.get("refusal_type") if refused else None
    if refusal_type not in REFUSAL_TYPES:
        refusal_type = None
    citations = list(state.get("citations") or []) if not refused else []
    intent = str(state.get("intent") or "product_qa")
    answer_source = _resolve_answer_source(state, refused=refused, intent=intent, citations=citations)
    answer = str(state.get("answer") or "")
    # Final guard: every answer carries its closing block (disclaimer / general reminder /
    # weather disclaimer) exactly once.
    answer = _finalize_answer_text(answer, answer_source)
    latency_ms = int(round((time.perf_counter() - started) * 1000))
    raw_dialogue_state = state.get("dialogue_state")
    if isinstance(raw_dialogue_state, dict) and raw_dialogue_state:
        dialogue_state = dialogue.normalize_dialogue_state(raw_dialogue_state)
    else:
        dialogue_state = dialogue.empty_dialogue_state()
    queried_funds = [
        {
            "fund_code": str(item.get("fund_code") or ""),
            "product_name": str(item.get("product_name") or ""),
            "short_name": str(item.get("short_name") or ""),
        }
        for item in (state.get("queried_funds") or [])
        if isinstance(item, dict) and item.get("fund_code")
    ]
    emotion = str(state.get("emotion") or "neutral")
    if emotion not in ("neutral", "positive", "negative", "angry", "distress"):
        emotion = "neutral"
    login_required = bool(state.get("login_required"))
    return AnswerResult(
        answer=answer,
        refused=refused,
        refusal_type=refusal_type,
        citations=citations,
        rewritten_query=str(state.get("rewritten_query") or state.get("question") or ""),
        intent=intent,
        trace_id=trace.trace_id,
        latency_ms=latency_ms,
        model=str(state.get("model") or "rule"),
        answer_source=answer_source,
        dialogue_state=dialogue_state,
        queried_funds=queried_funds,
        emotion=emotion,
        handoff_suggested=bool(state.get("handoff_suggested")) and not login_required,
        handoff_requested=bool(state.get("handoff_requested")) and not login_required,
        login_required=login_required,
    )


def _normalize_custom_event(chunk: Any) -> dict | None:
    """Validate a raw node-emitted event before it reaches the consumer.

    ``meta`` / ``delta`` pass through unchanged. ``stage`` (contract v1.4) is a
    best-effort progress hint: only well-formed contract stages are forwarded,
    anything else is dropped silently so a malformed stage can never corrupt
    the ``meta`` / ``delta`` / ``done`` protocol.
    """
    if not isinstance(chunk, dict):
        return None
    kind = chunk.get("type")
    if kind in ("meta", "delta"):
        return chunk
    if kind == "stage":
        stage = chunk.get("stage")
        message = chunk.get("message")
        if stage in STAGE_MESSAGES and isinstance(message, str) and message:
            return {"type": "stage", "stage": stage, "message": message}
        return None
    return None


def _stream_impl(
    question: str,
    history: list[dict],
    filters: dict,
    user_id: str | None,
    conversation_id: str | None,
    web_search: bool,
    is_authenticated: bool,
    prepared: dialogue.PreparedTurn,
) -> Iterator[dict]:
    started = time.perf_counter()
    history_turns = len(history) // 2
    initial_v2_metadata = {
        "user_id": user_id,
        "session_id": conversation_id,
        "selected_products": list(prepared.selected_products),
        "slots": dict(prepared.dialogue_state.get("slots") or {}),
        "emotion": prepared.emotion,
        "handoff_suggested": bool(prepared.handoff_suggested),
        "handoff_requested": bool(prepared.handoff_requested),
        "queried_funds": list(prepared.queried_funds),
        "raw_question": question,
        "normalized_question": question,
        "rewritten_query": question,
        "rewrite_reason": "",
        "rewrite_skipped": False,
        "login_required": False,
    }
    trace = observability.start_trace(
        question=question,
        filters=filters,
        history_turns=history_turns,
        user_id=user_id,
        conversation_id=conversation_id,
        web_search=web_search,
        metadata=initial_v2_metadata,
    )

    shortcut_intent = (
        str(prepared.shortcut_state.get("intent") or "product_qa")
        if prepared.shortcut
        else ""
    )
    if (
        prepared.shortcut
        and not is_authenticated
        and shortcut_intent in LOGIN_REQUIRED_INTENTS
    ):
        gate_fields = login_required_fields(
            shortcut_intent,
            str(prepared.shortcut_state.get("normalized_question") or question),
        )
        merged = {
            "question": question,
            "history": history,
            "filters": filters,
            "user_id": user_id,
            "conversation_id": conversation_id,
            "web_search": web_search,
            "warnings": [],
            "trace": trace,
            **prepared.shortcut_state,
            **gate_fields,
            "dialogue_state": prepared.dialogue_state,
            "queried_funds": [],
            "emotion": prepared.emotion,
            "handoff_suggested": False,
            "handoff_requested": False,
        }
        result = _build_result(merged, trace, started)
        trace.set_metadata(
            **{
                **initial_v2_metadata,
                "rewritten_query": result.rewritten_query,
                "rewrite_reason": "fallback",
                "rewrite_skipped": True,
                "intent": result.intent,
                "refused": False,
                "refusal_type": None,
                "answer_source": result.answer_source,
                "login_required": True,
                "citations_count": 0,
            }
        )
        trace.finish(
            output={
                "answer": result.answer[:MAX_ANSWER_TRACE_CHARS],
                "refused": False,
                "refusal_type": None,
                "answer_source": result.answer_source,
            },
            metadata={
                "login_required": True,
                "raw_question": question,
                "normalized_question": result.rewritten_query,
                "rewritten_query": result.rewritten_query,
                "rewrite_reason": "fallback",
                "rewrite_skipped": True,
            },
        )
        yield {
            "type": "meta",
            "intent": result.intent,
            "rewritten_query": result.rewritten_query or question,
            "refused": False,
        }
        yield {"type": "delta", "text": result.answer}
        yield {"type": "done", "result": result}
        return

    if prepared.shortcut:
        shortcut_state = dict(prepared.shortcut_state)
        intent = str(shortcut_state.get("intent") or "product_qa")
        merged = {
            "question": question,
            "history": history,
            "filters": filters,
            "user_id": user_id,
            "conversation_id": conversation_id,
            "web_search": web_search,
            "warnings": [],
            "trace": trace,
            **shortcut_state,
            "dialogue_state": prepared.dialogue_state,
            "queried_funds": prepared.queried_funds,
            "emotion": prepared.emotion,
            "handoff_suggested": prepared.handoff_suggested,
            "handoff_requested": prepared.handoff_requested,
        }
        result = _build_result(merged, trace, started)
        trace.set_metadata(
            **{
                **initial_v2_metadata,
                "rewritten_query": result.rewritten_query,
                "rewrite_reason": "fallback",
                "rewrite_skipped": True,
                "intent": result.intent,
                "refused": result.refused,
                "refusal_type": result.refusal_type,
                "answer_source": result.answer_source,
                "citations_count": 0,
            }
        )
        trace.finish(
            output={
                "answer": result.answer[:MAX_ANSWER_TRACE_CHARS],
                "refused": result.refused,
                "refusal_type": result.refusal_type,
                "answer_source": result.answer_source,
            },
            metadata={
                "slots": dict(result.dialogue_state.get("slots") or {}),
                "queried_funds": list(result.queried_funds),
                "emotion": result.emotion,
                "handoff_suggested": result.handoff_suggested,
                "handoff_requested": result.handoff_requested,
                "raw_question": question,
                "normalized_question": question,
                "rewritten_query": result.rewritten_query,
                "rewrite_reason": "fallback",
                "rewrite_skipped": True,
            },
        )
        yield {
            "type": "meta",
            "intent": result.intent,
            "rewritten_query": result.rewritten_query or question,
            "refused": result.refused,
        }
        if result.intent == "handoff":
            yield {
                "type": "stage",
                "stage": "handoff",
                "message": STAGE_MESSAGES["handoff"],
            }
        else:
            if result.intent == "weather":
                yield {
                    "type": "stage",
                    "stage": "weather",
                    "message": STAGE_MESSAGES["weather"],
                }
            yield {"type": "delta", "text": result.answer}
        yield {"type": "done", "result": result}
        return

    initial_state: QueryState = {
        "question": prepared.graph_question,
        "raw_question": question,
        "history": history,
        "filters": filters,
        "user_id": user_id,
        "conversation_id": conversation_id,
        "web_search": web_search,
        "is_authenticated": is_authenticated,
        "warnings": [],
        "trace": trace,
        "selected_products": list(prepared.selected_products),
        "dialogue_state": prepared.dialogue_state,
        "queried_funds": list(prepared.queried_funds),
        "emotion": prepared.emotion,
        "handoff_suggested": prepared.handoff_suggested,
        "handoff_requested": prepared.handoff_requested,
        "slots": dict(prepared.dialogue_state.get("slots") or {}),
    }
    merged: dict[str, Any] = dict(initial_state)

    try:
        for mode, chunk in run_graph(initial_state):
            if mode == "custom":
                event = _normalize_custom_event(chunk)
                if event is not None:
                    yield event
            elif mode == "updates":
                if isinstance(chunk, dict):
                    for update in chunk.values():
                        if isinstance(update, dict):
                            merged.update(update)
    except RetrievalPipelineError as exc:
        trace.finish_error(exc.code, exc.message)
        raise
    except Exception as exc:  # noqa: BLE001 - unexpected bug: still close the trace
        trace.finish_error("UNEXPECTED_ERROR", f"{type(exc).__name__}: {exc}")
        raise

    v2_fields = dialogue.finalize_turn(
        prepared,
        intent=str(merged.get("intent") or "product_qa"),
        refused=bool(merged.get("refused")),
        refusal_type=merged.get("refusal_type"),
        normalized_question=merged.get("normalized_question"),
        intent_slots=merged.get("slots"),
        intent_emotion=merged.get("intent_emotion"),
        intent_confidence=merged.get("intent_confidence"),
    )
    if merged.get("handoff_requested"):
        v2_fields["handoff_requested"] = True
    merged.update(v2_fields)
    result = _build_result(merged, trace, started)

    top_chunks = [c for c in (merged.get("top_chunks") or []) if isinstance(c, dict)]
    web_results = [r for r in (merged.get("web_results") or []) if isinstance(r, dict)]
    trace_metadata = {
        "rewritten_query": result.rewritten_query,
        "intent": result.intent,
        "refused": result.refused,
        "refusal_type": result.refusal_type,
        "answer_source": result.answer_source,
        "login_required": result.login_required,
        "citations_count": len(result.citations),
        "chunk_ids": [str(c.get("chunk_id") or "") for c in top_chunks if c.get("chunk_id")],
        "rerank_scores": [float(c.get("score") or 0.0) for c in top_chunks if c.get("source", "kb") == "kb"],
        "citation_chunk_ids": [c.chunk_id for c in result.citations if c.chunk_id],
        # v1.5 external tools: flags / counts / degradation
        "web_search": bool(web_search),
        "web_results_count": len(web_results),
        "web_citations_count": sum(1 for c in result.citations if c.source == "web"),
        "user_id": user_id,
        "session_id": conversation_id,
        "selected_products": list(prepared.selected_products),
        "slots": dict(result.dialogue_state.get("slots") or {}),
        "emotion": result.emotion,
        "handoff_suggested": result.handoff_suggested,
        "handoff_requested": result.handoff_requested,
        "queried_funds": list(result.queried_funds),
        "raw_question": str(merged.get("raw_question") or question),
        "normalized_question": str(merged.get("normalized_question") or question),
        "rewrite_reason": str(merged.get("rewrite_reason") or "fallback"),
        "rewrite_skipped": bool(merged.get("rewrite_skipped")),
        "intent_confidence": merged.get("intent_confidence"),
        "safety_flags": list(merged.get("safety_flags") or []),
    }
    if merged.get("web_search_degraded") is not None:
        trace_metadata["web_search_degraded"] = bool(merged.get("web_search_degraded"))
    if merged.get("weather_status") is not None:
        trace_metadata["weather_status"] = merged.get("weather_status")
        trace_metadata["weather_provider"] = merged.get("weather_provider")
        trace_metadata["weather_city"] = merged.get("weather_city")
    if merged.get("matched_products"):
        trace_metadata["matched_products"] = list(merged.get("matched_products") or [])
        trace_metadata["product_filter_alias_used"] = bool(merged.get("alias_used"))
        trace_metadata["soft_filter_merged"] = bool(merged.get("soft_filter_merged"))
        trace_metadata["recall_expanded"] = bool(merged.get("expansion_phrases"))
    trace_metadata["warnings"] = [str(w) for w in (merged.get("warnings") or [])]
    if merged.get("rerank_degraded"):
        trace_metadata["rerank_degraded"] = True
    trace.finish(
        output={
            "answer": result.answer[:MAX_ANSWER_TRACE_CHARS],
            "refused": result.refused,
            "refusal_type": result.refusal_type,
            "answer_source": result.answer_source,
        },
        metadata=trace_metadata,
    )
    yield {"type": "done", "result": result}


def stream_answer(
    question: str,
    history: list[dict] | None = None,
    filters: dict | None = None,
    user_id: str | None = None,
    conversation_id: str | None = None,
    web_search: bool = False,
    selected_products: list[str] | None = None,
    dialogue_state: dict | None = None,
    is_authenticated: bool = True,
) -> Iterator[dict]:
    """Stream ``meta`` → ``stage``* → ``delta``* → ``done`` events (contract v2.0).

    Events: ``meta`` (first) → ``stage`` (0–5 best-effort progress hints:
    ``retrieving`` / ``reranking`` / ``generating`` / ``web_search`` /
    ``weather``, between ``meta`` and the first ``delta``) → ``delta``* →
    ``done`` (last, carries ``AnswerResult`` with ``answer_source``).
    ``web_search`` is a request-level flag (not persisted). Question / filter /
    config validation happens eagerly (before the iterator is returned) and
    raises ``RetrievalPipelineError``.
    """
    normalized_question = normalize_question(question)
    history_list = normalize_history(history)
    trimmed_history = trim_history(history_list)
    prepared = dialogue.prepare_turn(
        normalized_question,
        history=trimmed_history,
        selected_products=selected_products,
        dialogue_state=dialogue_state,
    )
    # Keyword handoff is the absolute first branch: it even succeeds while
    # retrieval/model configuration is unavailable.
    validated_filters = {} if prepared.handoff_requested else validate_filters(filters)
    if not prepared.shortcut:
        check_config()
    return _stream_impl(
        normalized_question,
        trimmed_history,
        validated_filters,
        str(user_id) if user_id is not None else None,
        str(conversation_id) if conversation_id is not None else None,
        bool(web_search),
        bool(is_authenticated),
        prepared,
    )


def answer_question(
    question: str,
    history: list[dict] | None = None,
    filters: dict | None = None,
    user_id: str | None = None,
    conversation_id: str | None = None,
    web_search: bool = False,
    selected_products: list[str] | None = None,
    dialogue_state: dict | None = None,
    is_authenticated: bool = True,
) -> AnswerResult:
    """Non-streaming convenience wrapper returning ``stream_answer``'s ``done.result``."""
    result: AnswerResult | None = None
    for event in stream_answer(
        question,
        history=history,
        filters=filters,
        user_id=user_id,
        conversation_id=conversation_id,
        web_search=web_search,
        selected_products=selected_products,
        dialogue_state=dialogue_state,
        is_authenticated=is_authenticated,
    ):
        if event.get("type") == "done":
            result = event.get("result")
    if result is None:  # pragma: no cover - graph always yields done on success
        raise RetrievalPipelineError(GENERATION_FAILED, "工作流未产出最终结果")
    return result


__all__ = [
    "AnswerResult",
    "Citation",
    "RetrievalPipelineError",
    "answer_question",
    "stream_answer",
]
