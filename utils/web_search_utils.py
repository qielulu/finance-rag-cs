"""Web search via Bailian EnhancedSearch MCP (``search_pro`` tool) — contract v1.5.

Endpoint: ``settings.MCP_DASHSCOPE_BASE_URL`` (Streamable HTTP MCP endpoint; stateless JSON-RPC).
Auth: ``Authorization: Bearer <QWEN_API_KEY>`` (falls back to resolved OPENAI_API_KEY, which is the
      same DashScope key in this project's env setup).
Limits: ``WEB_SEARCH_TIMEOUT_SECONDS`` (default 8), ``WEB_SEARCH_TOP_N`` (default 5),
        ``WEB_SEARCH_CATEGORY`` (empty = 综合 / general; optional e.g. ``finance``).

The function raises ``RuntimeError`` on any failure (not configured, timeout, HTTP/RPC error,
bad payload); callers (query_processor) must degrade gracefully. Never logs the token.
"""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import urlparse

import requests

from config.settings import is_placeholder, settings
from utils.logger import get_logger

logger = get_logger(__name__)

SEARCH_TOOL = "search_pro"
MAX_QUERY_CHARS = 500
MAX_SNIPPET_CHARS = 800


def get_search_bearer_token() -> str:
    """Return the Bearer token: process-env ``QWEN_API_KEY`` first, then resolved OPENAI_API_KEY."""
    for candidate in (getattr(settings, "QWEN_API_KEY", ""), settings.OPENAI_API_KEY):
        value = (candidate or "").strip()
        if value and not is_placeholder(value):
            return value
    return ""


def is_web_search_configured() -> bool:
    return bool((settings.MCP_DASHSCOPE_BASE_URL or "").strip()) and bool(get_search_bearer_token())


def _extract_text_content(payload: dict) -> str:
    """MCP tool result -> text (result.content[*].text joined)."""
    result = payload.get("result")
    if not isinstance(result, dict):
        raise RuntimeError("MCP 返回缺少 result")
    if result.get("isError"):
        raise RuntimeError("MCP 工具返回错误")
    contents = result.get("content") or []
    texts = [str(c.get("text") or "") for c in contents if isinstance(c, dict) and c.get("type") == "text"]
    text = "\n".join(t for t in texts if t).strip()
    if not text:
        raise RuntimeError("MCP 返回缺少文本内容")
    return text


def _parse_pages(text: str) -> list[dict]:
    try:
        obj: Any = json.loads(text)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"MCP 搜索结果不是合法 JSON: {exc}") from exc
    if isinstance(obj, dict) and isinstance(obj.get("pages"), list):
        pages = obj["pages"]
    elif isinstance(obj, list):
        pages = obj
    else:
        raise RuntimeError("MCP 搜索结果缺少 pages 列表")
    return [p for p in pages if isinstance(p, dict)]


def _to_result(page: dict, index: int) -> dict:
    url = str(page.get("url") or "").strip()
    hostname = str(page.get("hostname") or "").strip()
    if not hostname and url:
        try:
            hostname = urlparse(url).hostname or ""
        except Exception:  # noqa: BLE001
            hostname = ""
    snippet = str(page.get("snippet") or "").strip()
    if len(snippet) > MAX_SNIPPET_CHARS:
        snippet = snippet[:MAX_SNIPPET_CHARS] + "…"
    return {
        "index": index,
        "source": "web",
        "title": str(page.get("title") or "").strip() or hostname or url,
        "url": url,
        "snippet": snippet,
        "hostname": hostname,
    }


def web_search(
    query: str,
    top_n: int | None = None,
    category: str | None = None,
    timeout: float | None = None,
) -> list[dict]:
    """Search the web via Bailian EnhancedSearch MCP ``search_pro``.

    Returns up to ``top_n`` items: ``[{"index","source":"web","title","url","snippet","hostname"}]``.
    Raises ``RuntimeError`` on any failure.
    """
    q = " ".join((query or "").split())[:MAX_QUERY_CHARS]
    if len(q) < 2:
        raise RuntimeError("搜索查询过短（至少 2 个字符）")
    if not is_web_search_configured():
        raise RuntimeError("联网搜索未配置：需要 MCP_DASHSCOPE_BASE_URL 与 QWEN_API_KEY/OPENAI_API_KEY")

    n = int(top_n if top_n is not None else (settings.WEB_SEARCH_TOP_N or 5))
    n = max(1, min(n, 20))
    cat = (category if category is not None else (settings.WEB_SEARCH_CATEGORY or "")).strip()
    t = float(timeout if timeout is not None else (settings.WEB_SEARCH_TIMEOUT_SECONDS or 8))

    arguments: dict[str, Any] = {"query": q}
    if cat:
        arguments["category"] = cat

    url = settings.MCP_DASHSCOPE_BASE_URL.strip()
    headers = {
        "Authorization": f"Bearer {get_search_bearer_token()}",
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": SEARCH_TOOL, "arguments": arguments},
    }
    try:
        resp = requests.post(url, headers=headers, json=body, timeout=t)
    except requests.RequestException as exc:
        raise RuntimeError(f"联网搜索请求失败: {type(exc).__name__}") from exc
    if resp.status_code != 200:
        raise RuntimeError(f"联网搜索 HTTP {resp.status_code}")
    try:
        payload = resp.json()
    except ValueError as exc:
        raise RuntimeError("联网搜索返回非 JSON") from exc
    if isinstance(payload, dict) and payload.get("error"):
        err = payload["error"]
        msg = err.get("message") if isinstance(err, dict) else str(err)
        raise RuntimeError(f"联网搜索 RPC 错误: {msg}")
    text = _extract_text_content(payload)
    pages = _parse_pages(text)
    results = [_to_result(p, i) for i, p in enumerate(pages[:n], start=1)]
    if not results:
        raise RuntimeError("联网搜索无结果")
    return results


__all__ = ["SEARCH_TOOL", "get_search_bearer_token", "is_web_search_configured", "web_search"]
