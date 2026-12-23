"""LangGraph state for the retrieval workflow (``QueryState``).

The first block lists the contract fields from ``contracts/api.md`` §2.2 and
``contracts/data-model.md`` (+ v1.5 additions); the second block holds internal
pipeline bookkeeping that never leaves the workflow.
"""

from __future__ import annotations

from typing import Any, TypedDict


class QueryState(TypedDict, total=False):
    # ---- contract fields -------------------------------------------------
    question: str
    raw_question: str
    history: list[dict]
    filters: dict
    user_id: str | None
    conversation_id: str | None
    web_search: bool  # v1.5: request-level web search flag (not persisted)
    is_authenticated: bool  # v2.3: internal caller identity, never persisted
    intent: str
    normalized_question: str
    rewritten_query: str
    rewrite_reason: str
    rewrite_skipped: bool
    intent_slots: dict
    intent_emotion: str
    intent_confidence: float | None
    normalization_reason: str
    safety_flags: list[str]
    slots: dict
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
    answer_source: str  # v1.5: kb | web | weather | general | refusal; v2.0: handoff
    # v2.0 public inputs / result fields copied through the graph
    selected_products: list[str]
    dialogue_state: dict
    queried_funds: list[dict]
    emotion: str
    handoff_suggested: bool
    handoff_requested: bool
    login_required: bool

    # ---- internal pipeline bookkeeping ----------------------------------
    filter_expr: str | None
    recall_count: int
    rerank_degraded: bool
    judge_reason: str
    llm_answer: str
    trace: Any  # observability.Trace (not serialized)
    # v1.5 external tools / general QA
    web_results: list[dict]
    web_search_degraded: bool | None
    weather_status: str | None
    weather_provider: str | None
    weather_city: str | None
    # Auto product filter / recall expansion bookkeeping
    matched_products: list[str]
    alias_used: bool
    expansion_phrases: list[str]
    aspect_keywords: list[str]
    soft_filter_merged: bool
    # O4: first-turn (no history) query embedding prefetched during intent
    embed_prefetch: dict
    # O3 (contract v1.6): streaming output-guard early stop bypasses compliance
    guard_aborted: bool


__all__ = ["QueryState"]
