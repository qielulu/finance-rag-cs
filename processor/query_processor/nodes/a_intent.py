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

import threading
import time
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
from . import c_retrieve

logger = get_logger(__name__)

#: O4: first-turn (no history) overlap between intent LLM and query embedding.
#: The intent LLM runs in a worker thread; the graph thread waits this long for it
#: before starting the speculative query embedding in parallel. When the LLM is
#: fast (offline mocks, cached small models) the embedding is skipped entirely and
#: c_retrieve encodes as usual; on the real network LLM the embedding overlaps it.
INTENT_EMBED_GRACE_SECONDS = 0.05


def _classify_with_llm(question: str) -> tuple[str, str]:
    """LLM intent classification (never raises; fail-open to ``product_qa``)."""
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


def classify_intent(question: str) -> tuple[str, str]:
    """Return ``(intent, source)``; ``source`` ∈ ``keyword`` | ``llm`` | ``fallback``."""
    keyword_intent = precheck_intent(question)
    if keyword_intent is not None:
        return keyword_intent, "keyword"
    return _classify_with_llm(question)


def _prefetch_query_embedding(question: str) -> dict | None:
    """Best-effort O4 prefetch using c_retrieve's own embedding call (dense + sparse).

    Any failure (model load, CUDA, missing path) is swallowed and ``None`` is
    returned; c_retrieve then performs its normal embedding and decides error
    codes exactly as before. No warning is recorded (warnings/error codes are
    part of the observable behavior).
    """
    try:
        dense_vec, sparse_vec = c_retrieve.embed_query_locked(question)
    except Exception as exc:  # noqa: BLE001 - prefetch failure must fall back silently
        logger.warning("首轮 query embedding 预取失败，回退到检索阶段正常编码: %s", type(exc).__name__)
        return None
    if dense_vec is None or not isinstance(sparse_vec, dict):
        return None
    return {"query": question, "dense": dense_vec, "sparse": sparse_vec}


def _classify_intent_with_prefetch(question: str) -> tuple[str, str, dict | None]:
    """First turn without history: overlap the intent LLM with query embedding.

    The LLM call runs in a worker thread; this thread waits at most
    ``INTENT_EMBED_GRACE_SECONDS`` for it. If the LLM is still in flight, the
    query embedding (same ``c_retrieve`` call as production) runs here while the
    LLM continues, then the LLM result is awaited. The thread is always joined
    before returning, so no work outlives the node.
    """
    outcome: dict[str, Any] = {}

    def _worker() -> None:
        try:
            outcome["result"] = _classify_with_llm(question)
        except Exception as exc:  # noqa: BLE001 - defensive: keep fail-open semantics
            logger.warning("意图识别线程异常，兜底 product_qa: %s", type(exc).__name__)
            outcome["result"] = ("product_qa", "fallback")

    worker = threading.Thread(target=_worker, name="qp-intent-llm", daemon=True)
    started = time.perf_counter()
    worker.start()
    worker.join(INTENT_EMBED_GRACE_SECONDS)
    prefetch: dict | None = None
    if worker.is_alive():
        prefetch = _prefetch_query_embedding(question)
        worker.join()
    intent, source = outcome.get("result") or ("product_qa", "fallback")
    if prefetch is not None:
        logger.debug(
            "O4 首轮 embedding 预取完成并与意图识别并行（等待意图 %.0fms）",
            (time.perf_counter() - started) * 1000,
        )
    return intent, source, prefetch


def run(state: QueryState) -> dict:
    question = state.get("question") or ""
    trace: Trace = state.get("trace") or Trace.disabled()
    warnings = list(state.get("warnings") or [])

    span = trace.span("intent", input={"question": question})
    history = state.get("history") or []
    prefetch: dict | None = None
    if not history and precheck_intent(question) is None:
        intent, source, prefetch = _classify_intent_with_prefetch(question)
    else:
        # With history (rewrite may change the query) or keyword-decided routes
        # (refusal / weather): never prefetch.
        intent, source = classify_intent(question)

    # v2.0 keyword handoff is normally resolved before the graph.  Keep this
    # defensive branch so a classifier returning the now-public enum cannot
    # fall through to product retrieval.
    if intent == "handoff":
        answer = "正在为您转接人工客服（模拟）…"
        span.end(output={"intent": intent, "source": source, "route": "handoff"})
        trace.set_metadata(
            intent=intent,
            rewritten_query=question,
            refused=False,
            refusal_type=None,
            citations_count=0,
            answer_source="handoff",
            handoff_requested=True,
        )
        emit_meta(intent=intent, rewritten_query=question, refused=False)
        emit_delta(answer)
        return {
            "intent": intent,
            "rewritten_query": question,
            "answer": answer,
            "refused": False,
            "refusal_type": None,
            "citations": [],
            "model": "rule",
            "answer_source": "handoff",
            "handoff_requested": True,
            "warnings": warnings,
        }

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

    # product_qa → rewrite → retrieve ... (hand a completed first-turn prefetch to c_retrieve)
    span.end(output={"intent": intent, "source": source, "route": "rag"})
    trace.set_metadata(intent=intent, rewritten_query=question)
    update: dict[str, Any] = {"intent": intent, "warnings": warnings}
    if prefetch is not None and not history:
        update["embed_prefetch"] = prefetch
    return update


__all__ = ["classify_intent", "run"]
