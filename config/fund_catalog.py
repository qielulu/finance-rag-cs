"""Shared catalog of the eight 易方达 funds used by Phase 2 features.

The seed holdings, chat validation, fake fund links and mock fund pages must
use one source of truth.  This is static demo metadata, not live NAV data.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class FundProduct:
    fund_code: str
    product_name: str
    short_name: str
    share_class: str
    product_type: str
    risk_level: str


FUND_CATALOG: tuple[FundProduct, ...] = (
    FundProduct(
        fund_code="110006",
        product_name="易方达货币市场基金",
        short_name="易方达货币A",
        share_class="A",
        product_type="现金管理类",
        risk_level="R1",
    ),
    FundProduct(
        fund_code="110037",
        product_name="易方达纯债债券型证券投资基金",
        short_name="易方达纯债债券A",
        share_class="A",
        product_type="固收类",
        risk_level="R2",
    ),
    FundProduct(
        fund_code="110017",
        product_name="易方达增强回报债券型证券投资基金",
        short_name="易方达增强回报债券A",
        share_class="A",
        product_type="固收类",
        risk_level="R3",
    ),
    FundProduct(
        fund_code="110027",
        product_name="易方达安心回报债券型证券投资基金",
        short_name="易方达安心回报债券A",
        share_class="A",
        product_type="固收类",
        risk_level="R3",
    ),
    FundProduct(
        fund_code="005827",
        product_name="易方达蓝筹精选混合型证券投资基金",
        short_name="易方达蓝筹精选混合A",
        share_class="A",
        product_type="混合类",
        risk_level="R4",
    ),
    FundProduct(
        fund_code="110022",
        product_name="易方达消费行业股票型证券投资基金",
        short_name="易方达消费行业股票A",
        share_class="A",
        product_type="权益类",
        risk_level="R4",
    ),
    FundProduct(
        fund_code="110020",
        product_name="易方达沪深300交易型开放式指数发起式证券投资基金联接基金",
        short_name="易方达沪深300ETF联接A",
        share_class="A",
        product_type="权益类",
        risk_level="R4",
    ),
    FundProduct(
        fund_code="513050",
        product_name="易方达中证海外中国互联网50交易型开放式指数证券投资基金",
        short_name="易方达中证海外中国互联网50ETF",
        share_class="无份额分级",
        product_type="权益类",
        risk_level="R5",
    ),
)

FUND_BY_CODE: dict[str, FundProduct] = {
    item.fund_code: item for item in FUND_CATALOG
}


def get_fund(fund_code: str) -> FundProduct | None:
    """Return catalog metadata by exact six-digit fund code, or ``None``."""
    return FUND_BY_CODE.get(str(fund_code).strip())


def fund_to_holding(product: FundProduct) -> dict[str, str]:
    """Return the public holding fields for a catalog product."""
    return {
        "fund_code": product.fund_code,
        "product_name": product.product_name,
        "short_name": product.short_name,
        "share_class": product.share_class,
    }


__all__ = [
    "FUND_BY_CODE",
    "FUND_CATALOG",
    "FundProduct",
    "fund_to_holding",
    "get_fund",
]
