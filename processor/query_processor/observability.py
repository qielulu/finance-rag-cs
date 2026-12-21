"""Langfuse tracing for the retrieval workflow (best-effort, never raises).

Uses the installed SDK (langfuse 5.x / OTEL style, see ``contracts/api.md``
§2.2): the root observation is created with ``lf.start_observation(name=
"chat-answer", ...)`` and ``trace_id`` is taken from ``observation.trace_id``
(``.id`` would be the span id). Sub-spans use
``observation.start_observation(...)``; at the end the root observation is
updated, ended and the client is flushed.

Any Langfuse failure (missing keys, network errors, SDK problems) is swallowed
and yields ``trace_id=None`` without changing the answer.
"""

from __future__ import annotations

import threading
from typing import Any

from config.settings import is_placeholder, settings
from utils.logger import get_logger

logger = get_logger(__name__)

TRACE_NAME = "chat-answer"

_client: Any | None = None
_lock = threading.Lock()
_client_init_failed = False


def _keys_present() -> bool:
    return not any(
        is_placeholder(getattr(settings, key, ""))
        for key in ("LANGFUSE_HOST", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY")
    )


def _get_client() -> Any | None:
    """Return the cached Langfuse client, or ``None`` when unconfigured/failed."""
    global _client, _client_init_failed
    if _client is not None:
        return _client
    if _client_init_failed:
        return None
    with _lock:
        if _client is not None:
            return _client
        if _client_init_failed or not _keys_present():
            return None
        try:
            from langfuse import Langfuse  # imported lazily: avoid cost when unconfigured

            _client = Langfuse(
                public_key=settings.LANGFUSE_PUBLIC_KEY,
                secret_key=settings.LANGFUSE_SECRET_KEY,
                host=settings.LANGFUSE_HOST,
            )
        except Exception as exc:  # noqa: BLE001 - observability must never break answers
            _client_init_failed = True
            logger.warning("Langfuse 初始化失败（已忽略，trace_id=None）: %s", type(exc).__name__)
            return None
    return _client


def reset_observability() -> None:
    """Drop the cached client (mainly for tests)."""
    global _client, _client_init_failed
    with _lock:
        _client = None
        _client_init_failed = False


class Span:
    """Safe wrapper around a Langfuse child observation (no-op when disabled)."""

    def __init__(self, obs: Any = None) -> None:
        self._obs = obs

    @property
    def active(self) -> bool:
        return self._obs is not None

    def update(
        self,
        *,
        output: Any = None,
        metadata: Any = None,
        level: str | None = None,
        status_message: str | None = None,
    ) -> None:
        if self._obs is None:
            return
        payload: dict[str, Any] = {}
        if output is not None:
            payload["output"] = output
        if metadata is not None:
            payload["metadata"] = metadata
        if level is not None:
            payload["level"] = level
        if status_message is not None:
            payload["status_message"] = status_message
        if not payload:
            return
        try:
            self._obs.update(**payload)
        except Exception as exc:  # noqa: BLE001
            logger.debug("Langfuse span update 失败（已忽略）: %s", type(exc).__name__)

    def end(
        self,
        *,
        output: Any = None,
        metadata: Any = None,
        level: str | None = None,
        status_message: str | None = None,
    ) -> None:
        if self._obs is None:
            return
        obs, self._obs = self._obs, None
        payload: dict[str, Any] = {}
        if output is not None:
            payload["output"] = output
        if metadata is not None:
            payload["metadata"] = metadata
        if level is not None:
            payload["level"] = level
        if status_message is not None:
            payload["status_message"] = status_message
        try:
            if payload:
                obs.update(**payload)
            obs.end()
        except Exception as exc:  # noqa: BLE001
            logger.debug("Langfuse span end 失败（已忽略）: %s", type(exc).__name__)


class Trace:
    """Root trace wrapper + child span factory (no-op when disabled)."""

    def __init__(self, client: Any = None, root: Any = None) -> None:
        self._client = client
        self._root = root
        self._metadata: dict[str, Any] = {}
        self.trace_id: str | None = None
        if root is not None:
            try:
                self.trace_id = getattr(root, "trace_id", None) or None
            except Exception:  # noqa: BLE001
                self.trace_id = None

    @classmethod
    def disabled(cls) -> "Trace":
        return cls()

    @property
    def enabled(self) -> bool:
        return self._root is not None and bool(self.trace_id)

    def set_metadata(self, **values: Any) -> None:
        if values:
            self._metadata.update(values)
        if not self.enabled:
            return
        try:
            self._root.update(metadata=dict(self._metadata))
        except Exception as exc:  # noqa: BLE001
            logger.debug("Langfuse trace metadata 更新失败（已忽略）: %s", type(exc).__name__)

    def span(
        self,
        name: str,
        *,
        input: Any = None,
        metadata: Any = None,
        as_type: str = "span",
        model: str | None = None,
    ) -> Span:
        if not self.enabled:
            return Span()
        kwargs: dict[str, Any] = {"name": name, "as_type": as_type}
        if input is not None:
            kwargs["input"] = input
        if metadata is not None:
            kwargs["metadata"] = metadata
        if model is not None:
            kwargs["model"] = model
        try:
            obs = self._root.start_observation(**kwargs)
            return Span(obs)
        except Exception as exc:  # noqa: BLE001
            logger.debug("Langfuse span 创建失败（已忽略）: %s", type(exc).__name__)
            return Span()

    def finish(
        self,
        *,
        output: Any = None,
        metadata: dict[str, Any] | None = None,
        level: str | None = None,
        status_message: str | None = None,
    ) -> None:
        if metadata:
            self._metadata.update(metadata)
        if self._root is None:
            return
        root, self._root = self._root, None
        try:
            payload: dict[str, Any] = {"metadata": dict(self._metadata)}
            if output is not None:
                payload["output"] = output
            if level is not None:
                payload["level"] = level
            if status_message is not None:
                payload["status_message"] = status_message
            root.update(**payload)
        except Exception as exc:  # noqa: BLE001
            logger.debug("Langfuse trace 更新失败（已忽略）: %s", type(exc).__name__)
        try:
            root.end()
        except Exception as exc:  # noqa: BLE001
            logger.debug("Langfuse trace 结束失败（已忽略）: %s", type(exc).__name__)
        if self._client is not None:
            try:
                self._client.flush()
            except Exception as exc:  # noqa: BLE001
                logger.warning("Langfuse flush 失败（已忽略）: %s", type(exc).__name__)

    def finish_error(self, code: str, message: str) -> None:
        self.finish(
            output={"error": {"code": code, "message": (message or "")[:500]}},
            level="ERROR",
            status_message=code,
        )


def start_trace(
    *,
    question: str,
    filters: dict | None = None,
    history_turns: int = 0,
    user_id: str | None = None,
    conversation_id: str | None = None,
    web_search: bool = False,
) -> Trace:
    """Create the root ``chat-answer`` trace; returns a disabled Trace on any failure."""
    try:
        client = _get_client()
        if client is None:
            return Trace.disabled()
        root = client.start_observation(
            name=TRACE_NAME,
            input={
                "question": question,
                "filters": filters or {},
                "history_turns": int(history_turns),
                "web_search": bool(web_search),
            },
            metadata={"user_id": user_id, "conversation_id": conversation_id},
        )
        trace = Trace(client, root)
        trace.set_metadata(user_id=user_id, conversation_id=conversation_id)
        return trace
    except Exception as exc:  # noqa: BLE001
        logger.warning("Langfuse trace 创建失败（已忽略，trace_id=None）: %s", type(exc).__name__)
        return Trace.disabled()


__all__ = ["TRACE_NAME", "Span", "Trace", "start_trace", "reset_observability"]
