"""DashScope TextReRank wrapper.

Callers are responsible for truncating each input document to <= 2000 chars.
Returns results sorted by relevance_score descending:
``[{"index": original_index, "relevance_score": float}, ...]``
"""

from __future__ import annotations

from typing import Any

import dashscope

from config.settings import is_placeholder, settings


def _get(obj: Any, key: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default)
    try:
        return obj[key]
    except Exception:  # noqa: BLE001
        return getattr(obj, key, default)


def rerank(
    query: str,
    documents: list[str],
    top_n: int | None = None,
    instruct: str | None = None,
) -> list[dict]:
    """Rerank ``documents`` against ``query``; returns top results sorted by score desc."""
    if not documents:
        return []
    if is_placeholder(settings.OPENAI_API_KEY):
        raise RuntimeError("OPENAI_API_KEY 未配置，无法调用 DashScope TextReRank")
    n = top_n if top_n is not None else min(settings.RERANK_TOP_N, len(documents))
    n = max(1, min(int(n), len(documents)))
    try:
        response = dashscope.TextReRank.call(
            model=settings.TEXT_RERANK_MODEL,
            api_key=settings.OPENAI_API_KEY,
            query=query,
            documents=documents,
            instruct=instruct if instruct is not None else settings.TEXT_RERANK_INSTRUCT,
            top_n=n,
        )
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"DashScope rerank 调用异常: {exc}") from exc

    status_code = _get(response, "status_code")
    if status_code != 200:
        message = _get(response, "message") or _get(response, "code") or "unknown error"
        raise RuntimeError(f"DashScope rerank 调用失败(status={status_code}): {message}")

    output = _get(response, "output") or {}
    results = _get(output, "results")
    if not results:
        raise RuntimeError("DashScope rerank 返回缺少 output.results")

    parsed: list[dict] = []
    try:
        for item in results:
            parsed.append(
                {
                    "index": int(_get(item, "index")),
                    "relevance_score": float(_get(item, "relevance_score")),
                }
            )
    except (TypeError, ValueError) as exc:
        raise RuntimeError(f"DashScope rerank 结果解析失败: {exc}") from exc

    parsed.sort(key=lambda r: r["relevance_score"], reverse=True)
    return parsed[:n]


__all__ = ["rerank"]
