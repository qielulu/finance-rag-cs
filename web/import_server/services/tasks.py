"""Background import executor: runs jobs sequentially and persists progress/outcome."""

from __future__ import annotations

import asyncio
import time

from utils import mongo_utils
from utils.logger import get_logger
from web.import_server.schemas import utcnow
from web.import_server.services import workflow_adapter as adapter

logger = get_logger(__name__)

DOCUMENTS_COLLECTION = "documents"
TASKS_COLLECTION = "import_tasks"

PROGRESS_STAGES = frozenset(
    {"converting", "cleaning", "metadata", "chunking", "embedding", "indexing"}
)
ZERO_CHUNK_ERROR_CODES = frozenset({"MILVUS_WRITE_FAILED", "MONGO_WRITE_FAILED"})
METADATA_KEYS = (
    "title",
    "product_name",
    "product_type",
    "risk_level",
    "effective_date",
    "source_type",
)
METADATA_DEFAULTS = {
    "title": "",
    "product_name": "",
    "product_type": "其他",
    "risk_level": "未知",
    "effective_date": "",
    "source_type": "other",
}
INTERNAL_ERROR_MESSAGE = "导入过程发生未预期错误，请查看服务端日志"


def _documents():
    return mongo_utils.get_collection(DOCUMENTS_COLLECTION)


def _tasks():
    return mongo_utils.get_collection(TASKS_COLLECTION)


def _elapsed_ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


def _make_progress_cb(task_id: str, doc_id: str):
    def progress_cb(stage: str, progress: int, message: str) -> None:
        if stage not in PROGRESS_STAGES:
            return
        try:
            now = utcnow()
            _tasks().update_one(
                {"_id": task_id},
                {
                    "$set": {
                        "status": "running",
                        "stage": stage,
                        "progress": int(progress),
                        "message": "" if message is None else str(message),
                    }
                },
            )
            _documents().update_one(
                {"_id": doc_id},
                {"$set": {"status": stage, "updated_at": now}},
            )
        except Exception:  # noqa: BLE001
            logger.exception(
                "更新导入进度失败 task_id=%s doc_id=%s stage=%s",
                task_id,
                doc_id,
                stage,
            )

    return progress_cb


def _mark_failed(
    task_id: str,
    doc_id: str,
    *,
    code: str,
    message: str,
    duration_ms: int,
    trace_id: str | None,
    finished_at,
) -> None:
    error = {"code": code, "message": message}
    current_task = None
    try:
        current_task = _tasks().find_one({"_id": task_id})
    except Exception:  # noqa: BLE001
        logger.exception("读取失败任务进度失败 task_id=%s", task_id)
    progress = 0
    if current_task:
        try:
            progress = int(current_task.get("progress", 0) or 0)
        except (TypeError, ValueError):
            progress = 0
    try:
        _tasks().update_one(
            {"_id": task_id},
            {
                "$set": {
                    "status": "failed",
                    "stage": "failed",
                    "progress": progress,
                    "message": "导入失败",
                    "error": error,
                    "trace_id": trace_id,
                    "finished_at": finished_at,
                    "duration_ms": duration_ms,
                }
            },
        )
    except Exception:  # noqa: BLE001
        logger.exception("更新失败任务记录失败 task_id=%s", task_id)

    doc_update = {
        "status": "failed",
        "error": error,
        "updated_at": finished_at,
    }
    if code in ZERO_CHUNK_ERROR_CODES:
        doc_update["chunk_count"] = 0
    try:
        _documents().update_one({"_id": doc_id}, {"$set": doc_update})
    except Exception:  # noqa: BLE001
        logger.exception("更新失败文档记录失败 doc_id=%s", doc_id)


