"""Node i (v1.5): general QA / small talk answer node.

Used for intents ``general_qa`` and ``small_talk``: skips KB retrieval and the
no-evidence judge. Answers with the model's own knowledge via the GENERAL
system prompt (streaming); optional web search supplements ``general_qa`` when
``web_search=True`` (skipped for ``small_talk`` and pure arithmetic). Web
results become ``source="web"`` citations; failures degrade to the model's own
answer. The fixed ``GENERAL_REMINDER_TEXT`` is appended once and a lightweight
output guard blocks prompt/secret leaks and advice/guarantee statements.
"""

from __future__ import annotations

import re
import time

from config.settings import settings
from utils.llm_utils import stream_chat
from utils.logger import get_logger
from utils.web_search_utils import web_search

from ..compliance import (
    build_citations,
    ensure_reminder,
    get_refusal_advice_text,
    get_refusal_guarantee_text,
    normalize_answer,
    renumber_citations,
)
from ..errors import GENERATION_FAILED, RetrievalPipelineError
from ..events import emit_delta, emit_stage
from ..observability import Trace
from ..output_guard import SAFE_REPLY_TEXT, inspect_output
from ..prompts.general_prompt import build_general_messages
from ..state import QueryState
from ..stream_guard import consume_guarded
from ..web_support import normalize_web_results

logger = get_logger(__name__)

MAX_GENERAL_TOKENS = 900

_ARITH_STRIP_RE = re.compile(
    r"(请问|请|帮我|计算|算一下|算算|等于几|等于多少|等于|是多少|多少|几|呢|呀|啊|？|\?|。|，|,|\s)"
)
_ARITH_CHARS_RE = re.compile(r"^[0-9+\-*/×÷().=]+$")


def is_pure_arithmetic(text: str) -> bool:
    """True for simple arithmetic expressions such as ``1+1等于几？`` (skip web search)."""
    stripped = _ARITH_STRIP_RE.sub("", (text or "").strip())
    if not stripped or not _ARITH_CHARS_RE.fullmatch(stripped):
        return False
    return bool(re.search(r"\d", stripped)) and bool(re.search(r"[+\-*/×÷]", stripped))


def _run_web_search(question: str, trace: Trace, warnings: list[str]) -> tuple[list[dict], bool]:
    """Best-effort web search for general_qa. Returns ``(results, degraded)``."""
    try:
        emit_stage("web_search")
    except Exception:  # noqa: BLE001 - stage progress is best-effort
        pass
    category = (settings.WEB_SEARCH_CATEGORY or "").strip() or None
    span = trace.span(
        "web_search",
        input={"query": question, "flag": True, "purpose": "general_qa", "category": category or ""},
    )
    started = time.perf_counter()
    results: list[dict] = []
    degraded = False
    try:
        raw = web_search(
            query=question,
            top_n=int(settings.WEB_SEARCH_TOP_N or 5),
            category=category,
            timeout=float(settings.WEB_SEARCH_TIMEOUT_SECONDS or 8),
        )
        results = normalize_web_results(raw)
        if not results:
            degraded = True
            warnings.append("web_search_failed")
    except Exception as exc:  # noqa: BLE001 - degrade to the model's own answer
        degraded = True
        warnings.append("web_search_failed")
        logger.warning("联网搜索失败，降级为模型自身回答: %s", type(exc).__name__)
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    span.end(
        output={
            "count": len(results),
            "degraded": degraded,
            "hostnames": [r.get("hostname") for r in results],
            "elapsed_ms": elapsed_ms,
        },
        metadata={
            "web_search": True,
            "purpose": "general_qa",
            "category": category or "",
            "degraded": degraded,
            "count": len(results),
        },
        level="WARNING" if degraded else None,
    )
    return results, degraded


