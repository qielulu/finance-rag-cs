"""Document/task persistence, validation and query logic for the import server."""

from __future__ import annotations

import hashlib
import re
import uuid
from dataclasses import dataclass
from datetime import datetime

from config.settings import settings
from utils import minio_utils, mongo_utils
from utils.logger import get_logger
from web.import_server.errors import ApiError
from web.import_server.schemas import (
    basename,
    file_extension,
    file_stem,
    normalize_filename,
    serialize_chunk,
    serialize_document_detail,
    serialize_document_list_item,
    serialize_task,
    utcnow,
)

logger = get_logger(__name__)

DOCUMENTS_COLLECTION = "documents"
TASKS_COLLECTION = "import_tasks"
CHUNKS_COLLECTION = "chunks"

ALLOWED_EXTENSIONS = ("pdf", "docx", "doc", "md", "txt")
MAX_FILENAME_LEN = 120
UPLOAD_ERROR_DETAIL = "文件校验失败"

VALID_DOCUMENT_STATUSES = (
    "queued",
    "converting",
    "cleaning",
    "metadata",
    "chunking",
    "embedding",
    "indexing",
    "completed",
    "failed",
)
ACTIVE_DOCUMENT_STATUSES = (
    "queued",
    "converting",
    "cleaning",
    "metadata",
    "chunking",
    "embedding",
    "indexing",
)
ACTIVE_TASK_STATUSES = ("queued", "running")

MD_PREVIEW_LIMIT = 8000

CONTENT_TYPES = {
    "pdf": "application/pdf",
    "md": "text/markdown; charset=utf-8",
    "txt": "text/plain; charset=utf-8",
    "doc": "application/octet-stream",
    "docx": "application/octet-stream",
}

METADATA_KEYS = (
    "title",
    "product_name",
    "product_type",
    "risk_level",
    "effective_date",
    "source_type",
)


def _documents():
    return mongo_utils.get_collection(DOCUMENTS_COLLECTION)


def _tasks():
    return mongo_utils.get_collection(TASKS_COLLECTION)


def _chunks():
    return mongo_utils.get_collection(CHUNKS_COLLECTION)


@dataclass
class IngestItem:
    filename: str
    filename_norm: str
    file_type: str
    source: str
    data: bytes
    file_size: int
    sha256: str


def content_type_for(file_type: str) -> str:
    return CONTENT_TYPES.get(file_type, "application/octet-stream")


def has_active_task(doc_id: str) -> bool:
    task = _tasks().find_one(
        {"doc_id": doc_id, "status": {"$in": list(ACTIVE_TASK_STATUSES)}}
    )
    return task is not None


def is_document_active(doc: dict) -> bool:
    status = doc.get("status", "queued")
    return status in ACTIVE_DOCUMENT_STATUSES


def _is_busy(doc: dict) -> bool:
    return is_document_active(doc) or has_active_task(doc.get("_id", ""))


def _check_active_conflicts(items: list[IngestItem]) -> None:
    for item in items:
        existing = _documents().find_one({"filename_norm": item.filename_norm})
        if existing and _is_busy(existing):
            raise ApiError(
                409,
                f"文档「{item.filename}」正在导入中，请稍后再试",
            )