def _mark_completed(task_id: str, doc_id: str, result, finished_at, elapsed_ms: int) -> None:
    duration = int(getattr(result, "duration_ms", 0) or 0)
    if duration <= 0:
        duration = elapsed_ms
    trace_id = getattr(result, "trace_id", None)

    task_update = {
        "status": "completed",
        "stage": "completed",
        "progress": 100,
        "message": "导入完成",
        "error": None,
        "trace_id": trace_id,
        "finished_at": finished_at,
        "duration_ms": duration,
    }
    try:
        _tasks().update_one({"_id": task_id}, {"$set": task_update})
    except Exception:  # noqa: BLE001
        logger.exception("更新完成任务记录失败 task_id=%s", task_id)

    current_doc = None
    try:
        current_doc = _documents().find_one({"_id": doc_id})
    except Exception:  # noqa: BLE001
        logger.exception("读取文档元数据失败 doc_id=%s", doc_id)
    current_doc = current_doc or {}
    meta = getattr(result, "metadata", None) or {}
    meta_update = {}
    for key in METADATA_KEYS:
        if key in meta:
            value = meta[key]
        elif key in current_doc:
            value = current_doc[key]
        else:
            value = METADATA_DEFAULTS[key]
        if key == "effective_date" and value is None:
            value = ""
        meta_update[key] = value

    doc_update = {
        "status": "completed",
        "error": None,
        "chunk_count": int(getattr(result, "chunk_count", 0) or 0),
        "md_object_key": getattr(result, "md_object_key", None),
        "updated_at": finished_at,
    }
    doc_update.update(meta_update)
    try:
        _documents().update_one({"_id": doc_id}, {"$set": doc_update})
    except Exception:  # noqa: BLE001
        logger.exception("更新完成文档记录失败 doc_id=%s", doc_id)


async def _run_one(job: dict) -> None:
    doc_id = job["doc_id"]
    task_id = job["task_id"]
    started = time.monotonic()
    try:
        _tasks().update_one(
            {"_id": task_id},
            {
                "$set": {
                    "status": "running",
                    "started_at": utcnow(),
                    "message": "开始导入",
                }
            },
        )
    except Exception:  # noqa: BLE001
        logger.exception("标记任务开始失败 task_id=%s", task_id)

    progress_cb = _make_progress_cb(task_id, doc_id)
    result = None
    unexpected_exc: Exception | None = None
    try:
        result = await asyncio.to_thread(
            adapter.run_import,
            doc_id,
            job.get("original_object_key", ""),
            job.get("file_type", ""),
            job.get("filename", ""),
            task_id,
            progress_cb,
        )
    except Exception as exc:  # noqa: BLE001
        unexpected_exc = exc
        logger.exception("导入任务执行异常 task_id=%s doc_id=%s", task_id, doc_id)

    finished_at = utcnow()
    elapsed_ms = _elapsed_ms(started)

    if unexpected_exc is not None:
        _mark_failed(
            task_id,
            doc_id,
            code="INTERNAL_ERROR",
            message=INTERNAL_ERROR_MESSAGE,
            duration_ms=elapsed_ms,
            trace_id=None,
            finished_at=finished_at,
        )
        return

    status = getattr(result, "status", None) if result is not None else None
    if status == "completed":
        _mark_completed(task_id, doc_id, result, finished_at, elapsed_ms)
        return

    if result is not None:
        code = getattr(result, "error_code", None) or "INTERNAL_ERROR"
        message = getattr(result, "error_message", None)
        if not message:
            message = (
                INTERNAL_ERROR_MESSAGE if code == "INTERNAL_ERROR" else "导入失败"
            )
        duration = int(getattr(result, "duration_ms", 0) or 0)
        if duration <= 0:
            duration = elapsed_ms
        trace_id = getattr(result, "trace_id", None)
    else:
        code = "INTERNAL_ERROR"
        message = INTERNAL_ERROR_MESSAGE
        duration = elapsed_ms
        trace_id = None

    _mark_failed(
        task_id,
        doc_id,
        code=str(code),
        message=str(message),
        duration_ms=duration,
        trace_id=trace_id,
        finished_at=finished_at,
    )


async def process_jobs(jobs: list[dict]) -> None:
    """Run jobs one by one; never let an exception escape the background task."""
    for job in jobs or []:
        try:
            await _run_one(job)
        except Exception:  # noqa: BLE001
            logger.exception(
                "处理导入任务时发生未捕获异常 doc_id=%s task_id=%s",
                job.get("doc_id") if isinstance(job, dict) else None,
                job.get("task_id") if isinstance(job, dict) else None,
            )


__all__ = ["process_jobs"]
