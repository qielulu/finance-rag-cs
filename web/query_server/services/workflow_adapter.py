"""Adapter between the web service and the real or mock answer workflow."""

from __future__ import annotations

import copy
import inspect
from dataclasses import dataclass, field
from typing import Any, Iterator

from config.settings import settings


@dataclass(slots=True)
class CitationView:
    index: int
    source: str = "kb"
    chunk_id: str | None = None
    doc_id: str | None = None
    filename: str = ""
    title: str = ""
    product_name: str = ""
    product_type: str = ""
    risk_level: str = ""
    section_path: str = ""
    snippet: str = ""
    score: float | None = None
    url: str | None = None
    hostname: str | None = None
    provider: str | None = None


@dataclass(slots=True)
class AnswerResultView:
    answer: str
    refused: bool
    refusal_type: str | None
    citations: list[CitationView]
    rewritten_query: str
    intent: str
    trace_id: str | None
    latency_ms: int
    model: str
    answer_source: str = "kb"
    dialogue_state: dict[str, Any] = field(default_factory=dict)
    queried_funds: list[dict[str, str]] = field(default_factory=list)
    emotion: str = "neutral"
    handoff_suggested: bool = False
    handoff_requested: bool = False
    login_required: bool = False


def _read(obj: Any, name: str, default: Any = None) -> Any:
    """Read an attribute without depending on a workflow implementation class."""
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _text(value: Any) -> str:
    return "" if value is None else str(value)


def _optional_text(value: Any) -> str | None:
    return None if value is None else str(value)


def _optional_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _citation_source(value: Any) -> str:
    source = _text(value).strip().lower()
    return source if source in {"kb", "web", "weather"} else "kb"


def _answer_source(value: Any, refused: bool) -> str:
    source = _text(value).strip().lower()
    if source in {
        "kb",
        "web",
        "weather",
        "general",
        "refusal",
        "handoff",
        "login_required",
    }:
        return source
    return "refusal" if refused else "kb"


def _convert_citation(citation: Any) -> CitationView:
    return CitationView(
        index=int(_read(citation, "index", 0) or 0),
        source=_citation_source(_read(citation, "source", "kb")),
        chunk_id=_optional_text(_read(citation, "chunk_id", None)),
        doc_id=_optional_text(_read(citation, "doc_id", None)),
        filename=_text(_read(citation, "filename", "")),
        title=_text(_read(citation, "title", "")),
        product_name=_text(_read(citation, "product_name", "")),
        product_type=_text(_read(citation, "product_type", "")),
        risk_level=_text(_read(citation, "risk_level", "")),
        section_path=_text(_read(citation, "section_path", "")),
        snippet=_text(_read(citation, "snippet", "")),
        score=_optional_float(_read(citation, "score", None)),
        url=_optional_text(_read(citation, "url", None)),
        hostname=_optional_text(_read(citation, "hostname", None)),
        provider=_optional_text(_read(citation, "provider", None)),
    )


def _convert_result(result: Any) -> AnswerResultView:
    citations = _read(result, "citations", []) or []
    refused = bool(_read(result, "refused", False))
    return AnswerResultView(
        answer=_text(_read(result, "answer", "")),
        refused=refused,
        refusal_type=_read(result, "refusal_type", None),
        citations=[_convert_citation(item) for item in citations],
        rewritten_query=_text(_read(result, "rewritten_query", "")),
        intent=_text(_read(result, "intent", "product_qa")) or "product_qa",
        trace_id=_read(result, "trace_id", None),
        latency_ms=int(_read(result, "latency_ms", 0) or 0),
        model=_text(_read(result, "model", "")),
        answer_source=_answer_source(_read(result, "answer_source", None), refused),
        dialogue_state=copy.deepcopy(_read(result, "dialogue_state", {}) or {}),
        queried_funds=_convert_queried_funds(
            _read(result, "queried_funds", []) or []
        ),
        emotion=_emotion(_read(result, "emotion", "neutral")),
        handoff_suggested=bool(_read(result, "handoff_suggested", False)),
        handoff_requested=bool(_read(result, "handoff_requested", False)),
        login_required=bool(_read(result, "login_required", False)),
    )


def _emotion(value: Any) -> str:
    emotion = _text(value).strip().lower()
    return (
        emotion
        if emotion in {"neutral", "positive", "negative", "angry", "distress"}
        else "neutral"
    )


