"""Node e: evidence-sufficiency judge (no-evidence refusal).

``chat_json`` asks whether the top-5 snippets directly contain the facts needed
to answer. ``false`` → ``no_evidence`` refusal. Any failure / unparsable output
→ ``sufficient=true`` (fail-open; the generation prompt + citation
post-processing remain the backstop).
"""

from __future__ import annotations

from typing import Any

from config.settings import settings
from utils.llm_utils import chat_json
from utils.logger import get_logger

from ..compliance import no_evidence_fields
from ..observability import Trace
from ..prompts.judge_prompt import JUDGE_SYSTEM_PROMPT, build_judge_user
from ..state import QueryState

logger = get_logger(__name__)

MAX_JUDGE_CHUNK_CHARS = 1200


def judge_evidence(query: str, top_chunks: list[dict]) -> tuple[bool, str, bool]:
    """Return ``(sufficient, reason, fail_open)``; never raises."""
    user = build_judge_user(query, top_chunks, max_chunk_chars=MAX_JUDGE_CHUNK_CHARS)
    try:
        data: Any = chat_json(
            system=JUDGE_SYSTEM_PROMPT,
            user=user,
            model=settings.LLM_MODEL_LIGHT,
        )
    except Exception as exc:  # noqa: BLE001 - fail-open
        logger.warning("无依据判定失败，fail-open(sufficient=true): %s", type(exc).__name__)
        return True, "judge_failed_fail_open", True
    if not isinstance(data, dict):
        logger.warning("无依据判定返回非 JSON 对象，fail-open(sufficient=true)")
        return True, "judge_invalid_fail_open", True
    raw = data.get("sufficient")
    if isinstance(raw, bool):
        sufficient = raw
    elif isinstance(raw, str) and raw.strip().lower() in ("true", "false"):
        sufficient = raw.strip().lower() == "true"
    else:
        logger.warning("无依据判定缺少合法 sufficient 字段，fail-open(sufficient=true)")
        return True, "judge_invalid_fail_open", True
    reason = str(data.get("reason") or "").strip()
    return sufficient, reason, False


def run(state: QueryState) -> dict:
    top_chunks = state.get("top_chunks") or []
    query = state.get("rewritten_query") or state.get("question") or ""
    trace: Trace = state.get("trace") or Trace.disabled()
    warnings = list(state.get("warnings") or [])

    if not top_chunks:
        return {**no_evidence_fields(), "judge_reason": "no_chunks", "warnings": warnings}

    span = trace.span(
        "evidence_judge",
        input={"query": query, "chunks": len(top_chunks)},
    )
    sufficient, reason, fail_open = judge_evidence(query, top_chunks)
    span.end(
        output={
            "sufficient": sufficient,
            "reason": reason[:300],
            "fail_open": fail_open,
        },
        level="WARNING" if fail_open else None,
    )
    if fail_open:
        warnings.append("evidence_judge_fail_open")
    if not sufficient:
        return {**no_evidence_fields(), "judge_reason": reason, "warnings": warnings}
    return {"sufficient": True, "judge_reason": reason, "warnings": warnings}


__all__ = ["MAX_JUDGE_CHUNK_CHARS", "judge_evidence", "run"]
