"""Adapter boundary between the import server and the import workflow.

Only this module dispatches on ``WORKFLOW_MODE``.  Routes and services must
never branch on real/mock mode themselves.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from config.settings import settings


@dataclass
class ImportResultView:
    doc_id: str
    status: str  # "completed" | "failed"
    chunk_count: int = 0
    md_object_key: str | None = None
    metadata: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None
    duration_ms: int = 0
    trace_id: str | None = None


def _mode() -> str:
    return (settings.WORKFLOW_MODE or "").strip().lower()


def _load_real():
    try:
        from processor.import_processor.service import (
            delete_document as _delete_document,
            run_import as _run_import,
        )
    except (ImportError, AttributeError) as exc:
        raise RuntimeError(f"导入工作流模块未就绪：{exc}") from exc
    if not callable(_run_import) or not callable(_delete_document):
        raise RuntimeError("导入工作流模块未就绪：缺少 run_import/delete_document")
    return _run_import, _delete_document


def _to_view(result: Any, doc_id: str) -> ImportResultView:
    return ImportResultView(
        doc_id=str(getattr(result, "doc_id", None) or doc_id),
        status=str(getattr(result, "status", "failed") or "failed"),
        chunk_count=int(getattr(result, "chunk_count", 0) or 0),
        md_object_key=getattr(result, "md_object_key", None),
        metadata=dict(getattr(result, "metadata", None) or {}),
        warnings=list(getattr(result, "warnings", None) or []),
        error_code=getattr(result, "error_code", None),
        error_message=getattr(result, "error_message", None),
        duration_ms=int(getattr(result, "duration_ms", 0) or 0),
        trace_id=getattr(result, "trace_id", None),
    )


def run_import(
    doc_id: str,
    original_object_key: str,
    file_type: str,
    filename: str,
    task_id: str,
    progress_cb: Callable[[str, int, str], None] | None = None,
) -> ImportResultView:
    mode = _mode()
    if mode == "mock":
        from web.import_server.services import mock_adapter

        return mock_adapter.run_import(
            doc_id, original_object_key, file_type, filename, task_id, progress_cb
        )
    if mode != "real":
        raise RuntimeError(f"不支持的 WORKFLOW_MODE：{settings.WORKFLOW_MODE!r}")

    run_import_fn, _ = _load_real()
    result = run_import_fn(
        doc_id, original_object_key, file_type, filename, task_id, progress_cb
    )
    return _to_view(result, doc_id)


def delete_document(doc_id: str) -> None:
    mode = _mode()
    if mode == "mock":
        from web.import_server.services import mock_adapter

        return mock_adapter.delete_document(doc_id)
    if mode != "real":
        raise RuntimeError(f"不支持的 WORKFLOW_MODE：{settings.WORKFLOW_MODE!r}")

    _, delete_fn = _load_real()
    delete_fn(doc_id)


__all__ = ["ImportResultView", "delete_document", "run_import"]
