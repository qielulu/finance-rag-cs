"""Node f_index (stage ``indexing``) + collection bootstrap / document deletion.

Overwrite semantics (see contracts/api.md §2.1):
  1. ensure Milvus collection + Mongo ``chunks`` index (idempotent)
  2. delete old data: Milvus by doc_id -> Mongo chunks -> MinIO old images prefix
  3. upload new images to ``markdown/{doc_id}/images/...``
  4. insert Mongo chunks          -> progress 92
  5. insert Milvus vectors        -> progress 98
Any failure in steps 2-5 triggers best-effort cleanup and a warning; failures before
this node never touch existing chunks/vectors.
"""

from __future__ import annotations

from typing import Any

from pymongo import ASCENDING

from config.settings import settings
from processor.import_processor import mineru_client
from processor.import_processor.errors import (
    INTERNAL_ERROR,
    MILVUS_WRITE_FAILED,
    MINIO_WRITE_FAILED,
    MONGO_WRITE_FAILED,
    ImportPipelineError,
)
from processor.import_processor.state import ImportState, ProgressCb, ensure_warnings
from utils import milvus_utils, minio_utils, mongo_utils
from utils.logger import get_logger

logger = get_logger(__name__)

CHUNKS_COLLECTION = "chunks"
CHUNKS_INDEX_NAME = "idx_doc_chunk"
CLEANUP_WARNING = "新版本索引写入失败，已清理残留，请重新导入"


def _emit(progress_cb: ProgressCb | None, progress: int, message: str) -> None:
    if progress_cb is None:
        return
    try:
        progress_cb("indexing", progress, message)
    except Exception:  # noqa: BLE001
        logger.debug("progress_cb 异常（已忽略）", exc_info=True)


def ensure_mongo_chunks_index() -> None:
    """Idempotently create the ``(doc_id, chunk_index)`` index on Mongo ``chunks``."""
    coll = mongo_utils.get_collection(CHUNKS_COLLECTION)
    coll.create_index(
        [("doc_id", ASCENDING), ("chunk_index", ASCENDING)],
        name=CHUNKS_INDEX_NAME,
    )


def ensure_collection() -> None:
    """Idempotently ensure the Milvus collection and the Mongo chunks index exist.

    Raises on failure (callers such as ``run_import`` translate to ``MILVUS_WRITE_FAILED``).
    Never drops an existing collection, even if its schema differs.
    """
    milvus_utils.ensure_chunks_collection()
    ensure_mongo_chunks_index()


def _doc_filter(doc_id: str) -> str:
    return f'doc_id == "{milvus_utils.escape_milvus_string(doc_id)}"'


def _milvus_flush_quiet(client: Any, collection: str, doc_id: str) -> None:
    """Make recent writes/deletes visible immediately; failures are logged, never fatal."""
    flush = getattr(client, "flush", None)
    if not callable(flush):
        return
    try:
        flush(collection)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Milvus flush 失败（数据将延迟可见）doc_id=%s: %s", doc_id, type(exc).__name__)


def _milvus_delete_doc(client: Any, doc_id: str) -> None:
    collection = settings.CHUNKS_COLLECTION
    client.delete(collection_name=collection, filter=_doc_filter(doc_id))
    _milvus_flush_quiet(client, collection, doc_id)


def delete_document(doc_id: str) -> None:
    """Idempotently remove a document's chunks/vectors and MinIO objects.

    Cleans ``originals/{doc_id}/``, ``markdown/{doc_id}/`` (incl. images), Mongo
    ``chunks`` and Milvus entities for ``doc_id``. Missing data is not an error;
    infrastructure failures propagate to the caller (server -> 5xx).
    """
    bucket = settings.MINIO_BUCKET_NAME
    minio_utils.delete_prefix(bucket, f"originals/{doc_id}/")
    minio_utils.delete_prefix(bucket, f"markdown/{doc_id}/")
    mongo_utils.get_collection(CHUNKS_COLLECTION).delete_many({"doc_id": doc_id})
    client = milvus_utils.get_milvus_client()
    name = settings.CHUNKS_COLLECTION
    if client.has_collection(name):
        _milvus_delete_doc(client, doc_id)


def _cleanup_after_failure(doc_id: str, warnings: list[str]) -> None:
    """Best-effort cleanup of partially written data; each step is independent."""
    try:
        mongo_utils.get_collection(CHUNKS_COLLECTION).delete_many({"doc_id": doc_id})
    except Exception as exc:  # noqa: BLE001
        logger.warning("清理 Mongo chunks 失败 doc_id=%s: %s", doc_id, type(exc).__name__)
    try:
        client = milvus_utils.get_milvus_client()
        if client.has_collection(settings.CHUNKS_COLLECTION):
            _milvus_delete_doc(client, doc_id)
    except Exception as exc:  # noqa: BLE001
        logger.warning("清理 Milvus 实体失败 doc_id=%s: %s", doc_id, type(exc).__name__)
    try:
        minio_utils.delete_prefix(settings.MINIO_BUCKET_NAME, minio_utils.image_prefix(doc_id))
    except Exception as exc:  # noqa: BLE001
        logger.warning("清理 MinIO 图片失败 doc_id=%s: %s", doc_id, type(exc).__name__)
    warnings.append(CLEANUP_WARNING)


