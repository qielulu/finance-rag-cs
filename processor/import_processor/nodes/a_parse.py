"""Node a_parse (stage ``converting``): original bytes -> raw Markdown (+ images).

* PDF / DOC / DOCX -> MinerU cloud API v4 (via ``mineru_client``).
* MD / TXT         -> direct decode (utf-8-sig -> gb18030).
"""

from __future__ import annotations

from typing import Any

from config.settings import settings
from processor.import_processor import mineru_client
from processor.import_processor.errors import (
    DECODE_FAILED,
    EMPTY_FILE,
    INTERNAL_ERROR,
    MINERU_FILE_TYPES,
    SUPPORTED_FILE_TYPES,
    TEXT_FILE_TYPES,
    UNSUPPORTED_FILE_TYPE,
    ImportPipelineError,
)
from processor.import_processor.state import ImportState, ProgressCb
from utils import minio_utils
from utils.logger import get_logger

logger = get_logger(__name__)


def decode_text(data: bytes) -> str:
    """Decode MD/TXT bytes: try ``utf-8-sig`` first, then ``gb18030``."""
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return data.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    raise ImportPipelineError(DECODE_FAILED, "无法解码文本文件：utf-8-sig 与 gb18030 均解码失败")


def parse_node(state: ImportState, progress_cb: ProgressCb | None = None) -> dict[str, Any]:
    file_type = str(state.get("file_type") or "").strip().lower()
    if file_type not in SUPPORTED_FILE_TYPES:
        raise ImportPipelineError(UNSUPPORTED_FILE_TYPE, f"不支持的文件类型：{file_type or '（空）'}")

    object_key = str(state.get("original_object_key") or "").strip()
    if not object_key:
        raise ImportPipelineError(INTERNAL_ERROR, "读取 MinIO 原文失败：缺少原始对象键")
    try:
        raw_bytes = minio_utils.get_bytes(settings.MINIO_BUCKET_NAME, object_key)
    except Exception as exc:  # noqa: BLE001 - any MinIO failure maps to INTERNAL_ERROR
        logger.warning("读取 MinIO 原文失败 key=%s: %s", object_key, type(exc).__name__)
        raise ImportPipelineError(INTERNAL_ERROR, "读取 MinIO 原文失败") from None

    if not raw_bytes:
        raise ImportPipelineError(EMPTY_FILE, "原始文件为空（0 字节）")

    if file_type in MINERU_FILE_TYPES:
        doc_id = str(state.get("doc_id") or "")
        filename = str(state.get("filename") or f"original.{file_type}")
        raw_md, images = mineru_client.parse_document(raw_bytes, filename, doc_id, progress_cb=progress_cb)
        return {"raw_md": raw_md or "", "images": images or {}, "image_count": len(images or {})}

    if file_type in TEXT_FILE_TYPES:
        if progress_cb is not None:
            try:
                progress_cb("converting", 10, "读取 MD/TXT 文件")
            except Exception:  # noqa: BLE001 - callbacks must not break the pipeline
                logger.debug("progress_cb 异常（已忽略）", exc_info=True)
        raw_md = decode_text(raw_bytes)
        return {"raw_md": raw_md, "images": {}, "image_count": 0}

    # Unreachable because of the membership check above.
    raise ImportPipelineError(UNSUPPORTED_FILE_TYPE, f"不支持的文件类型：{file_type}")


__all__ = ["parse_node", "decode_text"]