def _convert_queried_funds(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    funds: list[dict[str, str]] = []
    seen: set[str] = set()
    for raw in value:
        if not isinstance(raw, dict):
            continue
        code = _text(raw.get("fund_code")).strip()
        if not code or code in seen:
            continue
        seen.add(code)
        funds.append(
            {
                "fund_code": code,
                "product_name": _text(raw.get("product_name")),
                "short_name": _text(raw.get("short_name")),
            }
        )
    return funds


def _accepts_keyword(function: Any, keyword: str) -> bool:
    try:
        parameters = inspect.signature(function).parameters.values()
    except (TypeError, ValueError):
        return True
    return any(
        parameter.name == keyword
        or parameter.kind == inspect.Parameter.VAR_KEYWORD
        for parameter in parameters
    )


def _call_workflow(
    function: Any,
    *,
    question: str,
    history: list[dict[str, str]] | None,
    filters: dict[str, str] | None,
    user_id: str | None,
    conversation_id: str | None,
    web_search: bool,
    selected_products: list[str] | None,
    dialogue_state: dict[str, Any] | None,
    is_authenticated: bool,
) -> Any:
    kwargs: dict[str, Any] = {
        "history": history,
        "filters": filters,
        "user_id": user_id,
        "conversation_id": conversation_id,
        "web_search": bool(web_search),
    }
    if _accepts_keyword(function, "selected_products"):
        kwargs["selected_products"] = selected_products
    if _accepts_keyword(function, "dialogue_state"):
        kwargs["dialogue_state"] = dialogue_state
    if _accepts_keyword(function, "is_authenticated"):
        kwargs["is_authenticated"] = bool(is_authenticated)
    return function(question, **kwargs)


def _load_real_service() -> tuple[Any, Any]:
    try:
        from processor.query_processor.service import (  # type: ignore[import-not-found]
            RetrievalPipelineError,
            answer_question as real_answer_question,
            stream_answer as real_stream_answer,
        )
    except ImportError as exc:
        raise RuntimeError(f"检索工作流模块未就绪：{exc}") from exc
    _ = RetrievalPipelineError
    return real_answer_question, real_stream_answer


def _real_answer_question(
    question: str,
    history: list[dict[str, str]] | None = None,
    filters: dict[str, str] | None = None,
    user_id: str | None = None,
    conversation_id: str | None = None,
    web_search: bool = False,
    selected_products: list[str] | None = None,
    dialogue_state: dict[str, Any] | None = None,
    is_authenticated: bool = True,
) -> AnswerResultView:
    answer_fn, _ = _load_real_service()
    result = _call_workflow(
        answer_fn,
        question=question,
        history=history,
        filters=filters,
        user_id=user_id,
        conversation_id=conversation_id,
        web_search=web_search,
        selected_products=selected_products,
        dialogue_state=dialogue_state,
        is_authenticated=is_authenticated,
    )
    return _convert_result(result)


def _real_stream_answer(
    question: str,
    history: list[dict[str, str]] | None = None,
    filters: dict[str, str] | None = None,
    user_id: str | None = None,
    conversation_id: str | None = None,
    web_search: bool = False,
    selected_products: list[str] | None = None,
    dialogue_state: dict[str, Any] | None = None,
    is_authenticated: bool = True,
) -> Iterator[dict[str, Any]]:
    _, stream_fn = _load_real_service()
    stream = _call_workflow(
        stream_fn,
        question=question,
        history=history,
        filters=filters,
        user_id=user_id,
        conversation_id=conversation_id,
        web_search=web_search,
        selected_products=selected_products,
        dialogue_state=dialogue_state,
        is_authenticated=is_authenticated,
    )
    for event in stream:
        event_type = _read(event, "type", "")
        if event_type == "done":
            yield {
                "type": "done",
                "result": _convert_result(_read(event, "result")),
            }
        elif event_type == "delta":
            yield {"type": "delta", "text": _text(_read(event, "text", ""))}
        elif event_type == "stage":
            stage = _read(event, "stage", None)
            message = _read(event, "message", None)
            if isinstance(stage, str) and stage and isinstance(message, str) and message:
                yield {"type": "stage", "stage": stage, "message": message}
        elif event_type == "meta":
            yield {
                "type": "meta",
                "intent": str(_read(event, "intent", "")),
                "rewritten_query": str(_read(event, "rewritten_query", "")),
                "refused": bool(_read(event, "refused", False)),
            }


def answer_question(
    question: str,
    history: list[dict[str, str]] | None = None,
    filters: dict[str, str] | None = None,
    user_id: str | None = None,
    conversation_id: str | None = None,
    web_search: bool = False,
    selected_products: list[str] | None = None,
    dialogue_state: dict[str, Any] | None = None,
    is_authenticated: bool = True,
) -> AnswerResultView:
    """Select the configured adapter at the adapter boundary only."""
    if settings.WORKFLOW_MODE == "mock":
        from . import mock_adapter

        return mock_adapter.answer_question(
            question,
            history=history,
            filters=filters,
            user_id=user_id,
            conversation_id=conversation_id,
            web_search=bool(web_search),
            selected_products=selected_products,
            dialogue_state=dialogue_state,
            is_authenticated=is_authenticated,
        )
    return _real_answer_question(
        question,
        history=history,
        filters=filters,
        user_id=user_id,
        conversation_id=conversation_id,
        web_search=bool(web_search),
        selected_products=selected_products,
        dialogue_state=dialogue_state,
        is_authenticated=is_authenticated,
    )


def stream_answer(
    question: str,
    history: list[dict[str, str]] | None = None,
    filters: dict[str, str] | None = None,
    user_id: str | None = None,
    conversation_id: str | None = None,
    web_search: bool = False,
    selected_products: list[str] | None = None,
    dialogue_state: dict[str, Any] | None = None,
    is_authenticated: bool = True,
) -> Iterator[dict[str, Any]]:
    """Select the configured streaming adapter without leaking mode into services."""
    if settings.WORKFLOW_MODE == "mock":
        from . import mock_adapter

        return mock_adapter.stream_answer(
            question,
            history=history,
            filters=filters,
            user_id=user_id,
            conversation_id=conversation_id,
            web_search=bool(web_search),
            selected_products=selected_products,
            dialogue_state=dialogue_state,
            is_authenticated=is_authenticated,
        )
    return _real_stream_answer(
        question,
        history=history,
        filters=filters,
        user_id=user_id,
        conversation_id=conversation_id,
        web_search=bool(web_search),
        selected_products=selected_products,
        dialogue_state=dialogue_state,
        is_authenticated=is_authenticated,
    )


__all__ = [
    "AnswerResultView",
    "CitationView",
    "answer_question",
    "stream_answer",
]
