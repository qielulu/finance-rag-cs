"""Streaming event helpers for LangGraph custom-stream nodes.

Nodes call :func:`emit_meta` / :func:`emit_stage` / :func:`emit_delta` which
write into LangGraph's custom stream writer; ``service.stream_answer`` turns
those chunks into the public ``meta`` / ``stage`` / ``delta`` / ``done``
events. Outside a LangGraph runnable context (e.g. direct unit calls of a node)
emission is a silent no-op returning ``False``.

``stage`` events (contract v1.4 / v1.5) are pure progress hints: best-effort,
never persisted, and a failure to emit one must never affect ``meta`` /
``delta`` / ``done`` / ``error`` or the answer itself.
"""

from __future__ import annotations

from typing import Any

# Contract v1.4 + v1.5 (contracts/api.md §2.2 / §3.4): fixed stage values and wording.
STAGE_MESSAGES: dict[str, str] = {
    "retrieving": "正在检索知识库…",
    "reranking": "正在重排相关资料…",
    "generating": "大模型生成中…",
    "web_search": "正在联网搜索…",
    "weather": "正在查询天气…",
    "handoff": "正在转接人工客服（模拟）…",
}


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


def emit_stage(stage: str, message: str | None = None) -> bool:
    """Emit a best-effort progress event ``{"type":"stage","stage":…,"message":…}``.

    Never raises: unknown stages, missing wording or writer failures all just
    return ``False`` so the pipeline continues unaffected.
    """
    try:
        text = message if message is not None else STAGE_MESSAGES.get(stage)
        if not isinstance(text, str) or not text:
            return False
        return emit_event({"type": "stage", "stage": stage, "message": text})
    except Exception:  # noqa: BLE001 - stage progress is best-effort
        return False


def emit_delta(text: Any) -> bool:
    piece = text if isinstance(text, str) else ""
    if not piece:
        return False
    return emit_event({"type": "delta", "text": piece})


__all__ = ["STAGE_MESSAGES", "emit_event", "emit_meta", "emit_stage", "emit_delta"]
