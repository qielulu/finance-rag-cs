"""LangGraph StateGraph for the retrieval workflow (contract v1.5).

    intent ──investment_advice / return_guarantee──▶ END (rule refusal)
      ├──weather──────────────────────────────────▶ weather ──▶ END
      ├──general_qa / small_talk──────────────────▶ general ──▶ END
      └──product_qa
            ▼
          rewrite ─▶ retrieve ──(web_search flag)──▶ web_search ──▶ rerank ──▶ judge ──▶ generate ──▶ compliance ──▶ END
                        │                                  │                 │          │
                        └─(no evidence, web_search=false)─┴─(no candidates)─┴─(judge insufficient → no evidence)─▶ END

``weather`` is ``h_weather``, ``general`` is ``i_general`` and ``web_search``
is ``j_web_search``. Streaming ``meta`` / ``stage`` / ``delta`` events are
emitted through LangGraph's custom stream writer and surfaced by ``run_graph``
as ``("custom", event)`` / ``("updates", {node: update})`` pairs.
"""

from __future__ import annotations

import threading
from typing import Any, Iterator

from langgraph.graph import END, StateGraph

from .nodes import (
    a_intent,
    b_rewrite,
    c_retrieve,
    d_rerank,
    e_judge,
    f_generate,
    g_compliance,
    h_weather,
    i_general,
    j_web_search,
)
from .state import QueryState

_compiled: Any | None = None
_lock = threading.Lock()


def route_after_intent(state: QueryState) -> str:
    intent = state.get("intent")
    if intent == "product_qa":
        return "rewrite"
    if intent == "weather":
        return "weather"
    if intent in ("small_talk", "general_qa"):
        return "general"
    return "end"


def route_after_retrieve(state: QueryState) -> str:
    if state.get("refused"):
        return "end"
    if state.get("web_search"):
        return "web_search"
    return "rerank" if state.get("candidates") else "end"


def route_after_web_search(state: QueryState) -> str:
    if state.get("refused") or not state.get("candidates"):
        return "end"
    return "rerank"


def route_after_rerank(state: QueryState) -> str:
    if state.get("refused") or not state.get("top_chunks"):
        return "end"
    return "judge"


def route_after_judge(state: QueryState) -> str:
    return "generate" if state.get("sufficient") else "end"


def route_after_generate(state: QueryState) -> str:
    """O3 (contract v1.6): a streaming output-guard early stop skips compliance."""
    return "end" if state.get("guard_aborted") else "compliance"


def build_graph() -> StateGraph:
    graph = StateGraph(QueryState)
    graph.add_node("intent", a_intent.run)
    graph.add_node("weather", h_weather.run)
    graph.add_node("general", i_general.run)
    graph.add_node("rewrite", b_rewrite.run)
    graph.add_node("retrieve", c_retrieve.run)
    graph.add_node("web_search", j_web_search.run)
    graph.add_node("rerank", d_rerank.run)
    graph.add_node("judge", e_judge.run)
    graph.add_node("generate", f_generate.run)
    graph.add_node("compliance", g_compliance.run)

    graph.set_entry_point("intent")
    graph.add_conditional_edges(
        "intent",
        route_after_intent,
        {"rewrite": "rewrite", "weather": "weather", "general": "general", "end": END},
    )
    graph.add_edge("weather", END)
    graph.add_edge("general", END)
    graph.add_edge("rewrite", "retrieve")
    graph.add_conditional_edges(
        "retrieve",
        route_after_retrieve,
        {"web_search": "web_search", "rerank": "rerank", "end": END},
    )
    graph.add_conditional_edges(
        "web_search",
        route_after_web_search,
        {"rerank": "rerank", "end": END},
    )
    graph.add_conditional_edges("rerank", route_after_rerank, {"judge": "judge", "end": END})
    graph.add_conditional_edges("judge", route_after_judge, {"generate": "generate", "end": END})
    graph.add_conditional_edges(
        "generate",
        route_after_generate,
        {"compliance": "compliance", "end": END},
    )
    graph.add_edge("compliance", END)
    return graph


def get_compiled_graph() -> Any:
    global _compiled
    if _compiled is not None:
        return _compiled
    with _lock:
        if _compiled is None:
            _compiled = build_graph().compile()
    return _compiled


def reset_graph() -> None:
    """Drop the compiled graph (mainly for tests)."""
    global _compiled
    with _lock:
        _compiled = None


def run_graph(state: QueryState) -> Iterator[tuple[str, Any]]:
    """Stream ``(mode, chunk)`` pairs with ``stream_mode=["custom", "updates"]``."""
    compiled = get_compiled_graph()
    for item in compiled.stream(state, stream_mode=["custom", "updates"]):
        if isinstance(item, tuple) and len(item) == 2:
            yield item[0], item[1]
        else:  # pragma: no cover - defensive for single-mode shapes
            yield "updates", item


__all__ = [
    "build_graph",
    "get_compiled_graph",
    "reset_graph",
    "run_graph",
    "route_after_intent",
    "route_after_retrieve",
    "route_after_web_search",
    "route_after_rerank",
    "route_after_judge",
    "route_after_generate",
]
