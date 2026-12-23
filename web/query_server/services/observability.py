"""Best-effort bridge for server-side trace metadata.

User feedback is deliberately absent: likes/dislikes are UI state only and
must never be written back to Langfuse or used as evaluation data.
"""

from __future__ import annotations

from utils.logger import get_logger

logger = get_logger(__name__)


def update_trace_metadata(trace_id: str | None, **metadata: object) -> bool:
    """Attach non-secret server metadata through the workflow observability helper."""
    if not trace_id:
        return False
    try:
        from processor.query_processor import observability

        update = getattr(observability, "update_trace_metadata", None)
        if not callable(update):
            return False
        return bool(update(trace_id, **metadata))
    except Exception as exc:  # noqa: BLE001 - observability is best-effort
        logger.warning(
            "写入工单观测信息失败（异常类型=%s）",
            type(exc).__name__,
        )
        return False


__all__ = ["update_trace_metadata"]
