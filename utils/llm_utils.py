"""OpenAI-compatible LLM client wrapper (DashScope compatible mode).

Uses only the ``openai`` SDK. Defaults come from settings:
  chat        -> LLM_MODEL_ANSWER
  chat_json   -> LLM_MODEL_LIGHT
  stream_chat -> LLM_MODEL_ANSWER
"""

from __future__ import annotations

import json
import re
import threading
from typing import Any, Iterator

from openai import OpenAI

from config.settings import is_placeholder, settings
from utils.logger import get_logger

logger = get_logger(__name__)

_client: OpenAI | None = None
_lock = threading.Lock()

_JSON_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL | re.IGNORECASE)


def get_openai_client() -> OpenAI:
    """Return the process-wide OpenAI-compatible client singleton."""
    global _client
    if _client is not None:
        return _client
    with _lock:
        if _client is None:
            if is_placeholder(settings.OPENAI_API_KEY):
                raise RuntimeError(
                    "OPENAI_API_KEY 未配置或未展开：请确认环境中已导出 QWEN_API_KEY，"
                    "或在 .env 中直接填写真实 OpenAI/DashScope key"
                )
            _client = OpenAI(
                api_key=settings.OPENAI_API_KEY,
                base_url=settings.OPENAI_API_BASE,
            )
    return _client


def _content_of(choice: Any) -> str:
    msg = getattr(choice, "message", None)
    content = getattr(msg, "content", None) if msg is not None else None
    if content is None and isinstance(msg, dict):
        content = msg.get("content")
    return content or ""


def chat(
    messages: list[dict],
    model: str | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
    timeout: float = 60,
) -> str:
    """Non-streaming chat completion; returns the assistant text."""
    client = get_openai_client()
    kwargs: dict[str, Any] = {
        "model": model or settings.LLM_MODEL_ANSWER,
        "messages": messages,
        "temperature": settings.LLM_TEMPERATURE if temperature is None else temperature,
        "timeout": timeout,
    }
    if max_tokens is not None:
        kwargs["max_tokens"] = max_tokens
    resp = client.chat.completions.create(**kwargs)
    if not resp.choices:
        return ""
    return _content_of(resp.choices[0])


def strip_json_fence(text: str) -> str:
    """Remove a surrounding ```json ... ``` fence if present."""
    s = (text or "").strip()
    m = _JSON_FENCE_RE.match(s)
    if m:
        return m.group(1).strip()
    return s


def chat_json(
    system: str,
    user: str,
    model: str | None = None,
    timeout: float = 20,
    temperature: float = 0.0,
) -> dict:
    """Ask the light model for a JSON object and return the parsed dict.

    Raises on API errors, unparsable JSON or non-object JSON; callers decide
    the fallback strategy.
    """
    client = get_openai_client()
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    kwargs: dict[str, Any] = {
        "model": model or settings.LLM_MODEL_LIGHT,
        "messages": messages,
        "temperature": temperature,
        "timeout": timeout,
        "response_format": {"type": "json_object"},
    }
    try:
        resp = client.chat.completions.create(**kwargs)
    except Exception as exc:  # noqa: BLE001
        # Some compatible endpoints reject response_format; retry once without it.
        if "response_format" not in str(exc) and "json_object" not in str(exc):
            raise
        kwargs.pop("response_format", None)
        resp = client.chat.completions.create(**kwargs)
    if not resp.choices:
        raise ValueError("LLM 返回空 choices")
    text = _content_of(resp.choices[0])
    cleaned = strip_json_fence(text)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ValueError(f"LLM JSON 解析失败: {exc}; 原始输出片段: {text[:200]!r}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"LLM JSON 顶层不是对象: {type(data).__name__}")
    return data


def stream_chat(
    messages: list[dict],
    model: str | None = None,
    temperature: float | None = None,
    max_tokens: int = 900,
    timeout: float = 60,
) -> Iterator[str]:
    """Streaming chat completion; yields non-empty text deltas. Errors propagate."""
    client = get_openai_client()
    kwargs: dict[str, Any] = {
        "model": model or settings.LLM_MODEL_ANSWER,
        "messages": messages,
        "temperature": settings.LLM_TEMPERATURE if temperature is None else temperature,
        "max_tokens": max_tokens,
        "timeout": timeout,
        "stream": True,
    }
    stream = client.chat.completions.create(**kwargs)
    for chunk in stream:
        choices = getattr(chunk, "choices", None) or []
        if not choices:
            continue
        delta = getattr(choices[0], "delta", None)
        text = getattr(delta, "content", None) if delta is not None else None
        if text:
            yield text


def reset_openai_client() -> None:
    global _client
    with _lock:
        _client = None


__all__ = [
    "get_openai_client",
    "chat",
    "chat_json",
    "stream_chat",
    "strip_json_fence",
    "reset_openai_client",
]
