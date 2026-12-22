"""Public result dataclasses for the retrieval workflow (contract v1.5).

Defined in a separate module so that both ``compliance``/``nodes`` and
``service`` can import them without circular imports; ``service.py`` re-exports
``Citation`` and ``AnswerResult`` exactly as required by ``contracts/api.md``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

# v1.5: ``out_of_scope`` is no longer produced (legacy rows may still contain it).
RefusalType = Literal["investment_advice", "return_guarantee", "no_evidence", None]


@dataclass
class Citation:
    index: int  # 1-based, contiguous, matches [n] in the answer
    source: str = "kb"  # v1.5: "kb" | "web" | "weather"
    # ---- kb fields (None / "" for web & weather citations) --------------
    chunk_id: str | None = None
    doc_id: str | None = None
    filename: str = ""
    title: str = ""
    product_name: str = ""
    product_type: str = ""
    risk_level: str = ""
    section_path: str = ""
    snippet: str = ""
    score: float | None = None  # kb: rerank relevance_score; RRF score when degraded
    # ---- v1.5 web / weather fields --------------------------------------
    url: str | None = None
    hostname: str | None = None  # web
    provider: str | None = None  # weather: "open-meteo" | "wttr.in"


@dataclass
class AnswerResult:
    answer: str
    refused: bool
    refusal_type: RefusalType
    citations: list[Citation]
    rewritten_query: str
    # product_qa | investment_advice | return_guarantee | small_talk | general_qa | weather | handoff
    intent: str
    trace_id: str | None
    latency_ms: int
    model: str  # LLM_MODEL_ANSWER for generated answers; "rule" for templates/refusals/weather
    # v1.5: kb | web | weather | general | refusal; v2.0: handoff; v2.3: login_required
    answer_source: str = "kb"
    # v2.0 fields are appended with compatible defaults.
    dialogue_state: dict = field(default_factory=dict)
    queried_funds: list[dict] = field(default_factory=list)
    emotion: str = "neutral"
    handoff_suggested: bool = False
    handoff_requested: bool = False
    # v2.3 guest capability-gate result; old/authenticated results default false.
    login_required: bool = False


__all__ = ["Citation", "AnswerResult", "RefusalType"]
