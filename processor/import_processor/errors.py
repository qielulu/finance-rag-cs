"""Error codes and the pipeline exception for the import workflow.

The error-code set matches ``contracts/api.md`` §2.1 verbatim.
"""

from __future__ import annotations

from typing import Iterable

# ---- file / content ---------------------------------------------------------
UNSUPPORTED_FILE_TYPE = "UNSUPPORTED_FILE_TYPE"
EMPTY_FILE = "EMPTY_FILE"
EMPTY_CONTENT = "EMPTY_CONTENT"
DECODE_FAILED = "DECODE_FAILED"

# ---- MinerU -----------------------------------------------------------------
MINERU_SUBMIT_FAILED = "MINERU_SUBMIT_FAILED"
MINERU_UPLOAD_FAILED = "MINERU_UPLOAD_FAILED"
MINERU_PARSE_FAILED = "MINERU_PARSE_FAILED"
MINERU_TIMEOUT = "MINERU_TIMEOUT"
MINERU_UNSUPPORTED_FORMAT = "MINERU_UNSUPPORTED_FORMAT"
MINERU_ZIP_INVALID = "MINERU_ZIP_INVALID"

# ---- embedding / storage ----------------------------------------------------
EMBEDDING_FAILED = "EMBEDDING_FAILED"
MILVUS_WRITE_FAILED = "MILVUS_WRITE_FAILED"
MINIO_WRITE_FAILED = "MINIO_WRITE_FAILED"
MONGO_WRITE_FAILED = "MONGO_WRITE_FAILED"

# ---- catch-all --------------------------------------------------------------
INTERNAL_ERROR = "INTERNAL_ERROR"

ALL_ERROR_CODES: tuple[str, ...] = (
    UNSUPPORTED_FILE_TYPE,
    EMPTY_FILE,
    MINERU_SUBMIT_FAILED,
    MINERU_UPLOAD_FAILED,
    MINERU_PARSE_FAILED,
    MINERU_TIMEOUT,
    MINERU_UNSUPPORTED_FORMAT,
    MINERU_ZIP_INVALID,
    DECODE_FAILED,
    EMPTY_CONTENT,
    EMBEDDING_FAILED,
    MILVUS_WRITE_FAILED,
    MINIO_WRITE_FAILED,
    MONGO_WRITE_FAILED,
    INTERNAL_ERROR,
)

SUPPORTED_FILE_TYPES: frozenset[str] = frozenset({"pdf", "docx", "doc", "md", "txt"})
MINERU_FILE_TYPES: frozenset[str] = frozenset({"pdf", "docx", "doc"})
TEXT_FILE_TYPES: frozenset[str] = frozenset({"md", "txt"})


class ImportPipelineError(Exception):
    """Business-level failure carrying a contract error code and a readable message.

    ``run_import`` converts this into ``ImportResult(status="failed", error_code=..., error_message=...)``;
    it never propagates to callers of ``run_import``.
    """

    def __init__(self, code: str, message: str, warnings: Iterable[str] | None = None) -> None:
        self.code = str(code)
        self.message = str(message)
        super().__init__(f"{self.code}: {self.message}")
        # Optional extra warnings collected while handling the failure (state carries its own list).
        self.warnings: list[str] = list(warnings) if warnings else []


__all__ = [
    "UNSUPPORTED_FILE_TYPE",
    "EMPTY_FILE",
    "EMPTY_CONTENT",
    "DECODE_FAILED",
    "MINERU_SUBMIT_FAILED",
    "MINERU_UPLOAD_FAILED",
    "MINERU_PARSE_FAILED",
    "MINERU_TIMEOUT",
    "MINERU_UNSUPPORTED_FORMAT",
    "MINERU_ZIP_INVALID",
    "EMBEDDING_FAILED",
    "MILVUS_WRITE_FAILED",
    "MINIO_WRITE_FAILED",
    "MONGO_WRITE_FAILED",
    "INTERNAL_ERROR",
    "ALL_ERROR_CODES",
    "SUPPORTED_FILE_TYPES",
    "MINERU_FILE_TYPES",
    "TEXT_FILE_TYPES",
    "ImportPipelineError",
]
