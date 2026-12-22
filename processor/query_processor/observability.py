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
from collections import OrderedDict
from typing import Any

from config.settings import is_placeholder, settings
from utils.logger import get_logger

logger = get_logger(__name__)

TRACE_NAME = "chat-answer"

_client: Any | None = None
_lock = threading.Lock()
_client_init_failed = False
_known_trace_ids: OrderedDict[str, None] = OrderedDict()
_KNOWN_TRACE_LIMIT = 512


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


def _native_trace_context(*, user_id: str | None, session_id: str | None):
    """Return Langfuse 5.x native trace attribute propagation context."""
    from langfuse import propagate_attributes

    return propagate_attributes(user_id=user_id, session_id=session_id)


def reset_observability() -> None:
    """Drop the cached client (mainly for tests)."""
    global _client, _client_init_failed
    with _lock:
        _client = None
        _client_init_failed = False
        _known_trace_ids.clear()


def _remember_trace(trace_id: str | None) -> None:
    if not trace_id:
        return
    _known_trace_ids[trace_id] = None
    _known_trace_ids.move_to_end(trace_id)
    while len(_known_trace_ids) > _KNOWN_TRACE_LIMIT:
        _known_trace_ids.popitem(last=False)


def _trace_exists(client: Any, trace_id: str) -> bool:
    """Best-effort existence check used before score/metadata side effects."""
    if trace_id in _known_trace_ids:
        return True
    try:
        api = getattr(client, "api", None)
        observations = getattr(api, "observations", None)
        get_many = getattr(observations, "get_many", None)
        if not callable(get_many):
            return False
        response = get_many(
            trace_id=trace_id,
            is_root_observation=True,
            limit=1,
        )
        if isinstance(response, dict):
            data = response.get("data")
        else:
            data = getattr(response, "data", response)
        return bool(data)
    except Exception as exc:  # noqa: BLE001 - unknown trace / SDK mismatch
        logger.debug("Langfuse trace 校验失败（已忽略）: %s", type(exc).__name__)
        return False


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
        trace_id = self.trace_id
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
        _remember_trace(trace_id)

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
    metadata: dict[str, Any] | None = None,
) -> Trace:
    """Create the root ``chat-answer`` trace; returns a disabled Trace on any failure."""
    try:
        client = _get_client()
        if client is None:
            return Trace.disabled()
        initial_metadata: dict[str, Any] = {
            "user_id": user_id,
            "conversation_id": conversation_id,
        }
        if metadata:
            initial_metadata.update(
                {
                    key: value
                    for key, value in metadata.items()
                    if isinstance(key, str) and key
                }
            )
        # Langfuse 5.x exposes user/session as first-class trace attributes via
        # propagate_attributes (start_observation itself has no user_id /
        # session_id kwargs). Enter the supported native context only around
        # root creation; metadata remains populated for backward compatibility.
        native_context = None
        try:
            native_context = _native_trace_context(
                user_id=user_id,
                session_id=conversation_id,
            )
            native_context.__enter__()
        except Exception as exc:  # noqa: BLE001 - SDK versions may differ
            logger.warning(
                "Langfuse 原生 user/session 属性不可用，保留 metadata（异常类型=%s）",
                type(exc).__name__,
            )
            native_context = None
        try:
            root = client.start_observation(
                name=TRACE_NAME,
                input={
                    "question": question,
                    "filters": filters or {},
                    "history_turns": int(history_turns),
                    "web_search": bool(web_search),
                },
                metadata=initial_metadata,
            )
        finally:
            if native_context is not None:
                try:
                    native_context.__exit__(None, None, None)
                except Exception as exc:  # noqa: BLE001
                    logger.debug(
                        "Langfuse 原生属性上下文退出失败（已忽略，异常类型=%s）",
                        type(exc).__name__,
                    )
        trace = Trace(client, root)
        trace.set_metadata(**initial_metadata)
        _remember_trace(trace.trace_id)
        return trace
    except Exception as exc:  # noqa: BLE001
        logger.warning("Langfuse trace 创建失败（已忽略，trace_id=None）: %s", type(exc).__name__)
        return Trace.disabled()


def update_trace_metadata(trace_id: str, **metadata: Any) -> bool:
    """Best-effort update of trace metadata by trace id.

    Langfuse 5.x does not expose a client method that mutates an ended root
    observation in place.  We attach a short observation to the same trace
    context with the supplied metadata.  Some compatible SDK/client versions do
    expose ``update_trace``; that path is used when available.
    """
    trace = str(trace_id or "").strip()
    if not trace or not metadata:
        return False
    try:
        if not _keys_present():
            return False
        client = _get_client()
        if client is None or not _trace_exists(client, trace):
            return False
        update_trace = getattr(client, "update_trace", None)
        if callable(update_trace):
            update_trace(trace_id=trace, metadata=dict(metadata))
        else:
            observation = client.start_observation(
                trace_context={"trace_id": trace},
                name="trace-metadata",
                metadata=dict(metadata),
            )
            try:
                observation.update(metadata=dict(metadata))
            finally:
                observation.end()
        flush = getattr(client, "flush", None)
        if callable(flush):
            flush()
        return True
    except Exception as exc:  # noqa: BLE001 - observability must never break work
        logger.warning("Langfuse trace metadata 更新失败（已忽略）: %s", type(exc).__name__)
        return False


def record_user_feedback(
    trace_id: str,
    value: str,
    *,
    user_id: str | None = None,
) -> bool:
    """Best-effort numeric ``user_feedback`` score: up=1, down=0."""
    trace = str(trace_id or "").strip()
    if not trace or value not in ("up", "down"):
        return False
    try:
        if not _keys_present():
            return False
        client = _get_client()
        if client is None or not _trace_exists(client, trace):
            return False
        score_metadata = {"user_id": user_id} if user_id is not None else None
        client.create_score(
            name="user_feedback",
            value=1 if value == "up" else 0,
            trace_id=trace,
            data_type="NUMERIC",
            metadata=score_metadata,
        )
        flush = getattr(client, "flush", None)
        if callable(flush):
            flush()
        return True
    except Exception as exc:  # noqa: BLE001 - feedback must never escape
        logger.warning("Langfuse 用户反馈写入失败（已忽略）: %s", type(exc).__name__)
        return False


__all__ = [
    "TRACE_NAME",
    "Span",
    "Trace",
    "start_trace",
    "reset_observability",
    "update_trace_metadata",
    "record_user_feedback",
]
