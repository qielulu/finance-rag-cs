"""Best-effort Langfuse tracing for the import pipeline (SDK 5.x / OTEL style).

Every call is wrapped: missing keys skip silently, and any Langfuse error is logged
and swallowed so importing never fails because of observability.
"""

from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Any, Iterator

from config.settings import settings
from utils.logger import get_logger

logger = get_logger(__name__)

TRACE_NAME = "import-pipeline"


def _get_langfuse_class() -> Any:
    """Lazy import indirection (keeps unit tests free of the SDK and zero overhead when unconfigured)."""
    from langfuse import Langfuse

    return Langfuse


class ImportTracer:
    """No-op when Langfuse is not configured; otherwise records trace + stage spans."""

    def __init__(self, doc_id: str, filename: str, file_type: str, task_id: str) -> None:
        self.trace_id: str | None = None
        self._lf: Any = None
        self._root: Any = None
        try:
            if not settings.langfuse_configured():
                return
            Langfuse = _get_langfuse_class()

            lf = Langfuse(
                public_key=settings.LANGFUSE_PUBLIC_KEY,
                secret_key=settings.LANGFUSE_SECRET_KEY,
                host=settings.LANGFUSE_HOST,
            )
            root = lf.start_observation(
                name=TRACE_NAME,
                input={
                    "doc_id": doc_id,
                    "filename": filename,
                    "file_type": file_type,
                    "task_id": task_id,
                },
            )
            self._lf = lf
            self._root = root
            # SDK 5.x: observation.trace_id (observation.id is the span id)
            self.trace_id = getattr(root, "trace_id", None) or getattr(root, "id", None)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Langfuse 初始化失败（已忽略，导入继续）: %s", type(exc).__name__)
            self._lf = None
            self._root = None
            self.trace_id = None

    @contextmanager
    def span(self, name: str) -> Iterator[dict[str, Any]]:
        """Stage span; yields a dict the caller can fill with output attributes."""
        start = time.perf_counter()
        obs: Any = None
        info: dict[str, Any] = {}
        try:
            if self._root is not None:
                obs = self._root.start_observation(name=name)
        except Exception as exc:  # noqa: BLE001
            logger.debug("Langfuse span 创建失败（已忽略）: %s", type(exc).__name__)
            obs = None
        try:
            yield info
            info.setdefault("duration_ms", int((time.perf_counter() - start) * 1000))
            if obs is not None:
                try:
                    obs.update(output=dict(info))
                except Exception as exc:  # noqa: BLE001
                    logger.debug("Langfuse span 更新失败（已忽略）: %s", type(exc).__name__)
        except BaseException as exc:
            if obs is not None:
                try:
                    obs.update(
                        level="ERROR",
                        status_message=f"{type(exc).__name__}: {str(exc)[:300]}",
                        output={"duration_ms": int((time.perf_counter() - start) * 1000)},
                    )
                except Exception:  # noqa: BLE001
                    pass
            raise
        finally:
            if obs is not None:
                try:
                    obs.end()
                except Exception as exc:  # noqa: BLE001
                    logger.debug("Langfuse span 结束失败（已忽略）: %s", type(exc).__name__)

    def finish(self, output: dict[str, Any]) -> None:
        """Update the root trace output, end it and flush. Never raises."""
        try:
            if self._root is not None:
                self._root.update(output=dict(output))
                self._root.end()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Langfuse trace 结束失败（已忽略）: %s", type(exc).__name__)
        try:
            if self._lf is not None:
                self._lf.flush()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Langfuse flush 失败（已忽略）: %s", type(exc).__name__)


__all__ = ["ImportTracer", "TRACE_NAME"]
