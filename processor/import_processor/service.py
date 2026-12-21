"""Public service API of the import workflow (``contracts/api.md`` §2.1).

    from processor.import_processor.service import (
        ImportResult, run_import, delete_document, ensure_collection,
    )
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable, Literal

from processor.import_processor import graph
from processor.import_processor.errors import INTERNAL_ERROR, ImportPipelineError
from processor.import_processor.nodes import f_index
from processor.import_processor.observability import ImportTracer
from processor.import_processor.state import ImportState
from utils.logger import get_logger

logger = get_logger(__name__)

INTERNAL_ERROR_MESSAGE = "导入过程发生内部错误，请稍后重试"


@dataclass
class ImportResult:
    doc_id: str
    status: Literal["completed", "failed"]
    chunk_count: int = 0
    md_object_key: str | None = None
    metadata: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None
    duration_ms: int = 0
    trace_id: str | None = None


def _make_safe_progress(cb: Callable[[str, int, str], None] | None) -> Callable[[str, int, str], None]:
    def emit(stage: str, progress: int, message: str) -> None:
        if cb is None:
            return
        try:
            cb(stage, int(progress), str(message))
        except Exception as exc:  # noqa: BLE001 - callback failures must never break import
            logger.warning("progress_cb 回调异常（已忽略）: %s", type(exc).__name__)

    return emit


def run_import(
    doc_id: str,
    original_object_key: str,
    file_type: str,
    filename: str,
    task_id: str,
    progress_cb: Callable[[str, int, str], None] | None = None,
) -> ImportResult:
    """Run the full import pipeline synchronously.

    Business failures never raise: the result has ``status="failed"`` with
    ``error_code``/``error_message``. ``duration_ms`` is always filled.
    """
    started = time.perf_counter()
    warnings: list[str] = []
    state: ImportState = {
        "doc_id": doc_id,
        "task_id": task_id,
        "original_object_key": original_object_key,
        "file_type": file_type,
        "filename": filename,
        "raw_md": "",
        "images": {},
        "image_count": 0,
        "cleaned_md": "",
        "metadata": {},
        "md_object_key": None,  # type: ignore[typeddict-item]
        "chunks": [],
        "dense_vectors": [],
        "sparse_vectors": [],
        "error_code": None,
        "error_message": None,
        "warnings": warnings,
        "trace_id": None,
    }
    safe_progress = _make_safe_progress(progress_cb)
    tracer = ImportTracer(doc_id=doc_id, filename=filename, file_type=file_type, task_id=task_id)

    status: Literal["completed", "failed"] = "completed"
    error_code: str | None = None
    error_message: str | None = None

    try:
        graph.run_pipeline(state, safe_progress, tracer)
        safe_progress("completed", 100, "导入完成")
    except ImportPipelineError as exc:
        status = "failed"
        error_code = exc.code
        error_message = exc.message
        logger.warning("导入失败 doc_id=%s task_id=%s code=%s message=%s", doc_id, task_id, exc.code, exc.message)
    except Exception:  # noqa: BLE001 - outermost catch-all
        logger.exception("导入发生未预期异常 doc_id=%s task_id=%s", doc_id, task_id)
        status = "failed"
        error_code = INTERNAL_ERROR
        error_message = INTERNAL_ERROR_MESSAGE

    duration_ms = int((time.perf_counter() - started) * 1000)
    chunk_count = len(state.get("chunks") or []) if status == "completed" else 0
    result = ImportResult(
        doc_id=doc_id,
        status=status,
        chunk_count=chunk_count,
        md_object_key=state.get("md_object_key") or None,
        metadata=dict(state.get("metadata") or {}),
        warnings=list(state.get("warnings") or []),
        error_code=error_code,
        error_message=error_message,
        duration_ms=duration_ms,
        trace_id=None,
    )

    tracer.finish(
        {
            "status": status,
            "chunk_count": result.chunk_count,
            "error_code": error_code,
            "duration_ms": duration_ms,
            "warnings": len(result.warnings),
        }
    )
    result.trace_id = tracer.trace_id
    state["trace_id"] = tracer.trace_id

    logger.info(
        "导入结束 doc_id=%s task_id=%s status=%s chunks=%d duration_ms=%d trace_id=%s",
        doc_id,
        task_id,
        result.status,
        result.chunk_count,
        result.duration_ms,
        result.trace_id or "-",
    )
    return result


def delete_document(doc_id: str) -> None:
    """Idempotently delete a document's chunks, vectors and MinIO objects (originals + markdown)."""
    f_index.delete_document(doc_id)


def ensure_collection() -> None:
    """Idempotently ensure the Milvus chunks collection and Mongo ``chunks`` index exist.

    Raises on infrastructure failure (never drops an existing collection).
    """
    f_index.ensure_collection()


__all__ = ["ImportResult", "run_import", "delete_document", "ensure_collection", "INTERNAL_ERROR_MESSAGE"]
