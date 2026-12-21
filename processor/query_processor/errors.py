"""Error types and error-code constants for the retrieval workflow.

Public contract (``contracts/api.md`` §2.2): ``RetrievalPipelineError`` carries
``code`` / ``message`` attributes and ``str(e)`` returns ``message``.
"""

from __future__ import annotations

# Error code catalogue (closed set per PRD §5.10).
INVALID_QUESTION = "INVALID_QUESTION"
INVALID_FILTER = "INVALID_FILTER"
EMBEDDING_UNAVAILABLE = "EMBEDDING_UNAVAILABLE"
MILVUS_UNAVAILABLE = "MILVUS_UNAVAILABLE"
GENERATION_FAILED = "GENERATION_FAILED"
CONFIG_ERROR = "CONFIG_ERROR"

ERROR_CODES: tuple[str, ...] = (
    INVALID_QUESTION,
    INVALID_FILTER,
    EMBEDDING_UNAVAILABLE,
    MILVUS_UNAVAILABLE,
    GENERATION_FAILED,
    CONFIG_ERROR,
)


class RetrievalPipelineError(Exception):
    """Infrastructure-level pipeline failure (see PRD §5.10 for the mapping)."""

    def __init__(self, code: str, message: str) -> None:
        self.code = str(code)
        self.message = str(message)
        super().__init__(self.message)

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.message

    def __repr__(self) -> str:  # pragma: no cover - trivial
        return f"RetrievalPipelineError(code={self.code!r}, message={self.message!r})"


__all__ = [
    "INVALID_QUESTION",
    "INVALID_FILTER",
    "EMBEDDING_UNAVAILABLE",
    "MILVUS_UNAVAILABLE",
    "GENERATION_FAILED",
    "CONFIG_ERROR",
    "ERROR_CODES",
    "RetrievalPipelineError",
]
