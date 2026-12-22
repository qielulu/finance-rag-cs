"""Always-on fast query rewrite with a bounded 2-second fallback path."""

from __future__ import annotations

import threading
import time
from typing import Any

from config.settings import settings
from utils.llm_utils import chat
from utils.logger import get_logger

from ..events import emit_meta
from ..observability import Trace
from ..prompts.rewrite_prompt import REWRITE_SYSTEM_PROMPT, build_rewrite_user
from ..query_normalization import (
    MAX_REWRITE_CHARS,
    collapse_question,
    complete_from_slots,
    rewrite_reason,
    validate_rewritten_query,
)
from ..state import QueryState
from . import c_retrieve

logger = get_logger(__name__)

# Keep these as module constants so offline tests can shorten them without
# adding environment keys or changing shared settings.
REWRITE_TIMEOUT_SECONDS = 2.0
REWRITE_MAX_TOKENS = 192
REWRITE_PREFETCH_GRACE_SECONDS = 0.05


def _fallback_query(normalized: str, slots: dict[str, Any] | None) -> str:
    """Fallback without dropping already-resolved dialogue slots."""
    return collapse_question(complete_from_slots(normalized, slots)) or normalized


def rewrite_question(
    question: str,
    history: list[dict],
    *,
    slots: dict[str, Any] | None = None,
    selected_products: list[str] | None = None,
) -> tuple[str, bool]:
    """Return ``(rewritten_query, fell_back)``; always invokes the light model."""
    normalized = collapse_question(question)
    fallback = _fallback_query(normalized, slots)
    try:
        raw = chat(
            [
                {"role": "system", "content": REWRITE_SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": build_rewrite_user(
                        normalized,
                        history,
                        slots=slots,
                        selected_products=selected_products,
                    ),
                },
            ],
            model=settings.LLM_MODEL_LIGHT,
            temperature=0.0,
            max_tokens=REWRITE_MAX_TOKENS,
            timeout=REWRITE_TIMEOUT_SECONDS,
        )
    except Exception as exc:  # noqa: BLE001 - rewrite is strictly best-effort
        logger.warning("问题重写调用失败，回退规范化问题: %s", type(exc).__name__)
        return fallback, True

    candidate = collapse_question(raw)
    if not candidate:
        logger.warning("问题重写返回空结果，回退规范化问题")
        return fallback, True
    if len(candidate) > MAX_REWRITE_CHARS:
        logger.warning("问题重写结果超过 %d 字符，回退规范化问题", MAX_REWRITE_CHARS)
        return fallback, True
    rewritten, valid = validate_rewritten_query(
        normalized,
        candidate,
        slots=slots,
    )
    if not valid:
        logger.warning("问题重写未通过数字/否定/产品保真校验，回退规范化问题")
        return fallback, True
    return rewritten, False


def _prefetch_embedding(query: str) -> dict | None:
    """Best-effort embedding of the normalized query during rewrite latency."""
    try:
        dense_vec, sparse_vec = c_retrieve.embed_query_locked(query)
    except Exception as exc:  # noqa: BLE001 - c_retrieve retries with final query
        logger.warning("规范化问题 embedding 预取失败，检索阶段将重试: %s", type(exc).__name__)
        return None
    if dense_vec is None or not isinstance(sparse_vec, dict):
        return None
    return {"query": query, "dense": dense_vec, "sparse": sparse_vec}