def validate_upload_batch(uploads: list[tuple[str, bytes]]) -> list[IngestItem]:
    """Validate the whole batch before creating any document or uploading any object."""
    max_files = int(settings.MAX_FILES_PER_REQUEST)
    if len(uploads) == 0 or len(uploads) > max_files:
        raise ApiError(
            400,
            UPLOAD_ERROR_DETAIL,
            errors=[{"filename": "", "reason": f"一次最多上传 {max_files} 个文件"}],
        )

    max_bytes = int(settings.MAX_UPLOAD_MB) * 1024 * 1024
    errors: list[dict] = []
    items: list[IngestItem] = []
    seen: set[str] = set()

    for raw_name, data in uploads:
        name = basename(raw_name)
        if not name:
            errors.append({"filename": name, "reason": "文件名不能为空"})
            continue
        if len(name) > MAX_FILENAME_LEN:
            errors.append(
                {"filename": name, "reason": f"文件名过长（最多 {MAX_FILENAME_LEN} 字符）"}
            )
            continue
        ext = file_extension(name)
        if ext not in ALLOWED_EXTENSIONS:
            errors.append(
                {
                    "filename": name,
                    "reason": "不支持的文件类型，仅支持 .pdf / .docx / .doc / .md / .txt",
                }
            )
            continue
        size = len(data or b"")
        if size == 0:
            errors.append({"filename": name, "reason": "文件内容为空"})
            continue
        if size > max_bytes:
            errors.append(
                {
                    "filename": name,
                    "reason": f"文件超过 {int(settings.MAX_UPLOAD_MB)}MB 限制",
                }
            )
            continue
        norm = normalize_filename(name)
        if norm in seen:
            errors.append(
                {"filename": name, "reason": f"同一批中存在同名文件：{name}"}
            )
            continue
        seen.add(norm)
        payload = bytes(data)
        items.append(
            IngestItem(
                filename=name,
                filename_norm=norm,
                file_type=ext,
                source="upload",
                data=payload,
                file_size=size,
                sha256=hashlib.sha256(payload).hexdigest(),
            )
        )

    if errors:
        raise ApiError(400, UPLOAD_ERROR_DETAIL, errors=errors)
    return items


def validate_paste(filename: str | None, content: str | None) -> IngestItem:
    raw_content = content if isinstance(content, str) else ""
    if not raw_content.strip():
        raise ApiError(400, "粘贴内容不能为空")
    if len(raw_content) > int(settings.MAX_PASTE_CHARS):
        raise ApiError(
            400, f"粘贴内容过长（最多 {int(settings.MAX_PASTE_CHARS)} 字符）"
        )

    final_name = ""
    if filename is not None and str(filename).strip():
        final_name = basename(str(filename))
    if not final_name:
        final_name = f"粘贴文本-{datetime.now().strftime('%Y%m%d-%H%M%S')}.md"
    elif not final_name.lower().endswith(".md"):
        final_name = final_name + ".md"
    if len(final_name) > MAX_FILENAME_LEN:
        raise ApiError(400, f"文件名过长（最多 {MAX_FILENAME_LEN} 字符）")

    payload = raw_content.encode("utf-8")
    return IngestItem(
        filename=final_name,
        filename_norm=normalize_filename(final_name),
        file_type="md",
        source="paste",
        data=payload,
        file_size=len(payload),
        sha256=hashlib.sha256(payload).hexdigest(),
    )


def _best_effort_remove_new_objects(new_doc_ids: list[str]) -> None:
    seen: set[str] = set()
    for doc_id in new_doc_ids:
        if not doc_id or doc_id in seen:
            continue
        seen.add(doc_id)
        try:
            minio_utils.delete_prefix(
                settings.MINIO_BUCKET_NAME, f"originals/{doc_id}/"
            )
        except Exception:  # noqa: BLE001
            logger.exception("清理新上传对象失败 doc_id=%s", doc_id)


