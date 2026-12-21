"""Shared state passed through the import pipeline nodes."""

from __future__ import annotations

from typing import Any, Callable, TypedDict

# progress_cb(stage, progress, message); exceptions raised by it are swallowed by the service.
ProgressCb = Callable[[str, int, str], None]


class ImportState(TypedDict, total=False):
    # ---- inputs -------------------------------------------------------------
    doc_id: str
    task_id: str
    original_object_key: str
    file_type: str
    filename: str

    # ---- a_parse ------------------------------------------------------------
    raw_md: str
    images: dict[str, bytes]      # key = path relative to the MinerU ``images/`` dir
    image_count: int

    # ---- b_clean / c_metadata ----------------------------------------------
    cleaned_md: str
    metadata: dict[str, Any]
    md_object_key: str

    # ---- d_chunk ------------------------------------------------------------
    chunks: list[dict[str, Any]]

    # ---- e_embed ------------------------------------------------------------
    dense_vectors: list[list[float]]
    sparse_vectors: list[dict[int, float]]

    # ---- error / diagnostics ------------------------------------------------
    error_code: str | None
    error_message: str | None
    warnings: list[str]
    trace_id: str | None


def ensure_warnings(state: ImportState) -> list[str]:
    """Return the state's warnings list, creating it on the state if missing.

    The list is mutated in place so warnings recorded before an exception are still
    visible to the service after the node aborts.
    """
    warnings = state.get("warnings")
    if warnings is None:
        warnings = []
        state["warnings"] = warnings
    return warnings


__all__ = ["ImportState", "ProgressCb", "ensure_warnings"]
