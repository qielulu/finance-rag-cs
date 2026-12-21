"""Offline tests for filter validation / Milvus expression building / product-name matching."""

from __future__ import annotations

import pytest

from processor.query_processor.errors import INVALID_FILTER, RetrievalPipelineError
from processor.query_processor.nodes import c_retrieve as r

PRODUCTS = [
    "天弘余额宝货币市场基金",
    "易方达纯债债券型证券投资基金",
    "易方达增强回报债券型证券投资基金",
    "易方达蓝筹精选混合型证券投资基金",
    "兴全合润混合型证券投资基金",
    "招商中证白酒指数证券投资基金",
    "华夏上证科创板50成份交易型开放式指数证券投资基金",
    "建信理财嘉鑫（稳利）固收类封闭式产品2026年第722期",
    "浦银理财多季鑫封闭式117号理财产品",
]


# ------------------------------------------------------- validate_filters
def test_validate_filters_none_and_empty():
    assert r.validate_filters(None) == {}
    assert r.validate_filters({}) == {}
    assert r.validate_filters({"product_type": None, "risk_level": ""}) == {}
    assert r.validate_filters({"unknown_key": "x"}) == {}


def test_validate_filters_valid():
    assert r.validate_filters({"product_type": "固收类", "risk_level": "R2"}) == {
        "product_type": "固收类",
        "risk_level": "R2",
    }
    assert r.validate_filters({"product_type": " 权益类 "}) == {"product_type": "权益类"}
    for risk in ("R1", "R2", "R3", "R4", "R5", "未知"):
        assert r.validate_filters({"risk_level": risk}) == {"risk_level": risk}
    for ptype in ("现金管理类", "固收类", "混合类", "权益类", "其他"):
        assert r.validate_filters({"product_type": ptype}) == {"product_type": ptype}


@pytest.mark.parametrize(
    "bad",
    [
        {"product_type": "股票型"},
        {"risk_level": "R9"},
        {"risk_level": "r2"},
        {"product_type": 123},
        {"risk_level": ["R2"]},
        ["固收类"],
        "固收类",
    ],
)
def test_validate_filters_invalid_raises(bad):
    with pytest.raises(RetrievalPipelineError) as exc_info:
        r.validate_filters(bad)
    assert exc_info.value.code == INVALID_FILTER
    assert str(exc_info.value) == exc_info.value.message


# ---------------------------------------------------- build_filter_clauses
def test_build_filter_clauses_page_filters_only():
    clauses = r.build_filter_clauses({"product_type": "固收类", "risk_level": "R2"}, [])
    assert clauses == ['product_type == "固收类"', 'risk_level == "R2"']
    assert r.build_filter_clauses({}, []) == []
    assert r.build_filter_clauses(None, None) == []


def test_build_filter_clauses_product_single_and_multi():
    assert r.build_filter_clauses({}, ["天弘余额宝货币市场基金"]) == [
        'product_name == "天弘余额宝货币市场基金"'
    ]
    assert r.build_filter_clauses(
        {"product_type": "固收类"},
        ["易方达纯债债券型证券投资基金", "易方达增强回报债券型证券投资基金"],
    ) == [
        'product_type == "固收类"',
        'product_name in ["易方达纯债债券型证券投资基金", "易方达增强回报债券型证券投资基金"]',
    ]


def test_build_filter_clauses_escapes_values():
    clauses = r.build_filter_clauses({}, ['坏"名称\\带引号\'x'])
    assert clauses == ['product_name == "坏\\"名称\\\\带引号\\\'x"']


def test_resolve_filter_expr_combines_and_skips_failures():
    expr = r.resolve_filter_expr(
        "天弘余额宝货币市场基金的管理费是多少？",
        {"risk_level": "R1"},
        product_names_getter=lambda: PRODUCTS,
    )
    assert expr == 'risk_level == "R1" and product_name == "天弘余额宝货币市场基金"'

    def boom():
        raise RuntimeError("mongo down")

    expr = r.resolve_filter_expr("天弘余额宝货币市场基金的管理费", {"product_type": "现金管理类"}, boom)
    assert expr == 'product_type == "现金管理类"'

    assert r.resolve_filter_expr("管理费是多少", None, lambda: PRODUCTS) is None


# ----------------------------------------------------- match_product_names
def test_match_product_names_single():
    assert r.match_product_names("天弘余额宝货币市场基金的管理费是多少？", PRODUCTS) == [
        "天弘余额宝货币市场基金"
    ]


def test_match_product_names_multi():
    query = "易方达纯债债券型证券投资基金和易方达增强回报债券型证券投资基金的托管费哪个高？"
    matched = r.match_product_names(query, PRODUCTS)
    assert set(matched) == {"易方达纯债债券型证券投资基金", "易方达增强回报债券型证券投资基金"}
    assert len(matched) == 2
    assert [len(n) for n in matched] == sorted((len(n) for n in matched), reverse=True)


def test_match_product_names_longest_wins_when_contained():
    names = ["招商中证白酒指数证券投资基金", "招商中证白酒指数证券投资基金(LOF)"]
    query = "招商中证白酒指数证券投资基金(LOF)的管理费是多少？"
    assert r.match_product_names(query, names) == ["招商中证白酒指数证券投资基金(LOF)"]
    # Query only mentions the shorter name → longer is not matched, shorter kept.
    assert r.match_product_names("招商中证白酒指数证券投资基金的费率", names) == [
        "招商中证白酒指数证券投资基金"
    ]


def test_match_product_names_no_hit_and_filters_noise():
    assert r.match_product_names("管理费是多少？", PRODUCTS) == []
    noisy = ["", "  ", "未知", "AB", None, 123, "天弘余额宝货币市场基金", "天弘余额宝货币市场基金"]
    assert r.match_product_names("天弘余额宝货币市场基金", noisy) == ["天弘余额宝货币市场基金"]


def test_match_product_names_case_insensitive():
    names = ["华夏上证科创板50成份ETF"]
    assert r.match_product_names("华夏上证科创板50成份etf的费率", names) == ["华夏上证科创板50成份ETF"]
