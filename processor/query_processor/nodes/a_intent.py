"""Safety pre-check + one-call intent / normalization / slots / emotion node."""

from __future__ import annotations

from typing import Any

from config.settings import settings
from utils.llm_utils import chat_json
from utils.logger import get_logger

from .. import dialogue
from ..compliance import (
    INTENTS,
    LOGIN_REQUIRED_INTENTS,
    REFUSAL_INTENTS,
    early_exit_answer,
    has_injection_keyword,
    login_required_fields,
    precheck_intent,
)
from ..events import emit_delta, emit_meta
from ..observability import Trace
from ..prompts.intent_prompt import INTENT_SYSTEM_PROMPT
from ..query_normalization import (
    NORMALIZATION_REASONS,
    detect_normalization_reason,
    validate_normalized_question,
)
from ..state import QueryState

logger = get_logger(__name__)


def _fallback_decision(question: str, source: str = "fallback") -> dict[str, Any]:
    clean = " ".join(str(question or "").split())
    return {
        "intent": "product_qa",
        "intent_source": source,
        "normalized_question": clean,
        "intent_slots": {},
        "intent_emotion": "neutral",
        "intent_confidence": 0.0,
        "normalization_reason": "none",
        "reason": "fallback",
        "normalization_fallback": False,
    }


def _valid_confidence(value: Any, default: float = 0.5) -> float:
    if isinstance(value, bool):
        return default
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    return max(0.0, min(1.0, parsed))


def classify_turn(question: str, *, injection_detected: bool = False) -> dict[str, Any]:
    """One light-model call returns intent, normalization, slots and emotion."""
    raw_clean = " ".join(str(question or "").split())
    try:
        data: Any = chat_json(
            system=INTENT_SYSTEM_PROMPT,
            user=raw_clean,
            model=settings.LLM_MODEL_LIGHT,
        )
    except Exception as exc:  # noqa: BLE001 - classifier failure is fail-open
        logger.warning("意图识别 LLM 调用失败，兜底 product_qa: %s", type(exc).__name__)
        return _fallback_decision(raw_clean)
    if not isinstance(data, dict):
        logger.warning("意图识别返回非 JSON 对象，兜底 product_qa")
        return _fallback_decision(raw_clean)

    raw_intent = data.get("intent")
    if not isinstance(raw_intent, str):
        logger.warning("意图识别返回非法 intent=%r，兜底 product_qa", raw_intent)
        return _fallback_decision(raw_clean)
    intent = raw_intent.strip()
    if intent == "out_of_scope":
        intent = "general_qa"
    if intent not in INTENTS:
        logger.warning("意图识别返回非法 intent=%r，兜底 product_qa", raw_intent)
        return _fallback_decision(raw_clean)

    # Invalid/unsafe requests must never be paraphrased into a harmless question.
    must_preserve_raw = intent in (*REFUSAL_INTENTS, "handoff")
    candidate = data.get("normalized_question")
    normalization_fallback = False
    if must_preserve_raw or injection_detected:
        normalized = raw_clean
        accepted = False
    elif isinstance(candidate, str) and candidate.strip():
        normalized, accepted = validate_normalized_question(raw_clean, candidate)
        normalization_fallback = not accepted
    else:
        normalized, accepted = raw_clean, False

    reason_value = data.get("normalization_reason")
    if accepted and reason_value in NORMALIZATION_REASONS and reason_value != "none":
        normalization_reason = str(reason_value)
    elif must_preserve_raw or injection_detected:
        normalization_reason = "none"
    else:
        normalization_reason = detect_normalization_reason(raw_clean, normalized)

    slots = data.get("slots")
    if not isinstance(slots, dict):
        slots = {}
    emotion = data.get("emotion")
    if emotion not in ("neutral", "positive", "negative", "angry", "distress"):
        emotion = "neutral"
    return {
        "intent": intent,
        "intent_source": "llm",
        "normalized_question": normalized,
        "intent_slots": slots,
        "intent_emotion": emotion,
        "intent_confidence": _valid_confidence(data.get("confidence")),
        "normalization_reason": normalization_reason,
        "reason": str(data.get("reason") or ""),
        "normalization_fallback": normalization_fallback,
    }


