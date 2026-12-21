"""Document/task API routes (all admin-only)."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, BackgroundTasks, Depends, File, Query, UploadFile

from config.settings import settings
from utils import minio_utils
from utils.logger import get_logger
from web.common.auth import CurrentUser, require_admin
from web.import_server.errors import ApiError
from web.import_server.schemas import PasteRequest
from web.import_server.services import documents as document_service
from web.import_server.services import tasks as task_service
from web.import_server.services import workflow_adapter as adapter

logger = get_logger(__name__)

router = APIRouter(prefix="/api", tags=["documents"])


@router.get("/documents")
def list_documents(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: str | None = Query(default=None),
    q: str | None = Query(default=None),
    user: CurrentUser = Depends(require_admin),
) -> dict:
    return document_service.list_documents(
        page=page, page_size=page_size, status=status, q=q
    )


@router.post("/documents/upload", status_code=202)
async def upload_documents(
    background_tasks: BackgroundTasks,
    files: list[UploadFile] | None = File(default=None),
    user: CurrentUser = Depends(require_admin),
) -> dict:
    uploads: list[tuple[str, bytes]] = []
    for upload in files or []:
        data = await upload.read()
        uploads.append((upload.filename or "", data))

    items = document_service.validate_upload_batch(uploads)
    jobs = document_service.ingest(items, user.username)
    background_tasks.add_task(task_service.process_jobs, jobs)
    return {
        "items": [
            {
                "doc_id": job["doc_id"],
                "task_id": job["task_id"],
                "filename": job["filename"],
                "status": "queued",
            }
            for job in jobs
        ]
    }


@router.post("/documents/paste", status_code=202)
def paste_document(
    background_tasks: BackgroundTasks,
    body: PasteRequest,
    user: CurrentUser = Depends(require_admin),
) -> dict:
    item = document_service.validate_paste(body.filename, body.content)
    jobs = document_service.ingest([item], user.username)
    job = jobs[0]
    background_tasks.add_task(task_service.process_jobs, jobs)
    return {
        "doc_id": job["doc_id"],
        "task_id": job["task_id"],
        "filename": job["filename"],
        "status": "queued",
    }


@router.get("/documents/{doc_id}")
def get_document(
    doc_id: str,
    user: CurrentUser = Depends(require_admin),
) -> dict:
    return document_service.get_document_detail(doc_id)


@router.get("/documents/{doc_id}/chunks")
def list_document_chunks(
    doc_id: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    user: CurrentUser = Depends(require_admin),
) -> dict:
    return document_service.list_chunks(doc_id, page=page, page_size=page_size)


@router.post("/documents/{doc_id}/reimport", status_code=202)
def reimport_document(
    doc_id: str,
    background_tasks: BackgroundTasks,
    user: CurrentUser = Depends(require_admin),
) -> dict:
    task_id, job = document_service.reimport_document(doc_id, user.username)
    background_tasks.add_task(task_service.process_jobs, [job])
    return {"doc_id": doc_id, "task_id": task_id, "status": "queued"}


@router.delete("/documents/{doc_id}")
async def delete_document(
    doc_id: str,
    user: CurrentUser = Depends(require_admin),
) -> dict:
    doc = document_service.require_document(doc_id)
    document_service.assert_not_busy(doc)
    try:
        await asyncio.to_thread(adapter.delete_document, doc_id)
        # per contracts/data-model.md §5 the import server removes originals/{doc_id}/
        await asyncio.to_thread(
            minio_utils.delete_prefix,
            settings.MINIO_BUCKET_NAME,
            f"originals/{doc_id}/",
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("删除文档数据失败 doc_id=%s", doc_id)
        raise ApiError(500, "删除文档数据失败，请稍后重试") from exc
    document_service.delete_document_records(doc_id)
    return {"ok": True}


@router.get("/tasks/{task_id}")
def get_task(
    task_id: str,
    user: CurrentUser = Depends(require_admin),
) -> dict:
    return document_service.get_task(task_id)


__all__ = ["router"]
