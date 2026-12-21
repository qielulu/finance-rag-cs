"""Public result dataclasses for the retrieval workflow.

Defined in a separate module so that both ``compliance``/``nodes`` and
``service`` can import them without circular imports; ``service.py`` re-exports
``Citation`` and ``AnswerResult`` exactly as required by ``contracts/api.md``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

RefusalType = Literal[
    "investment_advice", "return_guarantee", "no_evidence", "out_of_scope", None
]


@dataclass
class Citation:
    index: int  # 1-based, contiguous, matches [n] in the answer
    chunk_id: str
    doc_id: str
    filename: str
    title: str
    product_name: str
    product_type: str
    risk_level: str
    section_path: str
    snippet: str  # first 200 chars of whitespace-compressed chunk text (+ "…" if truncated)
    score: float  # rerank relevance_score; RRF score when degraded


@dataclass
class AnswerResult:
    answer: str
    refused: bool
    refusal_type: RefusalType
    citations: list[Citation]
    rewritten_query: str
    intent: str
    trace_id: str | None
    latency_ms: int
    model: str  # LLM_MODEL_ANSWER for generated answers; "rule" for templates/refusals


__all__ = ["Citation", "AnswerResult", "RefusalType"]
