"""Request models and response serializers for the import server."""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel

from config.settings import settings


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso_z(value: datetime | str | None) -> str | None:
    """Serialize a datetime as ISO 8601 UTC with a ``Z`` suffix."""
    if value is None:
        return None
    if isinstance(value, str):
        return value
    dt = value
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    dt = dt.astimezone(timezone.utc).replace(microsecond=0)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def basename(filename: str | None) -> str:
    """Strip any path (both ``\\`` and ``/``) and surrounding whitespace."""
    raw = (filename or "").replace("\\", "/")
    return raw.split("/")[-1].strip()


def file_stem(filename: str | None) -> str:
    name = basename(filename)
    if "." in name:
        stem = name.rsplit(".", 1)[0]
        if stem:
            return stem
    return name


def normalize_filename(filename: str | None) -> str:
    """NFKC normalize, trim, lowercase and collapse whitespace to single spaces."""
    text = unicodedata.normalize("NFKC", filename or "").strip().lower()
    return re.sub(r"\s+", " ", text)


def file_extension(filename: str | None) -> str:
    name = basename(filename)
    if "." not in name:
        return ""
    return name.rsplit(".", 1)[1].lower()


def _error_value(error: Any) -> dict | None:
    if error is None:
        return None
    if isinstance(error, dict):
        return {
            "code": str(error.get("code", "")),
            "message": str(error.get("message", "")),
        }
    return {"code": "INTERNAL_ERROR", "message": str(error)}


def serialize_document_list_item(doc: dict) -> dict:
    return {
        "doc_id": doc.get("_id"),
        "filename": doc.get("filename", ""),
        "file_type": doc.get("file_type", ""),
        "title": doc.get("title", ""),
        "product_name": doc.get("product_name", ""),
        "product_type": doc.get("product_type", "其他"),
        "risk_level": doc.get("risk_level", "未知"),
        "status": doc.get("status", "queued"),
        "chunk_count": int(doc.get("chunk_count", 0) or 0),
        "error": _error_value(doc.get("error")),
        "file_size": int(doc.get("file_size", 0) or 0),
        "updated_at": iso_z(doc.get("updated_at")),
    }


def serialize_document_detail(doc: dict) -> dict:
    return {
        "doc_id": doc.get("_id"),
        "filename": doc.get("filename", ""),
        "file_type": doc.get("file_type", ""),
        "title": doc.get("title", ""),
        "product_name": doc.get("product_name", ""),
        "product_type": doc.get("product_type", "其他"),
        "risk_level": doc.get("risk_level", "未知"),
        "status": doc.get("status", "queued"),
        "chunk_count": int(doc.get("chunk_count", 0) or 0),
        "error": _error_value(doc.get("error")),
        "file_size": int(doc.get("file_size", 0) or 0),
        "source": doc.get("source", ""),
        "sha256": doc.get("sha256", ""),
        "effective_date": doc.get("effective_date") or "",
        "source_type": doc.get("source_type", "other"),
        "original_object_key": doc.get("original_object_key", ""),
        "md_object_key": doc.get("md_object_key"),
        "created_by": doc.get("created_by", ""),
        "created_at": iso_z(doc.get("created_at")),
        "updated_at": iso_z(doc.get("updated_at")),
    }


def trace_url_for(task: dict) -> str | None:
    trace_id = task.get("trace_id")
    template = (settings.LANGFUSE_TRACE_URL_TEMPLATE or "").strip()
    if trace_id and template:
        return template.replace("{trace_id}", str(trace_id))
    return None


def serialize_task(task: dict) -> dict:
    return {
        "task_id": task.get("_id"),
        "doc_id": task.get("doc_id"),
        "status": task.get("status", "queued"),
        "stage": task.get("stage", "queued"),
        "progress": int(task.get("progress", 0) or 0),
        "message": task.get("message", ""),
        "error": _error_value(task.get("error")),
        "trace_id": task.get("trace_id"),
        "trace_url": trace_url_for(task),
        "duration_ms": task.get("duration_ms"),
    }


def serialize_chunk(chunk: dict) -> dict:
    text = chunk.get("text", "") or ""
    return {
        "chunk_id": chunk.get("_id") or chunk.get("chunk_id"),
        "chunk_index": int(chunk.get("chunk_index", 0) or 0),
        "section_path": chunk.get("section_path", "") or "",
        "char_count": int(chunk.get("char_count", len(text)) or 0),
        "text": text,
    }


class PasteRequest(BaseModel):
    filename: str | None = None
    content: str = ""


__all__ = [
    "PasteRequest",
    "basename",
    "file_extension",
    "file_stem",
    "iso_z",
    "normalize_filename",
    "serialize_chunk",
    "serialize_document_detail",
    "serialize_document_list_item",
    "serialize_task",
    "trace_url_for",
    "utcnow",
]
