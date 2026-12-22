from __future__ import annotations

from config.fund_catalog import FUND_CATALOG, get_fund


def test_fund_catalog_has_eight_unique_products_and_expected_codes():
    assert len(FUND_CATALOG) == 8
    assert {item.fund_code for item in FUND_CATALOG} == {
        "110006",
        "110037",
        "110017",
        "110027",
        "005827",
        "110022",
        "110020",
        "513050",
    }
    assert all(
        item.product_name and item.short_name and item.share_class
        for item in FUND_CATALOG
    )


def test_fund_lookup_and_holding_seed_products():
    assert get_fund("005827").short_name == "易方达蓝筹精选混合A"
    assert get_fund("110006").short_name == "易方达货币A"
    assert get_fund("513050").short_name == "易方达中证海外中国互联网50ETF"
    assert get_fund("513050").share_class == "无份额分级"
    assert get_fund("999999") is None
