"""LangGraph state for the retrieval workflow (``QueryState``).

The first block lists the contract fields from the Worker B PRD §3; the second
block holds internal pipeline bookkeeping that never leaves the workflow.
"""

from __future__ import annotations

from typing import Any, TypedDict


class QueryState(TypedDict, total=False):
    # ---- contract fields -------------------------------------------------
    question: str
    history: list[dict]
    filters: dict
    user_id: str | None
    conversation_id: str | None
    intent: str
    rewritten_query: str
    candidates: list[dict]
    top_chunks: list[dict]
    sufficient: bool
    answer: str
    citations: list[Any]  # list[Citation]
    refused: bool
    refusal_type: str | None
    trace_id: str | None
    warnings: list[str]
    latency_ms: int
    model: str

    # ---- internal pipeline bookkeeping ----------------------------------
    filter_expr: str | None
    recall_count: int
    rerank_degraded: bool
    judge_reason: str
    llm_answer: str
    trace: Any  # observability.Trace (not serialized)


__all__ = ["QueryState"]
