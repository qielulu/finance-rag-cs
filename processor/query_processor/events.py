"""Streaming event helpers for LangGraph custom-stream nodes.

Nodes call :func:`emit_meta` / :func:`emit_event` which write into LangGraph's
custom stream writer; ``service.stream_answer`` turns those chunks into the
public ``meta`` / ``delta`` events. Outside a LangGraph runnable context (e.g.
direct unit calls of a node) emission is a silent no-op returning ``False``.
"""

from __future__ import annotations

from typing import Any


def emit_event(event: dict) -> bool:
    """Write one event dict to the LangGraph custom stream; never raises."""
    try:
        from langgraph.config import get_stream_writer

        writer = get_stream_writer()
    except Exception:  # noqa: BLE001 - outside a runnable context
        return False
    try:
        writer(event)
        return True
    except Exception:  # noqa: BLE001
        return False


def emit_meta(*, intent: str, rewritten_query: str, refused: bool) -> bool:
    return emit_event(
        {
            "type": "meta",
            "intent": intent,
            "rewritten_query": rewritten_query,
            "refused": bool(refused),
        }
    )


def emit_delta(text: Any) -> bool:
    piece = text if isinstance(text, str) else ""
    if not piece:
        return False
    return emit_event({"type": "delta", "text": piece})


__all__ = ["emit_event", "emit_meta", "emit_delta"]