def classify_intent(question: str) -> tuple[str, str]:
    """Backward-compatible ``(intent, source)`` view of :func:`classify_turn`."""
    safety_intent = precheck_intent(question)
    if safety_intent in REFUSAL_INTENTS:
        return safety_intent, "keyword"
    decision = classify_turn(
        question,
        injection_detected=has_injection_keyword(question),
    )
    return str(decision["intent"]), str(decision["intent_source"])


def _rules_early_exit(
    *,
    intent: str,
    source: str,
    question: str,
    state: QueryState,
    warnings: list[str],
    trace: Trace,
    span: Any,
    safety_flags: list[str],
) -> dict:
    if intent == "handoff":
        answer = "正在为您转接人工客服（模拟）…"
        refused = False
        refusal_type = None
        answer_source = "handoff"
        handoff_requested = True
        route = "handoff"
    else:
        answer, refused, refusal_type = early_exit_answer(intent)
        answer_source = "refusal"
        handoff_requested = False
        route = "refusal"

    span.end(
        output={
            "intent": intent,
            "source": source,
            "route": route,
            "normalized_question": question,
            "rewrite_skipped": True,
        }
    )
    trace.set_metadata(
        intent=intent,
        raw_question=question,
        normalized_question=question,
        rewritten_query=question,
        rewrite_reason="fallback",
        rewrite_skipped=True,
        refused=refused,
        refusal_type=refusal_type,
        citations_count=0,
        answer_source=answer_source,
        handoff_requested=handoff_requested,
        safety_flags=safety_flags,
    )
    emit_meta(intent=intent, rewritten_query=question, refused=refused)
    emit_delta(answer)
    return {
        "intent": intent,
        "intent_source": source,
        "normalized_question": question,
        "rewritten_query": question,
        "rewrite_reason": "fallback",
        "rewrite_skipped": True,
        "normalization_reason": "none",
        "safety_flags": safety_flags,
        "answer": answer,
        "refused": refused,
        "refusal_type": refusal_type,
        "citations": [],
        "model": "rule",
        "answer_source": answer_source,
        "handoff_requested": handoff_requested,
        "warnings": warnings,
    }