def _build_milvus_rows(
    doc_id: str,
    chunks: list[dict[str, Any]],
    dense: list[list[float]],
    sparse: list[dict[int, float]],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for i, chunk in enumerate(chunks):
        rows.append(
            {
                "chunk_id": chunk["_id"],
                "doc_id": doc_id,
                "product_name": str(chunk.get("product_name") or ""),
                "product_type": str(chunk.get("product_type") or "其他"),
                "risk_level": str(chunk.get("risk_level") or "未知"),
                "dense_vector": dense[i],
                "sparse_vector": sparse[i],
            }
        )
    return rows


def index_node(state: ImportState, progress_cb: ProgressCb | None = None) -> dict[str, Any]:
    doc_id = str(state.get("doc_id") or "")
    warnings = ensure_warnings(state)
    chunks = list(state.get("chunks") or [])
    dense = list(state.get("dense_vectors") or [])
    sparse = list(state.get("sparse_vectors") or [])
    images: dict[str, bytes] = dict(state.get("images") or {})
    collection = settings.CHUNKS_COLLECTION
    bucket = settings.MINIO_BUCKET_NAME

    # 1. ensure collection + Mongo index (idempotent)
    try:
        milvus_utils.ensure_chunks_collection()
    except Exception as exc:  # noqa: BLE001
        raise ImportPipelineError(
            MILVUS_WRITE_FAILED, f"Milvus 集合初始化失败：{type(exc).__name__}: {str(exc)[:200]}"
        ) from None
    try:
        ensure_mongo_chunks_index()
    except Exception as exc:  # noqa: BLE001
        raise ImportPipelineError(
            MONGO_WRITE_FAILED, f"Mongo chunks 索引初始化失败：{type(exc).__name__}: {str(exc)[:200]}"
        ) from None

    if len(dense) != len(chunks) or len(sparse) != len(chunks):
        raise ImportPipelineError(
            INTERNAL_ERROR,
            f"向量数量与分块数量不一致（chunks={len(chunks)}, dense={len(dense)}, sparse={len(sparse)}）",
        )

    _emit(progress_cb, 90, "正在写入分块存储与向量库")

    client = None
    try:
        client = milvus_utils.get_milvus_client()
    except Exception as exc:  # noqa: BLE001
        _cleanup_after_failure(doc_id, warnings)
        raise ImportPipelineError(
            MILVUS_WRITE_FAILED, f"连接 Milvus 失败：{type(exc).__name__}"
        ) from None

    # 2. delete old version: Milvus -> Mongo -> MinIO images prefix
    try:
        _milvus_delete_doc(client, doc_id)
    except Exception as exc:  # noqa: BLE001
        _cleanup_after_failure(doc_id, warnings)
        raise ImportPipelineError(
            MILVUS_WRITE_FAILED, f"删除旧 Milvus 向量失败：{type(exc).__name__}"
        ) from None
    try:
        mongo_utils.get_collection(CHUNKS_COLLECTION).delete_many({"doc_id": doc_id})
    except Exception as exc:  # noqa: BLE001
        _cleanup_after_failure(doc_id, warnings)
        raise ImportPipelineError(
            MONGO_WRITE_FAILED, f"删除旧 Mongo chunks 失败：{type(exc).__name__}"
        ) from None
    try:
        minio_utils.delete_prefix(bucket, minio_utils.image_prefix(doc_id))
    except Exception as exc:  # noqa: BLE001
        _cleanup_after_failure(doc_id, warnings)
        raise ImportPipelineError(
            MINIO_WRITE_FAILED, f"删除旧图片失败：{type(exc).__name__}"
        ) from None

    # 3. upload new images (relative references in normalized.md stay valid)
    for rel, data in images.items():
        try:
            minio_utils.put_bytes(
                bucket,
                minio_utils.image_key(doc_id, rel),
                data,
                content_type=mineru_client.image_content_type(rel),
            )
        except Exception as exc:  # noqa: BLE001
            _cleanup_after_failure(doc_id, warnings)
            raise ImportPipelineError(
                MINIO_WRITE_FAILED, f"写入图片到 MinIO 失败（{rel}）：{type(exc).__name__}"
            ) from None

    # 4. Mongo chunks
    try:
        mongo_utils.get_collection(CHUNKS_COLLECTION).insert_many(chunks, ordered=True)
    except Exception as exc:  # noqa: BLE001
        _cleanup_after_failure(doc_id, warnings)
        raise ImportPipelineError(
            MONGO_WRITE_FAILED, f"写入 Mongo chunks 失败：{type(exc).__name__}"
        ) from None
    _emit(progress_cb, 92, "正在写入分块存储与向量库")

    # 5. Milvus vectors
    try:
        rows = _build_milvus_rows(doc_id, chunks, dense, sparse)
        client.insert(collection_name=collection, data=rows)
    except Exception as exc:  # noqa: BLE001
        _cleanup_after_failure(doc_id, warnings)
        raise ImportPipelineError(
            MILVUS_WRITE_FAILED, f"写入 Milvus 向量失败：{type(exc).__name__}: {str(exc)[:200]}"
        ) from None
    # Make the new vectors immediately visible to searches/queries (Milvus default
    # consistency is eventual). A flush failure is non-fatal: data still becomes visible.
    _milvus_flush_quiet(client, collection, doc_id)
    _emit(progress_cb, 98, "正在写入分块存储与向量库")

    logger.info("索引完成 doc_id=%s: chunks=%d images=%d", doc_id, len(chunks), len(images))
    return {"warnings": warnings}


__all__ = [
    "CHUNKS_COLLECTION",
    "CHUNKS_INDEX_NAME",
    "CLEANUP_WARNING",
    "ensure_mongo_chunks_index",
    "ensure_collection",
    "delete_document",
    "index_node",
]
