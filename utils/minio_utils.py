"""MinIO client helpers, bucket bootstrap and object-key conventions.

Key layout (bucket ``MINIO_BUCKET_NAME``, default ``finrag-kb``):
  originals/{doc_id}/original.{ext}
  markdown/{doc_id}/normalized.md
  markdown/{doc_id}/images/{name}
"""

from __future__ import annotations

import io
import threading

from minio import Minio
from minio.error import S3Error

from config.settings import settings
from utils.logger import get_logger

logger = get_logger(__name__)

_client: Minio | None = None
_lock = threading.Lock()


def get_minio_client() -> Minio:
    """Return the process-wide Minio client singleton."""
    global _client
    if _client is not None:
        return _client
    with _lock:
        if _client is None:
            if not settings.MINIO_ENDPOINT:
                raise RuntimeError("MINIO_ENDPOINT 未配置，无法连接 MinIO")
            _client = Minio(
                endpoint=settings.MINIO_ENDPOINT,
                access_key=settings.MINIO_ACCESS_KEY,
                secret_key=settings.MINIO_SECRET_KEY,
                secure=bool(settings.MINIO_SECURE),
            )
    return _client


def ensure_bucket(bucket: str | None = None) -> str:
    """Create the bucket if it does not exist; never drops existing data."""
    name = bucket or settings.MINIO_BUCKET_NAME
    client = get_minio_client()
    if not client.bucket_exists(name):
        client.make_bucket(name)
        logger.info("已创建 MinIO 桶: %s", name)
    return name


def bucket_name() -> str:
    return settings.MINIO_BUCKET_NAME


# ------------------------------------------------------------------ key helpers
def original_key(doc_id: str, ext: str) -> str:
    ext = (ext or "").lower().lstrip(".")
    return f"originals/{doc_id}/original.{ext}"


def normalized_md_key(doc_id: str) -> str:
    return f"markdown/{doc_id}/normalized.md"


def image_prefix(doc_id: str) -> str:
    return f"markdown/{doc_id}/images/"


def image_key(doc_id: str, name: str) -> str:
    return f"{image_prefix(doc_id)}{name.lstrip('/')}"


# ------------------------------------------------------------------ object IO
def put_bytes(
    bucket: str | None,
    key: str,
    data: bytes,
    content_type: str = "application/octet-stream",
) -> str:
    """Upload bytes to ``bucket/key`` and return the key."""
    name = bucket or settings.MINIO_BUCKET_NAME
    client = get_minio_client()
    stream = io.BytesIO(data)
    client.put_object(
        name,
        key,
        stream,
        length=len(data),
        content_type=content_type,
    )
    return key


def get_bytes(bucket: str | None, key: str) -> bytes:
    """Download ``bucket/key`` and return raw bytes."""
    name = bucket or settings.MINIO_BUCKET_NAME
    client = get_minio_client()
    response = client.get_object(name, key)
    try:
        return response.read()
    finally:
        response.close()
        response.release_conn()


def object_exists(bucket: str | None, key: str) -> bool:
    name = bucket or settings.MINIO_BUCKET_NAME
    try:
        get_minio_client().stat_object(name, key)
        return True
    except S3Error:
        return False


def list_prefix(bucket: str | None, prefix: str) -> list[str]:
    """List object keys under ``prefix`` (empty list if none)."""
    name = bucket or settings.MINIO_BUCKET_NAME
    try:
        return [obj.object_name for obj in get_minio_client().list_objects(name, prefix=prefix, recursive=True)]
    except S3Error:
        return []


def delete_prefix(bucket: str | None, prefix: str) -> int:
    """Delete every object under ``prefix``; returns the number of deleted objects."""
    name = bucket or settings.MINIO_BUCKET_NAME
    keys = list_prefix(name, prefix)
    for key in keys:
        get_minio_client().remove_object(name, key)
    return len(keys)


def reset_minio_client() -> None:
    global _client
    with _lock:
        _client = None


__all__ = [
    "get_minio_client",
    "ensure_bucket",
    "bucket_name",
    "original_key",
    "normalized_md_key",
    "image_prefix",
    "image_key",
    "put_bytes",
    "get_bytes",
    "object_exists",
    "list_prefix",
    "delete_prefix",
    "reset_minio_client",
]
