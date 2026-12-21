"""Node a: keyword pre-check + LLM intent classification + routing (contract v1.5).

Priority: strong return-guarantee keywords > investment-advice keywords >
weather keywords > weak return-guarantee keywords (prediction words) > LLM
classification. Any LLM failure / invalid enum falls back to ``product_qa``
(fail-open); legacy ``out_of_scope`` from the model is mapped to ``general_qa``.

Routing:
- ``investment_advice`` / ``return_guarantee`` → rule refusal here (highest
  priority, regardless of web_search or injected instructions);
- ``weather`` / ``general_qa`` / ``small_talk`` → emit ``meta`` here and let
  the weather / general nodes answer (no KB retrieval, no rewrite);
- ``product_qa`` → continue to rewrite → retrieve → ...
"""

from __future__ import annotations

from typing import Any

from config.settings import settings
from utils.llm_utils import chat_json
from utils.logger import get_logger

from ..compliance import (
    INTENTS,
    REFUSAL_INTENTS,
    early_exit_answer,
    precheck_intent,
)
from ..events import emit_delta, emit_meta
from ..observability import Trace
from ..prompts.intent_prompt import INTENT_SYSTEM_PROMPT
from ..state import QueryState

logger = get_logger(__name__)


def classify_intent(question: str) -> tuple[str, str]:
    """Return ``(intent, source)``; ``source`` ∈ ``keyword`` | ``llm`` | ``fallback``."""
    keyword_intent = precheck_intent(question)
    if keyword_intent is not None:
        return keyword_intent, "keyword"
    try:
        data: Any = chat_json(
            system=INTENT_SYSTEM_PROMPT,
            user=question,
            model=settings.LLM_MODEL_LIGHT,
        )
    except Exception as exc:  # noqa: BLE001 - classifier failure is fail-open
        logger.warning("意图识别 LLM 调用失败，兜底 product_qa: %s", type(exc).__name__)
        return "product_qa", "fallback"
    if not isinstance(data, dict):
        logger.warning("意图识别返回非 JSON 对象，兜底 product_qa")
        return "product_qa", "fallback"
    raw_intent = data.get("intent")
    if not isinstance(raw_intent, str):
        logger.warning("意图识别返回非法 intent=%r，兜底 product_qa", raw_intent)
        return "product_qa", "fallback"
    intent = raw_intent.strip()
    if intent == "out_of_scope":  # legacy label from older prompts → general_qa
        intent = "general_qa"
    if intent not in INTENTS:
        logger.warning("意图识别返回非法 intent=%r，兜底 product_qa", raw_intent)
        return "product_qa", "fallback"
    return intent, "llm"


def run(state: QueryState) -> dict:
    question = state.get("question") or ""
    trace: Trace = state.get("trace") or Trace.disabled()
    warnings = list(state.get("warnings") or [])

    span = trace.span("intent", input={"question": question})
    intent, source = classify_intent(question)

    if intent in REFUSAL_INTENTS:
        answer, refused, refusal_type = early_exit_answer(intent)
        span.end(
            output={
                "intent": intent,
                "source": source,
                "route": "refusal",
                "refused": refused,
                "refusal_type": refusal_type,
            }
        )
        trace.set_metadata(
            intent=intent,
            rewritten_query=question,
            refused=refused,
            refusal_type=refusal_type,
            citations_count=0,
            answer_source="refusal",
        )
        emit_meta(intent=intent, rewritten_query=question, refused=refused)
        emit_delta(answer)
        return {
            "intent": intent,
            "rewritten_query": question,
            "answer": answer,
            "refused": refused,
            "refusal_type": refusal_type,
            "citations": [],
            "model": "rule",
            "answer_source": "refusal",
            "warnings": warnings,
        }

    if intent in ("weather", "general_qa", "small_talk"):
        span.end(output={"intent": intent, "source": source, "route": "direct"})
        trace.set_metadata(intent=intent, rewritten_query=question, refused=False, refusal_type=None)
        emit_meta(intent=intent, rewritten_query=question, refused=False)
        return {"intent": intent, "rewritten_query": question, "warnings": warnings}

    # product_qa → rewrite → retrieve ...
    span.end(output={"intent": intent, "source": source, "route": "rag"})
    trace.set_metadata(intent=intent, rewritten_query=question)
    return {"intent": intent, "warnings": warnings}


__all__ = ["classify_intent", "run"]