def ingest(items: list[IngestItem], actor: str) -> list[dict]:
    """Write originals to MinIO, upsert documents/tasks and return queued jobs."""
    _check_active_conflicts(items)
    docs = _documents()
    tasks = _tasks()

    existing_by_norm: dict[str, dict] = {}
    for item in items:
        existing = docs.find_one({"filename_norm": item.filename_norm})
        if existing:
            existing_by_norm[item.filename_norm] = existing

    prepared: list[dict] = []
    for item in items:
        existing = existing_by_norm.get(item.filename_norm)
        doc_id = existing["_id"] if existing else uuid.uuid4().hex
        key = minio_utils.original_key(doc_id, item.file_type)
        prepared.append(
            {
                "item": item,
                "existing": existing,
                "doc_id": doc_id,
                "key": key,
            }
        )

    new_doc_ids: list[str] = []
    try:
        for entry in prepared:
            item = entry["item"]
            minio_utils.put_bytes(
                settings.MINIO_BUCKET_NAME,
                entry["key"],
                item.data,
                content_type_for(item.file_type),
            )
            if entry["existing"] is None:
                new_doc_ids.append(entry["doc_id"])
    except Exception as exc:  # noqa: BLE001
        logger.exception("上传原始文件到 MinIO 失败")
        _best_effort_remove_new_objects(new_doc_ids)
        raise ApiError(500, "文件存储失败，请稍后重试") from exc

    now = utcnow()
    jobs: list[dict] = []
    inserted_doc_ids: list[str] = []
    inserted_task_ids: list[str] = []
    try:
        for entry in prepared:
            item: IngestItem = entry["item"]
            existing: dict | None = entry["existing"]
            doc_id: str = entry["doc_id"]
            task_id = uuid.uuid4().hex

            if existing is not None:
                docs.update_one(
                    {"_id": doc_id},
                    {
                        "$set": {
                            "filename": item.filename,
                            "filename_norm": item.filename_norm,
                            "file_type": item.file_type,
                            "file_size": item.file_size,
                            "sha256": item.sha256,
                            "source": item.source,
                            "original_object_key": entry["key"],
                            "status": "queued",
                            "error": None,
                            "created_by": actor,
                            "updated_at": now,
                        }
                    },
                )
            else:
                stem = file_stem(item.filename)
                document = {
                    "_id": doc_id,
                    "filename": item.filename,
                    "filename_norm": item.filename_norm,
                    "file_type": item.file_type,
                    "file_size": item.file_size,
                    "sha256": item.sha256,
                    "source": item.source,
                    "original_object_key": entry["key"],
                    "md_object_key": None,
                    "status": "queued",
                    "error": None,
                    "title": stem,
                    "product_name": stem,
                    "product_type": "其他",
                    "risk_level": "未知",
                    "effective_date": None,
                    "source_type": "other",
                    "chunk_count": 0,
                    "created_by": actor,
                    "created_at": now,
                    "updated_at": now,
                }
                docs.insert_one(document)
                inserted_doc_ids.append(doc_id)

            task = {
                "_id": task_id,
                "doc_id": doc_id,
                "status": "queued",
                "stage": "queued",
                "progress": 0,
                "message": "排队中",
                "error": None,
                "trace_id": None,
                "created_by": actor,
                "created_at": now,
                "started_at": None,
                "finished_at": None,
                "duration_ms": None,
            }
            tasks.insert_one(task)
            inserted_task_ids.append(task_id)
            jobs.append(
                {
                    "doc_id": doc_id,
                    "task_id": task_id,
                    "original_object_key": entry["key"],
                    "file_type": item.file_type,
                    "filename": item.filename,
                }
            )
    except Exception as exc:  # noqa: BLE001
        logger.exception("保存文档/导入任务记录失败")
        for task_id in inserted_task_ids:
            try:
                tasks.delete_one({"_id": task_id})
            except Exception:  # noqa: BLE001
                logger.exception("回滚任务记录失败 task_id=%s", task_id)
        for doc_id in inserted_doc_ids:
            try:
                docs.delete_one({"_id": doc_id})
            except Exception:  # noqa: BLE001
                logger.exception("回滚文档记录失败 doc_id=%s", doc_id)
        _best_effort_remove_new_objects(new_doc_ids)
        raise ApiError(500, "保存文档记录失败，请稍后重试") from exc

    return jobs


