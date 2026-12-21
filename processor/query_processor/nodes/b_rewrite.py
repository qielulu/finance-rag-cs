"""Node b: multi-turn question rewriting.

No history → ``rewritten_query = question`` without calling the LLM.
With history → ``chat`` (LLM_MODEL_LIGHT, temperature 0, timeout 20s); an
empty / over-long / failed result falls back to the original question without
blocking the pipeline. Emits the ``meta`` event (normal path).
"""

from __future__ import annotations

from config.settings import settings
from utils.llm_utils import chat
from utils.logger import get_logger

from ..events import emit_meta
from ..observability import Trace
from ..prompts.rewrite_prompt import REWRITE_SYSTEM_PROMPT, build_rewrite_user
from ..state import QueryState

logger = get_logger(__name__)

MAX_REWRITE_CHARS = 500


def rewrite_question(question: str, history: list[dict]) -> tuple[str, bool]:
    """Return ``(rewritten_query, fell_back)``."""
    if not history:
        return question, False
    try:
        raw = chat(
            [
                {"role": "system", "content": REWRITE_SYSTEM_PROMPT},
                {"role": "user", "content": build_rewrite_user(question, history)},
            ],
            model=settings.LLM_MODEL_LIGHT,
            temperature=0.0,
            timeout=20,
        )
    except Exception as exc:  # noqa: BLE001 - rewrite failure must not block
        logger.warning("多轮改写调用失败，回退原问题: %s", type(exc).__name__)
        return question, True
    candidate = (raw or "").strip()
    if not candidate:
        logger.warning("多轮改写返回空结果，回退原问题")
        return question, True
    if len(candidate) > MAX_REWRITE_CHARS:
        logger.warning("多轮改写结果超过 %d 字符，回退原问题", MAX_REWRITE_CHARS)
        return question, True
    return candidate, False


def run(state: QueryState) -> dict:
    question = state.get("question") or ""
    history = state.get("history") or []
    trace: Trace = state.get("trace") or Trace.disabled()
    warnings = list(state.get("warnings") or [])

    span = trace.span(
        "rewrite",
        input={"question": question, "history_turns": len(history) // 2},
    )
    if not history:
        rewritten, fell_back, skipped = question, False, True
    else:
        rewritten, fell_back = rewrite_question(question, history)
        skipped = False
    if fell_back:
        warnings.append("rewrite_fallback")
    span.end(
        output={"rewritten_query": rewritten, "skipped": skipped, "fallback": fell_back},
        level="WARNING" if fell_back else None,
    )
    trace.set_metadata(rewritten_query=rewritten, intent="product_qa")
    emit_meta(intent="product_qa", rewritten_query=rewritten, refused=False)
    return {"rewritten_query": rewritten, "intent": "product_qa", "warnings": warnings}


__all__ = ["MAX_REWRITE_CHARS", "rewrite_question", "run"]
