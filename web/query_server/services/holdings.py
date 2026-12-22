"""Current-principal holdings helpers for the retrieval server."""

from __future__ import annotations

from typing import Any, Iterable

from config.fund_catalog import fund_to_holding, get_fund
from utils import mongo_utils
from utils.logger import get_logger
from web.common.auth import RequestIdentity

logger = get_logger(__name__)

HOLDINGS_COLLECTION = "holdings"


def _holding_docs(identity: RequestIdentity) -> list[dict[str, Any]]:
    if not identity.authenticated:
        return []
    cursor = mongo_utils.get_collection(HOLDINGS_COLLECTION).find(
        {"username": identity.user_id},
        # MongoDB forbids mixing exclusion and inclusion fields in one
        # projection. Only fund_code is needed; omit _id explicitly.
        {"_id": 0, "fund_code": 1},
    )
    return list(cursor)


def holding_codes(identity: RequestIdentity) -> set[str]:
    """Return catalog-backed holding codes owned by a logged-in principal."""
    return {
        str(doc.get("fund_code"))
        for doc in _holding_docs(identity)
        if get_fund(str(doc.get("fund_code", ""))) is not None
    }


def public_holdings(identity: RequestIdentity) -> dict[str, Any]:
    """Return the frozen four-field holdings projection, or the exact guest shape."""
    if not identity.authenticated:
        return {"authenticated": False, "items": []}
    items: list[dict[str, str]] = []
    seen: set[str] = set()
    for doc in _holding_docs(identity):
        product = get_fund(str(doc.get("fund_code", "")))
        if product is None or product.fund_code in seen:
            continue
        seen.add(product.fund_code)
        items.append(fund_to_holding(product))
    items.sort(key=lambda item: item["fund_code"])
    return {"authenticated": True, "items": items}


def filter_selected_products(
    identity: RequestIdentity,
    selected_products: Iterable[str] | None,
    *,
    conversation_id: str,
) -> list[str]:
    """Keep only unique current-owner holdings, preserving request order."""
    if not identity.authenticated or not selected_products:
        return []
    owned = holding_codes(identity)
    accepted: list[str] = []
    seen: set[str] = set()
    ignored = 0
    for raw_code in selected_products:
        code = str(raw_code).strip()
        if not code or code in seen:
            continue
        seen.add(code)
        if code in owned:
            accepted.append(code)
        else:
            ignored += 1
    if ignored:
        logger.warning(
            "已忽略不属于当前持仓或目录中不存在的基金代码: count=%d conversation_id=%s",
            ignored,
            conversation_id,
        )
    return accepted


def build_fund_links(
    identity: RequestIdentity,
    queried_funds: Iterable[dict[str, Any]] | None,
) -> list[dict[str, str]]:
    """Build canonical mock-page links for unheld catalog funds."""
    if not identity.authenticated or not queried_funds:
        return []
    owned = holding_codes(identity)
    links: list[dict[str, str]] = []
    seen: set[str] = set()
    for raw in queried_funds:
        if not isinstance(raw, dict):
            continue
        code = str(raw.get("fund_code", "")).strip()
        product = get_fund(code)
        if product is None or code in owned or code in seen:
            continue
        seen.add(code)
        links.append(
            {
                "fund_code": product.fund_code,
                "fund_name": product.product_name,
                "short_name": product.short_name,
                "url": f"/mock/fund/{product.fund_code}",
                "label": f"查看 {product.short_name} 模拟基金页",
            }
        )
    return links


__all__ = [
    "build_fund_links",
    "filter_selected_products",
    "holding_codes",
    "public_holdings",
]