def list_documents(
    page: int,
    page_size: int,
    status: str | None,
    q: str | None,
) -> dict:
    if status not in (None, ""):
        if status not in VALID_DOCUMENT_STATUSES:
            raise ApiError(400, "无效的状态筛选")

    filt: dict = {}
    if status:
        filt["status"] = status
    if q:
        pattern = re.escape(q)
        filt["$or"] = [
            {"filename": {"$regex": pattern, "$options": "i"}},
            {"title": {"$regex": pattern, "$options": "i"}},
            {"product_name": {"$regex": pattern, "$options": "i"}},
        ]

    collection = _documents()
    total = collection.count_documents(filt)
    cursor = (
        collection.find(filt)
        .sort([("updated_at", -1), ("_id", -1)])
        .skip((page - 1) * page_size)
        .limit(page_size)
    )
    items = [serialize_document_list_item(doc) for doc in cursor]
    return {"items": items, "total": total, "page": page, "page_size": page_size}


def require_document(doc_id: str) -> dict:
    doc = _documents().find_one({"_id": doc_id})
    if not doc:
        raise ApiError(404, "文档不存在")
    return doc


def get_document_detail(doc_id: str) -> dict:
    doc = require_document(doc_id)
    md_preview = ""
    md_key = doc.get("md_object_key")
    if md_key:
        try:
            raw = minio_utils.get_bytes(settings.MINIO_BUCKET_NAME, md_key)
            md_preview = raw.decode("utf-8", errors="replace")[:MD_PREVIEW_LIMIT]
        except Exception as exc:  # noqa: BLE001
            logger.warning("读取 Markdown 预览失败 doc_id=%s: %s", doc_id, exc)
            md_preview = ""

    latest = (
        _tasks()
        .find({"doc_id": doc_id})
        .sort([("created_at", -1), ("_id", -1)])
        .limit(1)
    )
    latest_task_id = None
    for task in latest:
        latest_task_id = task.get("_id")
        break
    return {
        "document": serialize_document_detail(doc),
        "md_preview": md_preview,
        "latest_task_id": latest_task_id,
    }


def list_chunks(doc_id: str, page: int, page_size: int) -> dict:
    require_document(doc_id)
    collection = _chunks()
    filt = {"doc_id": doc_id}
    total = collection.count_documents(filt)
    cursor = (
        collection.find(filt)
        .sort([("chunk_index", 1)])
        .skip((page - 1) * page_size)
        .limit(page_size)
    )
    items = [serialize_chunk(chunk) for chunk in cursor]
    return {"items": items, "total": total, "page": page, "page_size": page_size}


def reimport_document(doc_id: str, actor: str) -> tuple[str, dict]:
    doc = require_document(doc_id)
    if _is_busy(doc):
        raise ApiError(409, "文档正在导入中，请稍后再试")

    now = utcnow()
    task_id = uuid.uuid4().hex
    task = {
        "_id": task_id,
        "doc_id": doc_id,
        "status": "queued",
        "stage": "queued",
        "progress": 0,
        "message": "排队中",
        "error": None,
        "trace_id": None,
        "created_by": actor,
        "created_at": now,
        "started_at": None,
        "finished_at": None,
        "duration_ms": None,
    }
    _tasks().insert_one(task)
    _documents().update_one(
        {"_id": doc_id},
        {"$set": {"status": "queued", "error": None, "updated_at": now}},
    )
    job = {
        "doc_id": doc_id,
        "task_id": task_id,
        "original_object_key": doc.get("original_object_key", ""),
        "file_type": doc.get("file_type", ""),
        "filename": doc.get("filename", ""),
    }
    return task_id, job


def assert_not_busy(doc: dict) -> None:
    if _is_busy(doc):
        raise ApiError(409, "文档正在导入中，请稍后再试")


def delete_document_records(doc_id: str) -> None:
    _documents().delete_one({"_id": doc_id})
    _tasks().delete_many({"doc_id": doc_id})


def get_task(task_id: str) -> dict:
    task = _tasks().find_one({"_id": task_id})
    if not task:
        raise ApiError(404, "任务不存在")
    return serialize_task(task)