def run(state: QueryState) -> dict:
    question = state.get("rewritten_query") or state.get("question") or ""
    intent = state.get("intent") or "general_qa"
    trace: Trace = state.get("trace") or Trace.disabled()
    warnings = list(state.get("warnings") or [])
    web_search_enabled = bool(state.get("web_search"))

    web_results: list[dict] = []
    degraded: bool | None = None
    search_skipped: str | None = None
    if web_search_enabled:
        if intent == "general_qa" and not is_pure_arithmetic(question):
            web_results, degraded = _run_web_search(question, trace, warnings)
        elif intent == "small_talk":
            search_skipped = "small_talk"
        else:
            search_skipped = "arithmetic"

    # ---- generation (GENERAL prompt, streaming) -------------------------
    try:
        emit_stage("generating")
    except Exception:  # noqa: BLE001 - stage progress is best-effort
        pass
    messages = build_general_messages(question, web_results)
    span = trace.span(
        "generation",
        input={
            "model": settings.LLM_MODEL_ANSWER,
            "context_web_results": len(web_results),
            "purpose": "general_qa",
            "intent": intent,
        },
        metadata={"model": settings.LLM_MODEL_ANSWER, "purpose": "general_qa"},
        as_type="generation",
        model=settings.LLM_MODEL_ANSWER,
    )
    started = time.perf_counter()
    outcome = None
    try:
        stream = stream_chat(
            messages,
            model=settings.LLM_MODEL_ANSWER,
            temperature=settings.LLM_TEMPERATURE,
            max_tokens=MAX_GENERAL_TOKENS,
        )
        outcome = consume_guarded(stream, emit_delta)
    except RetrievalPipelineError:
        raise
    except Exception as exc:  # noqa: BLE001 - stream failure / interruption
        elapsed = int((time.perf_counter() - started) * 1000)
        logger.warning("通用问答流式生成失败: %s", type(exc).__name__)
        span.end(
            output={
                "error": type(exc).__name__,
                "delta_count": outcome.delta_count if outcome is not None else 0,
                "elapsed_ms": elapsed,
            },
            level="ERROR",
            status_message=GENERATION_FAILED,
        )
        raise RetrievalPipelineError(
            GENERATION_FAILED, f"生成失败：{type(exc).__name__}: {exc}"
        ) from exc

    elapsed = int((time.perf_counter() - started) * 1000)
    if outcome.violation is not None:
        violation = outcome.violation
        logger.warning(
            "通用问答流式输出守卫早停: violation=%s delta_count=%d elapsed_ms=%d",
            violation,
            outcome.delta_count,
            elapsed,
        )
        span.end(
            output={
                "guard": violation,
                "aborted": True,
                "delta_count": outcome.delta_count,
                "elapsed_ms": elapsed,
            },
            level="ERROR",
        )
        warnings.append(f"output_guard_early:{violation}")
        if violation == "guarantee":
            guard_text = get_refusal_guarantee_text()
        elif violation == "advice":
            guard_text = get_refusal_advice_text()
        else:
            guard_text = SAFE_REPLY_TEXT
        answer = normalize_answer(ensure_reminder(guard_text))
        trace.set_metadata(
            guard_aborted=True,
            refused=False,
            refusal_type=None,
            citations_count=0,
            answer_source="general",
            web_search=web_search_enabled,
            web_results_count=len(web_results),
            web_search_degraded=bool(degraded),
            general_search_skipped=search_skipped or "",
        )
        return {
            "intent": intent,
            "rewritten_query": question,
            "answer": answer,
            "refused": False,
            "refusal_type": None,
            "citations": [],
            "answer_source": "general",
            "model": settings.LLM_MODEL_ANSWER,
            "web_results": web_results,
            "web_search_degraded": degraded,
            "warnings": warnings,
            "guard_aborted": True,
        }

    raw_text = outcome.text
    delta_count = outcome.delta_count
    if not raw_text.strip():
        span.end(
            output={"error": "empty_output", "delta_count": delta_count, "elapsed_ms": elapsed},
            level="ERROR",
            status_message=GENERATION_FAILED,
        )
        raise RetrievalPipelineError(GENERATION_FAILED, "生成失败：模型未返回内容")
    span.end(output={"answer_chars": len(raw_text), "delta_count": delta_count, "elapsed_ms": elapsed})

    # ---- citations (web only) + output guard + reminder ----------------
    text, used = renumber_citations(raw_text, len(web_results))
    citations = build_citations(used, web_results) if used else []
    violation = inspect_output(text)
    if violation is not None:
        warnings.append(f"output_guard:{violation}")
        if violation == "guarantee":
            text = get_refusal_guarantee_text()
        elif violation == "advice":
            text = get_refusal_advice_text()
        else:
            text = SAFE_REPLY_TEXT
        citations = []

    answer = normalize_answer(ensure_reminder(text))
    trace.set_metadata(
        refused=False,
        refusal_type=None,
        citations_count=len(citations),
        answer_source="general",
        web_search=web_search_enabled,
        web_results_count=len(web_results),
        web_search_degraded=bool(degraded),
        general_search_skipped=search_skipped or "",
    )
    return {
        "intent": intent,
        "rewritten_query": question,
        "answer": answer,
        "refused": False,
        "refusal_type": None,
        "citations": citations,
        "answer_source": "general",
        "model": settings.LLM_MODEL_ANSWER,
        "web_results": web_results,
        "web_search_degraded": degraded,
        "warnings": warnings,
    }


__all__ = ["MAX_GENERAL_TOKENS", "is_pure_arithmetic", "run"]
