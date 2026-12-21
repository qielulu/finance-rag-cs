"""Adapter between the web service and the real or mock answer workflow."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterator

from config.settings import settings


@dataclass(slots=True)
class CitationView:
    index: int
    chunk_id: str
    doc_id: str
    filename: str
    title: str
    product_name: str
    product_type: str
    risk_level: str
    section_path: str
    snippet: str
    score: float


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


def _read(obj: Any, name: str, default: Any = None) -> Any:
    """Read an attribute without depending on a workflow implementation class."""
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _convert_citation(citation: Any) -> CitationView:
    return CitationView(
        index=int(_read(citation, "index", 0)),
        chunk_id=str(_read(citation, "chunk_id", "")),
        doc_id=str(_read(citation, "doc_id", "")),
        filename=str(_read(citation, "filename", "")),
        title=str(_read(citation, "title", "")),
        product_name=str(_read(citation, "product_name", "")),
        product_type=str(_read(citation, "product_type", "")),
        risk_level=str(_read(citation, "risk_level", "")),
        section_path=str(_read(citation, "section_path", "")),
        snippet=str(_read(citation, "snippet", "")),
        score=float(_read(citation, "score", 0.0)),
    )


def _convert_result(result: Any) -> AnswerResultView:
    citations = _read(result, "citations", []) or []
    return AnswerResultView(
        answer=str(_read(result, "answer", "")),
        refused=bool(_read(result, "refused", False)),
        refusal_type=_read(result, "refusal_type", None),
        citations=[_convert_citation(item) for item in citations],
        rewritten_query=str(_read(result, "rewritten_query", "") or ""),
        intent=str(_read(result, "intent", "product_qa") or "product_qa"),
        trace_id=_read(result, "trace_id", None),
        latency_ms=int(_read(result, "latency_ms", 0) or 0),
        model=str(_read(result, "model", "") or ""),
    )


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
) -> AnswerResultView:
    answer_fn, _ = _load_real_service()
    result = answer_fn(
        question,
        history=history,
        filters=filters,
        user_id=user_id,
        conversation_id=conversation_id,
    )
    return _convert_result(result)


def _real_stream_answer(
    question: str,
    history: list[dict[str, str]] | None = None,
    filters: dict[str, str] | None = None,
    user_id: str | None = None,
    conversation_id: str | None = None,
) -> Iterator[dict[str, Any]]:
    _, stream_fn = _load_real_service()
    for event in stream_fn(
        question,
        history=history,
        filters=filters,
        user_id=user_id,
        conversation_id=conversation_id,
    ):
        event_type = _read(event, "type", "")
        if event_type == "done":
            yield {
                "type": "done",
                "result": _convert_result(_read(event, "result")),
            }
        elif event_type == "delta":
            yield {"type": "delta", "text": str(_read(event, "text", ""))}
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
        )
    return _real_answer_question(
        question,
        history=history,
        filters=filters,
        user_id=user_id,
        conversation_id=conversation_id,
    )


def stream_answer(
    question: str,
    history: list[dict[str, str]] | None = None,
    filters: dict[str, str] | None = None,
    user_id: str | None = None,
    conversation_id: str | None = None,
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
        )
    return _real_stream_answer(
        question,
        history=history,
        filters=filters,
        user_id=user_id,
        conversation_id=conversation_id,
    )


__all__ = [
    "AnswerResultView",
    "CitationView",
    "answer_question",
    "stream_answer",
]