def _rewrite_bounded(
    *,
    normalized: str,
    history: list[dict],
    slots: dict[str, Any],
    selected_products: list[str],
    allow_prefetch: bool,
) -> tuple[str, bool, dict | None, bool]:
    """Run rewrite in a worker; start normalized embedding in parallel if slow.

    Returns ``(rewritten, fell_back, prefetch, timed_out)``. A timed-out daemon
    worker is ignored, so a non-cooperative client cannot hold the request past
    the configured deadline.
    """
    outcome: dict[str, Any] = {}

    def _worker() -> None:
        try:
            outcome["result"] = rewrite_question(
                normalized,
                history,
                slots=slots,
                selected_products=selected_products,
            )
        except Exception as exc:  # noqa: BLE001 - defensive
            logger.warning("问题重写线程异常，回退规范化问题: %s", type(exc).__name__)
            outcome["result"] = (_fallback_query(normalized, slots), True)

    started = time.perf_counter()
    worker = threading.Thread(target=_worker, name="qp-query-rewrite", daemon=True)
    worker.start()
    worker.join(REWRITE_PREFETCH_GRACE_SECONDS)

    prefetch: dict | None = None
    if worker.is_alive() and allow_prefetch:
        prefetch = _prefetch_embedding(normalized)

    deadline = started + max(0.0, float(REWRITE_TIMEOUT_SECONDS))
    remaining = deadline - time.perf_counter()
    if worker.is_alive() and remaining > 0:
        worker.join(remaining)
    if worker.is_alive():
        logger.warning("问题重写超过 %.2fs，立即回退规范化问题", REWRITE_TIMEOUT_SECONDS)
        return _fallback_query(normalized, slots), True, prefetch, True

    fallback = _fallback_query(normalized, slots)
    rewritten, fell_back = outcome.get("result") or (fallback, True)
    return str(rewritten or fallback), bool(fell_back), prefetch, False


def run(state: QueryState) -> dict:
    question = state.get("normalized_question") or state.get("question") or ""
    raw_question = state.get("raw_question") or state.get("question") or question
    intent = str(state.get("intent") or "product_qa")
    history = list(state.get("history") or [])
    slots = dict(state.get("slots") or {})
    selected_products = list(state.get("selected_products") or [])
    trace: Trace = state.get("trace") or Trace.disabled()
    warnings = list(state.get("warnings") or [])

    span = trace.span(
        "rewrite",
        input={
            "raw_question": raw_question,
            "normalized_question": question,
            "intent": intent,
            "history_turns": len(history) // 2,
            "slots": slots,
            "selected_products": selected_products,
        },
    )

    # O4 coordination: only product retrieval needs query embedding. With
    # history, preserve the old no-prefetch behavior and encode final text once.
    allow_prefetch = not history and intent == "product_qa"
    rewritten, fell_back, prefetch, timed_out = _rewrite_bounded(
        normalized=question,
        history=history,
        slots=slots,
        selected_products=selected_products,
        allow_prefetch=allow_prefetch,
    )
    rewritten = collapse_question(rewritten) or collapse_question(question) or raw_question
    if fell_back:
        warnings.append("rewrite_fallback")
    reason = rewrite_reason(
        normalized_question=question,
        rewritten_query=rewritten,
        has_history=bool(history),
        slots=slots,
        normalization_reason=str(state.get("normalization_reason") or "none"),
        fell_back=fell_back,
    )

    span.end(
        output={
            "rewritten_query": rewritten,
            "reason": reason,
            "fallback": fell_back,
            "timed_out": timed_out,
            "prefetch_used_candidate": prefetch.get("query") if prefetch else None,
        },
        level="WARNING" if fell_back else None,
    )
    trace.set_metadata(
        raw_question=raw_question,
        normalized_question=question,
        rewritten_query=rewritten,
        rewrite_reason=reason,
        rewrite_skipped=False,
        intent=intent,
    )
    emit_meta(intent=intent, rewritten_query=rewritten, refused=False)

    update: dict[str, Any] = {
        "rewritten_query": rewritten,
        "intent": intent,
        "rewrite_reason": reason,
        "rewrite_skipped": False,
        "warnings": warnings,
    }
    if prefetch is not None:
        update["embed_prefetch"] = prefetch
    return update


__all__ = [
    "MAX_REWRITE_CHARS",
    "REWRITE_MAX_TOKENS",
    "REWRITE_PREFETCH_GRACE_SECONDS",
    "REWRITE_TIMEOUT_SECONDS",
    "rewrite_question",
    "run",
]
