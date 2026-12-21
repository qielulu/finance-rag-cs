"""Sequential pipeline runner: a_parse -> b_clean -> c_metadata -> d_chunk -> e_embed -> f_index.

Equivalent to a LangGraph ``StateGraph`` linear chain; each node is a plain function
``node(state, progress_cb) -> partial_update`` so it stays directly unit-testable.
"""

from __future__ import annotations

from typing import Any, Callable

from processor.import_processor.nodes import (
    a_parse,
    b_clean,
    c_metadata,
    d_chunk,
    e_embed,
    f_index,
)
from processor.import_processor.state import ImportState, ProgressCb
from utils.logger import get_logger

logger = get_logger(__name__)

NodeFn = Callable[[ImportState, ProgressCb | None], dict[str, Any]]


def _parse_summary(state: ImportState) -> dict[str, Any]:
    return {
        "file_type": state.get("file_type"),
        "raw_chars": len(state.get("raw_md") or ""),
        "image_count": int(state.get("image_count") or 0),
    }


def _clean_summary(state: ImportState) -> dict[str, Any]:
    return {"cleaned_chars": len(state.get("cleaned_md") or "")}


def _metadata_summary(state: ImportState) -> dict[str, Any]:
    meta = state.get("metadata") or {}
    return {
        "product_type": meta.get("product_type"),
        "risk_level": meta.get("risk_level"),
        "source_type": meta.get("source_type"),
        "effective_date": meta.get("effective_date"),
    }


def _chunk_summary(state: ImportState) -> dict[str, Any]:
    return {"chunk_count": len(state.get("chunks") or [])}


def _embed_summary(state: ImportState) -> dict[str, Any]:
    return {"vector_count": len(state.get("dense_vectors") or [])}


def _index_summary(state: ImportState) -> dict[str, Any]:
    return {"chunk_count": len(state.get("chunks") or [])}


# (span name, node, summarize state after the node)
PIPELINE: tuple[tuple[str, NodeFn, Callable[[ImportState], dict[str, Any]]], ...] = (
    ("parse", a_parse.parse_node, _parse_summary),
    ("clean", b_clean.clean_node, _clean_summary),
    ("metadata", c_metadata.metadata_node, _metadata_summary),
    ("chunk", d_chunk.chunk_node, _chunk_summary),
    ("embed", e_embed.embed_node, _embed_summary),
    ("index", f_index.index_node, _index_summary),
)


def run_pipeline(state: ImportState, progress_cb: ProgressCb | None = None, tracer: Any = None) -> ImportState:
    """Run all nodes in order, merging each node's partial update into ``state``."""
    for name, node, summarize in PIPELINE:
        if tracer is None:
            state.update(node(state, progress_cb))
            continue
        with tracer.span(name) as info:
            state.update(node(state, progress_cb))
            info.update(summarize(state))
    return state


__all__ = ["PIPELINE", "run_pipeline"]