def run(state: QueryState) -> dict:
    source_question = state.get("question") or ""
    raw_question = state.get("raw_question") or source_question
    trace: Trace = state.get("trace") or Trace.disabled()
    warnings = list(state.get("warnings") or [])
    safety_flags: list[str] = []

    span = trace.span(
        "intent",
        input={
            "question": source_question,
            "raw_question": raw_question,
        },
    )

    # Raw-only safety pre-check: weather keywords intentionally continue through
    # the LLM so dialect/typos can be normalized.
    safety_intent = precheck_intent(raw_question)
    if safety_intent in REFUSAL_INTENTS:
        safety_flags.append(str(safety_intent))
        return _rules_early_exit(
            intent=safety_intent,
            source="keyword",
            question=raw_question,
            state=state,
            warnings=warnings,
            trace=trace,
            span=span,
            safety_flags=safety_flags,
        )
    if has_injection_keyword(raw_question):
        safety_flags.append("injection")

    decision = classify_turn(
        source_question,
        injection_detected="injection" in safety_flags,
    )
    intent = str(decision["intent"])
    source = str(decision["intent_source"])
    normalized = str(decision["normalized_question"] or source_question)
    if decision.get("normalization_fallback"):
        warnings.append("normalization_fallback")

    # The LLM may identify a refusal/handoff not covered by raw keywords. Keep
    # the literal request and short-circuit rewrite as required.
    if intent in (*REFUSAL_INTENTS, "handoff"):
        if intent not in safety_flags:
            safety_flags.append(intent)
        return _rules_early_exit(
            intent=intent,
            source=source,
            question=raw_question if raw_question != source_question else source_question,
            state=state,
            warnings=warnings,
            trace=trace,
            span=span,
            safety_flags=safety_flags,
        )

    merged_slots = dialogue.merge_intent_slots(
        state.get("slots"),
        decision.get("intent_slots"),
        raw_question=raw_question,
        normalized_question=normalized,
    )

    # v2.3 guest capability gate: raw safety checks and intent classification
    # have already completed. Return the fixed result before rewrite, tools,
    # web search, or any answer-generation node can run.
    if (
        state.get("is_authenticated", True) is False
        and intent in LOGIN_REQUIRED_INTENTS
    ):
        gate_fields = login_required_fields(intent, normalized)
        update: dict[str, Any] = {
            "intent_source": source,
            "intent_slots": merged_slots,
            "slots": merged_slots,
            "intent_emotion": decision["intent_emotion"],
            "intent_confidence": decision["intent_confidence"],
            "normalization_reason": decision["normalization_reason"],
            "safety_flags": safety_flags,
            "warnings": warnings,
            **gate_fields,
        }
        span.end(
            output={
                "intent": intent,
                "source": source,
                "route": "login_required",
                "normalized_question": normalized,
                "rewrite_skipped": True,
            }
        )
        trace.set_metadata(
            intent=intent,
            raw_question=raw_question,
            normalized_question=normalized,
            rewritten_query=normalized,
            rewrite_reason="fallback",
            rewrite_skipped=True,
            normalization_reason=decision["normalization_reason"],
            safety_flags=safety_flags,
            intent_confidence=decision["intent_confidence"],
            refused=False,
            refusal_type=None,
            citations_count=0,
            answer_source="login_required",
            login_required=True,
        )
        emit_meta(intent=intent, rewritten_query=normalized, refused=False)
        emit_delta(gate_fields["answer"])
        return update

    skip_rewrite = "injection" in safety_flags
    update: dict[str, Any] = {
        "intent": intent,
        "intent_source": source,
        "normalized_question": raw_question if skip_rewrite else normalized,
        "intent_slots": merged_slots,
        "slots": merged_slots,
        "intent_emotion": decision["intent_emotion"],
        "intent_confidence": decision["intent_confidence"],
        "normalization_reason": (
            "none" if skip_rewrite else decision["normalization_reason"]
        ),
        "safety_flags": safety_flags,
        "rewrite_reason": "",
        "rewrite_skipped": False,
        "warnings": warnings,
    }

    if skip_rewrite:
        literal = raw_question
        emit_meta(intent=intent, rewritten_query=literal, refused=False)
        update.update(
            {
                "rewritten_query": literal,
                "rewrite_reason": "fallback",
                "rewrite_skipped": True,
            }
        )
        span.end(
            output={
                "intent": intent,
                "source": source,
                "route": "safety_literal",
                "normalized_question": literal,
                "rewrite_skipped": True,
            }
        )
        trace.set_metadata(
            intent=intent,
            raw_question=raw_question,
            normalized_question=literal,
            rewritten_query=literal,
            rewrite_reason="fallback",
            rewrite_skipped=True,
            normalization_reason="none",
            safety_flags=safety_flags,
            intent_confidence=decision["intent_confidence"],
        )
        return update

    span.end(
        output={
            "intent": intent,
            "source": source,
            "route": "rewrite",
            "normalized_question": normalized,
            "normalization_reason": decision["normalization_reason"],
            "rewrite_skipped": False,
        }
    )
    trace.set_metadata(
        intent=intent,
        raw_question=raw_question,
        normalized_question=normalized,
        rewrite_reason="",
        rewrite_skipped=False,
        normalization_reason=decision["normalization_reason"],
        intent_confidence=decision["intent_confidence"],
        safety_flags=safety_flags,
    )
    return update


__all__ = ["classify_intent", "classify_turn", "run"]
