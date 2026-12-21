"""Helpers for normalising web search results and converting them into retrieval candidates (contract v1.5)."""

from __future__ import annotations

from typing import Any, Iterable
from urllib.parse import urlparse


def normalize_web_results(raw: Any) -> list[dict]:
    """Normalise ``utils.web_search_utils.web_search`` output to a stable shape.

    Returns ``[{"index", "source":"web", "title", "url", "snippet", "hostname"}]``
    (index re-numbered 1..n; malformed items dropped).
    """
    results: list[dict] = []
    if not isinstance(raw, (list, tuple)):
        return results
    for item in raw:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        hostname = str(item.get("hostname") or "").strip()
        if not hostname and url:
            try:
                hostname = urlparse(url).hostname or ""
            except Exception:  # noqa: BLE001
                hostname = ""
        title = str(item.get("title") or "").strip() or hostname or url
        snippet = str(item.get("snippet") or "").strip()
        if not (title or snippet):
            continue
        results.append(
            {
                "index": len(results) + 1,
                "source": "web",
                "title": title,
                "url": url,
                "snippet": snippet,
                "hostname": hostname,
            }
        )
    return results


def web_results_to_candidates(web_results: Iterable[dict]) -> list[dict]:
    """Convert normalised web results into rerank/generation candidates.

    ``text`` is ``"{title}。{snippet}"`` so the reranker / judge / generator can
    treat web items uniformly with KB chunks while ``source="web"`` keeps them
    distinguishable (untrusted data, web citation shape).
    """
    candidates: list[dict] = []
    for item in web_results or []:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "")
        snippet = str(item.get("snippet") or "")
        text = f"{title}。{snippet}" if snippet else title
        candidates.append(
            {
                "source": "web",
                "chunk_id": None,
                "doc_id": None,
                "text": text,
                "filename": str(item.get("hostname") or title),
                "title": title,
                "url": str(item.get("url") or ""),
                "hostname": str(item.get("hostname") or ""),
                "snippet": snippet,
                "product_name": "",
                "product_type": "",
                "risk_level": "",
                "section_path": "",
                "rrf_score": 0.0,
            }
        )
    return candidates


__all__ = ["normalize_web_results", "web_results_to_candidates"]
