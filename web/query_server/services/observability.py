"""Best-effort bridge to the query processor's Langfuse helpers."""

from __future__ import annotations

from utils.logger import get_logger

logger = get_logger(__name__)


def record_user_feedback(
    trace_id: str | None,
    value: str,
    *,
    user_id: str,
) -> bool:
    """Record one score through Worker E's public helper, never failing feedback."""
    if not trace_id:
        return False
    try:
        from processor.query_processor import observability

        record = getattr(observability, "record_user_feedback", None)
        if not callable(record):
            return False
        return bool(record(trace_id, value, user_id=user_id))
    except Exception as exc:  # noqa: BLE001 - observability is best-effort
        logger.warning(
            "写入用户反馈观测失败（异常类型=%s）",
            type(exc).__name__,
        )
        return False


def update_trace_metadata(trace_id: str | None, **metadata: object) -> bool:
    """Attach non-secret server metadata through Worker E's public helper."""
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


__all__ = ["record_user_feedback", "update_trace_metadata"]
