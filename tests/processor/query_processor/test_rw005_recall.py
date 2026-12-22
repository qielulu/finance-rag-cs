"""Offline deterministic tests for RW-005 (recall / product-filter fixes).

Covers: share-class alias → full product name mapping, multi-product filters,
deterministic section-heading expansion queries, soft-filter merge of an
unfiltered recall (warning + span/attributes + filtered-first ordering),
multi-product per-product rerank round-robin and supplement penalty.
"""

from __future__ import annotations

import pytest

from config.settings import settings
from processor.query_processor.nodes import c_retrieve as r
from processor.query_processor.nodes import d_rerank
from processor.query_processor.prompts.judge_prompt import JUDGE_SYSTEM_PROMPT, build_judge_user
from .helpers import FakeChunks, FakeDocuments, FakeMilvus, doc_from_chunk, hit

PRODUCTS = [
    "易方达货币市场基金",
    "易方达纯债债券型证券投资基金",
    "易方达增强回报债券型证券投资基金",
    "易方达蓝筹精选混合型证券投资基金",
    "易方达基金产品目录",
]
ALIASES = {
    "易方达货币A": ["易方达货币市场基金"],
    "易方达纯债债券A": ["易方达纯债债券型证券投资基金"],
    "易方达增强回报债券A": ["易方达增强回报债券型证券投资基金"],
    "易方达蓝筹精选混合A": ["易方达蓝筹精选混合型证券投资基金"],
    "易方达基金智能客服": ["易方达基金产品目录"],
}
H_KA = "易方达货币市场基金"


class FakeSpan:
    def __init__(self, name, init):
        self.name = name
        self.init = init
        self.output = None
        self.metadata = None
        self.level = None
        self.ended = False

    def end(self, **kwargs):
        self.ended = True
        self.output = kwargs.get("output")
        self.metadata = kwargs.get("metadata")
        self.level = kwargs.get("level")

    def update(self, **kwargs):  # pragma: no cover - unused
        pass


class FakeTrace:
    trace_id = "trace-test"

    def __init__(self):
        self.spans: list[FakeSpan] = []
        self.meta: dict = {}

    def span(self, name, **kwargs):
        span = FakeSpan(name, kwargs)
        self.spans.append(span)
        return span

    def set_metadata(self, **kwargs):
        self.meta.update(kwargs)

    def by_name(self, name):
        return next(s for s in self.spans if s.name == name)


def _chunk_doc(chunk_id, *, text, product_name, filename, section="费用", risk_level="R1"):
    return {
        "_id": chunk_id,
        "doc_id": chunk_id.split(":")[0],
        "text": text,
        "filename": filename,
        "title": filename,
        "product_name": product_name,
        "product_type": "现金管理类",
        "risk_level": risk_level,
        "section_path": section,
    }


def _patch(monkeypatch, milvus, documents, chunks, embed_calls=None):
    def fake_embed(query):
        if embed_calls is not None:
            embed_calls.append(query)
        return [0.1, 0.2], {1: 0.5}

    def fake_get_collection(name):
        return documents if name == "documents" else chunks

    monkeypatch.setattr(r, "embed_query", fake_embed)
    monkeypatch.setattr(r, "get_milvus_client", lambda: milvus)
    monkeypatch.setattr(r, "get_collection", fake_get_collection)


# ----------------------------------------------------------- pure helpers
def test_derive_alias_from_filename():
    assert r.derive_alias_from_filename("易方达货币A-基金产品资料概要更新-20261118.pdf", H_KA) == "易方达货币A"
    assert (
        r.derive_alias_from_filename("易方达蓝筹精选混合A-基金产品资料概要更新-20261130.pdf", "易方达蓝筹精选混合型证券投资基金")
        == "易方达蓝筹精选混合A"
    )
    assert r.derive_alias_from_filename("易方达基金智能客服-产品目录与能力说明.md", "易方达基金产品目录") == "易方达基金智能客服"
    # full-name filename is not an alias
    assert r.derive_alias_from_filename("易方达货币市场基金-2026年第3季度报告.pdf", H_KA) is None
    assert r.derive_alias_from_filename("", H_KA) is None


def test_match_products_share_class_alias_to_full_name():
    m = r.match_products("易方达货币A的基金代码、管理费和托管费分别是多少？", PRODUCTS, ALIASES)
    assert m["products"] == ["易方达货币市场基金"]
    assert m["aliases"] == ["易方达货币A"]
    assert m["via_alias"] is True


def test_match_products_alias_does_not_cross_match_other_products():
    # 易方达货币A must only map to 易方达货币市场基金 (no partial-name narrowing of others).
    for alias, targets in ALIASES.items():
        m = r.match_products(f"{alias}的费率是多少？", PRODUCTS, ALIASES)
        assert m["products"] == list(targets), (alias, m)
    # A partial share-class name without the class suffix does not match anything.
    assert r.match_products("易方达货币的费率是多少？", PRODUCTS, ALIASES)["products"] == []
    assert r.match_products("易方达纯债的费率", PRODUCTS, ALIASES)["products"] == []


def test_match_products_multi_product_keeps_all():
    q = "易方达纯债债券A和易方达增强回报债券A的管理费与风险等级有什么区别？"
    m = r.match_products(q, PRODUCTS, ALIASES)
    assert set(m["products"]) == {"易方达纯债债券型证券投资基金", "易方达增强回报债券型证券投资基金"}
    assert len(m["products"]) == 2
    assert m["via_alias"] is True


def test_match_products_full_name_and_dedupe():
    m = r.match_products("易方达货币市场基金的费率", PRODUCTS, ALIASES)
    assert m["products"] == [H_KA]
    assert m["via_alias"] is False
    # alias + full name for the same product → single product, via_alias True
    m2 = r.match_products("易方达货币A（易方达货币市场基金）的管理费", PRODUCTS, ALIASES)
    assert m2["products"] == [H_KA]
    assert m2["via_alias"] is True


def test_build_product_clauses_single_multi_and_escape():
    assert r.build_product_clauses([H_KA]) == ['product_name == "易方达货币市场基金"']
    clauses = r.build_product_clauses(["易方达纯债债券型证券投资基金", "易方达增强回报债券型证券投资基金"])
    assert clauses == ['product_name in ["易方达纯债债券型证券投资基金", "易方达增强回报债券型证券投资基金"]']
    assert r.build_product_clauses(['A"B']) == ['product_name == "A\\"B"']
    assert r.build_product_clauses([]) == []


def test_build_expansion_phrases_and_aspect_keywords():
    assert r.build_expansion_phrases("易方达货币A的基金代码、管理费和托管费分别是多少？") == [
        "基金运作相关费用 管理费 托管费 年费率",
        "产品概况 基金代码 基金简称 基金管理人 基金类型",
    ]
    assert r.build_expansion_phrases("易方达蓝筹精选混合A的申购费和赎回费规则是怎样的？") == [
        "基金销售相关费用 申购费 赎回费 费率"
    ]
    assert r.build_expansion_phrases("易方达纯债债券A和易方达增强回报债券A的管理费与风险等级有什么区别？") == [
        "基金运作相关费用 管理费 托管费 年费率",
        "风险等级 风险收益特征",
    ]
    assert r.build_expansion_phrases("易方达基金智能客服目前收录了哪些产品，可以咨询哪些问题？") == []
    assert r.extract_aspect_keywords("易方达纯债债券A和易方达增强回报债券A的管理费与风险等级有什么区别？") == [
        "管理费",
        "风险等级",
    ]
    assert r.extract_aspect_keywords("量子纠缠是什么？") == []


def test_resolve_filter_plan_alias_multi_and_failure():
    def directory():
        return PRODUCTS, ALIASES, {"doc1": "易方达货币A-基金产品资料概要更新.pdf"}

    plan = r.resolve_filter_plan("易方达货币A的费率是多少？", {}, directory)
    assert plan["filter_expr"] == 'product_name == "易方达货币市场基金"'
    assert plan["via_alias"] is True
    assert plan["matched_products"] == [H_KA]

    plan2 = r.resolve_filter_plan(
        "易方达纯债债券A和易方达增强回报债券A的管理费区别", {"risk_level": "R2"}, directory
    )
    assert plan2["filter_expr"].startswith('risk_level == "R2" and product_name in [')
    assert set(plan2["matched_products"]) == {
        "易方达纯债债券型证券投资基金",
        "易方达增强回报债券型证券投资基金",
    }
    assert plan2["page_expr"] == 'risk_level == "R2"'

    def boom():
        raise RuntimeError("mongo down")

    plan3 = r.resolve_filter_plan("易方达货币A的费率", {"product_type": "现金管理类"}, boom)
    assert plan3["filter_expr"] == 'product_type == "现金管理类"'
    assert plan3["matched_products"] == []


# ------------------------------------------------------------ node: recall
def _alias_env(monkeypatch, *, via_alias, summary_filename="易方达货币A-基金产品资料概要更新.pdf"):
    docs = FakeDocuments(
        docs=[
            {"_id": "d1", "product_name": H_KA, "filename": summary_filename},
            {
                "_id": "d2",
                "product_name": "易方达纯债债券型证券投资基金",
                "filename": "易方达纯债债券A-基金产品资料概要更新.pdf",
            },
        ]
    )
    chunk_docs = [
        _chunk_doc("d1:0000", text="管理费 年费率 0.15%", product_name=H_KA, filename=summary_filename),
        _chunk_doc(
            "d2:0000",
            text="其他产品 管理费 年费率 0.30%",
            product_name="易方达纯债债券型证券投资基金",
            filename="易方达纯债债券A-基金产品资料概要更新.pdf",
        ),
    ]
    chunks = FakeChunks(chunk_docs)
    filtered = [[hit("d1:0000", 0.03, product_name=H_KA)]]
    unfiltered = [[hit("d1:0000", 0.03, product_name=H_KA), hit("d2:0000", 0.02, product_name="易方达纯债债券型证券投资基金")]]
    question = "易方达货币A的管理费是多少？" if via_alias else "易方达货币市场基金的管理费是多少？"
    # 1) primary (filtered), 2) expansion (filtered), 3) soft-filter supplement (unfiltered)
    milvus = FakeMilvus(hit_sequence=[filtered, filtered, unfiltered])
    embed_calls: list[str] = []
    _patch(monkeypatch, milvus, docs, chunks, embed_calls)
    trace = FakeTrace()
    state = {"question": question, "rewritten_query": question, "filters": {}, "warnings": [], "trace": trace}
    return r.run(state), milvus, trace, embed_calls


def test_alias_filter_triggers_soft_merge_with_warning_and_span(monkeypatch):
    update, milvus, trace, embed_calls = _alias_env(monkeypatch, via_alias=True)
    assert update["filter_expr"] == 'product_name == "易方达货币市场基金"'
    assert update["matched_products"] == [H_KA]
    assert update["alias_used"] is True
    assert update["soft_filter_merged"] is True
    assert "soft_filter_merged_unfiltered" in update["warnings"]
    # searches: primary + expansion (both filtered) + one unfiltered supplement
    assert len(milvus.search_calls) == 3
    assert milvus.search_calls[0]["reqs"][0].expr == 'product_name == "易方达货币市场基金"'
    assert milvus.search_calls[1]["reqs"][0].expr == 'product_name == "易方达货币市场基金"'
    assert milvus.search_calls[2]["reqs"][0].expr is None
    # expansion embedding uses the full product name + section phrase
    assert embed_calls == [
        "易方达货币A的管理费是多少？",
        "易方达货币市场基金 基金运作相关费用 管理费 托管费 年费率",
    ]
    # merged candidates: filtered hit first, supplement hit appended and flagged
    assert [c["chunk_id"] for c in update["candidates"]] == ["d1:0000", "d2:0000"]
    assert not update["candidates"][0].get("is_supplement")
    assert update["candidates"][1].get("is_supplement") is True
    # span outputs / attributes record the warning flags
    span = trace.by_name("milvus_search")
    assert span.output["alias_used"] is True
    assert span.output["soft_filter_merged"] is True
    assert span.output["matched_products"] == [H_KA]
    assert span.output["search_count"] == 3
    assert span.metadata["soft_filter_merged"] is True
    assert span.metadata["alias_used"] is True
    assert span.level == "WARNING"
    assert trace.meta["matched_products"] == [H_KA]
    assert trace.meta["product_filter_via_alias"] is True


def test_full_name_filter_with_summary_doc_skips_soft_merge(monkeypatch):
    update, milvus, trace, _ = _alias_env(monkeypatch, via_alias=False)
    assert update["filter_expr"] == 'product_name == "易方达货币市场基金"'
    assert update["alias_used"] is False
    assert update["soft_filter_merged"] is False
    assert "soft_filter_merged_unfiltered" not in update["warnings"]
    # only primary + expansion (both filtered); no unfiltered supplement
    assert len(milvus.search_calls) == 2
    assert all(call["reqs"][0].expr == 'product_name == "易方达货币市场基金"' for call in milvus.search_calls)
    assert [c["chunk_id"] for c in update["candidates"]] == ["d1:0000"]
    assert trace.by_name("milvus_search").metadata["soft_filter_merged"] is False


def test_missing_summary_doc_triggers_soft_merge_without_alias(monkeypatch):
    update, milvus, _, _ = _alias_env(
        monkeypatch, via_alias=False, summary_filename="易方达货币市场基金-2026年第3季度报告.pdf"
    )
    assert update["alias_used"] is False
    assert update["soft_filter_merged"] is True
    assert "soft_filter_merged_unfiltered" in update["warnings"]
    assert len(milvus.search_calls) == 3


def test_multi_product_query_keeps_both_products_and_recalls_per_product(monkeypatch):
    docs = FakeDocuments(
        docs=[
            {"_id": "d1", "product_name": H_KA, "filename": "易方达货币A-基金产品资料概要更新.pdf"},
            {"_id": "d2", "product_name": "易方达纯债债券型证券投资基金", "filename": "易方达纯债债券A-基金产品资料概要更新.pdf"},
            {"_id": "d3", "product_name": "易方达增强回报债券型证券投资基金", "filename": "易方达增强回报债券A-基金产品资料概要更新.pdf"},
        ]
    )
    chunk_docs = [
        _chunk_doc("d2:0000", text="纯债 管理费 0.30%", product_name="易方达纯债债券型证券投资基金", filename="a.pdf"),
        _chunk_doc("d3:0000", text="增强回报 管理费 0.65%", product_name="易方达增强回报债券型证券投资基金", filename="b.pdf"),
    ]
    chunks = FakeChunks(chunk_docs)
    calls: list[str] = []

    class RecordingMilvus(FakeMilvus):
        def hybrid_search(self, **kwargs):
            self.search_calls.append(kwargs)
            expr = kwargs["reqs"][0].expr or ""
            if expr == "":
                # unfiltered supplement: includes one extra (other-product) chunk → merged + warned
                return [[
                    hit("d2:0000", 0.03, product_name="易方达纯债债券型证券投资基金"),
                    hit("d3:0000", 0.02, product_name="易方达增强回报债券型证券投资基金"),
                    hit("d9:0000", 0.01, product_name="易方达货币市场基金"),
                ]]
            if "易方达纯债债券型证券投资基金" in expr and "增强回报" not in expr:
                return [[hit("d2:0000", 0.03, product_name="易方达纯债债券型证券投资基金")]]
            if "增强回报" in expr and "纯债" not in expr:
                return [[hit("d3:0000", 0.03, product_name="易方达增强回报债券型证券投资基金")]]
            return [[
                hit("d2:0000", 0.03, product_name="易方达纯债债券型证券投资基金"),
                hit("d3:0000", 0.02, product_name="易方达增强回报债券型证券投资基金"),
            ]]

    milvus = RecordingMilvus()
    _patch(monkeypatch, milvus, docs, chunks, calls)
    trace = FakeTrace()
    q = "易方达纯债债券A和易方达增强回报债券A的管理费与风险等级有什么区别？"
    update = r.run({"question": q, "rewritten_query": q, "filters": {}, "warnings": [], "trace": trace})
    expected_in = r.combine_clauses([], r.build_product_clauses(update["matched_products"]))
    assert update["filter_expr"] == expected_in
    assert update["filter_expr"].startswith("product_name in [")
    assert set(update["matched_products"]) == {"易方达纯债债券型证券投资基金", "易方达增强回报债券型证券投资基金"}
    assert update["aspect_keywords"] == ["管理费", "风险等级"]
    assert len(update["expansion_phrases"]) == 2
    exprs = [call["reqs"][0].expr for call in milvus.search_calls]
    assert any(e == expected_in for e in exprs)
    assert any('product_name == "易方达纯债债券型证券投资基金"' == e for e in exprs)
    assert any('product_name == "易方达增强回报债券型证券投资基金"' == e for e in exprs)
    assert any(e is None for e in exprs)  # unfiltered supplement (alias-derived filter)
    assert "soft_filter_merged_unfiltered" in update["warnings"]
    ids = [c["chunk_id"] for c in update["candidates"]]
    assert "d2:0000" in ids and "d3:0000" in ids
    # the extra unfiltered chunk has no Mongo doc and is dropped from candidates
    assert "d9:0000" not in ids
    assert update["soft_filter_merged"] is True
    assert trace.by_name("milvus_search").output["expansion_phrases"] == 2


def test_plain_query_without_expansion_terms_uses_single_search(monkeypatch):
    documents = FakeDocuments(docs=[{"_id": "d1", "product_name": H_KA, "filename": "x.pdf"}])
    chunks = FakeChunks([_chunk_doc("d1:0000", text="hello", product_name=H_KA, filename="x.pdf")])
    milvus = FakeMilvus(hits=[[hit("d1:0000", 0.03, product_name=H_KA)]])
    _patch(monkeypatch, milvus, documents, chunks)
    update = r.run({"question": "q", "rewritten_query": "q", "filters": {}, "warnings": []})
    assert len(milvus.search_calls) == 1
    assert update["expansion_phrases"] == []
    assert update["warnings"] == []


# ------------------------------------------------------------ node: rerank
class _FakeRerank:
    def __init__(self, fn):
        self.fn = fn
        self.calls: list[dict] = []

    def __call__(self, **kwargs):
        self.calls.append(kwargs)
        return self.fn(**kwargs)


def _cand(cid, *, product=H_KA, rrf=0.03, supplement=False, text="管理费 0.15%"):
    c = {
        "source": "kb",
        "chunk_id": cid,
        "doc_id": cid.split(":")[0],
        "text": text,
        "filename": "a.pdf",
        "title": "t",
        "product_name": product,
        "product_type": "现金管理类",
        "risk_level": "R1",
        "section_path": "费用",
        "rrf_score": rrf,
    }
    if supplement:
        c["is_supplement"] = True
    return c


def test_rerank_demotes_supplement_hits_on_close_calls(monkeypatch):
    monkeypatch.setattr(settings, "RERANK_TOP_N", 1)
    filtered = _cand("d1:0000", rrf=0.02)
    supplement = _cand("d2:0000", rrf=0.05, supplement=True, product="其他产品")
    fake = _FakeRerank(lambda **kw: [{"index": 1, "relevance_score": 0.80}, {"index": 0, "relevance_score": 0.70}])
    monkeypatch.setattr(d_rerank, "rerank", fake)
    top, degraded = d_rerank.rerank_candidates("q", [filtered, supplement])
    assert degraded is False
    # 0.80 - 0.15 = 0.65 < 0.70 → filtered wins the single slot; reported score stays raw
    assert [c["chunk_id"] for c in top] == ["d1:0000"]
    assert top[0]["score"] == pytest.approx(0.70)


def test_rerank_supplement_can_enter_when_clearly_better(monkeypatch):
    monkeypatch.setattr(settings, "RERANK_TOP_N", 1)
    filtered = _cand("d1:0000", rrf=0.02)
    supplement = _cand("d2:0000", rrf=0.05, supplement=True, product="其他产品")
    fake = _FakeRerank(lambda **kw: [{"index": 1, "relevance_score": 0.95}, {"index": 0, "relevance_score": 0.50}])
    monkeypatch.setattr(d_rerank, "rerank", fake)
    top, degraded = d_rerank.rerank_candidates("q", [filtered, supplement])
    assert degraded is False
    assert [c["chunk_id"] for c in top] == ["d2:0000"]
    assert top[0]["score"] == pytest.approx(0.95)


def test_rerank_degraded_orders_filtered_before_supplement(monkeypatch):
    monkeypatch.setattr(settings, "RERANK_TOP_N", 3)
    filtered_low = _cand("d1:0000", rrf=0.01)
    supplement_high = _cand("d2:0000", rrf=0.09, supplement=True, product="其他产品")
    filtered_high = _cand("d1:0001", rrf=0.05)
    fake = _FakeRerank(lambda **kw: (_ for _ in ()).throw(RuntimeError("down")))
    monkeypatch.setattr(d_rerank, "rerank", fake)
    top, degraded = d_rerank.rerank_candidates("q", [filtered_low, supplement_high, filtered_high])
    assert degraded is True
    assert [c["chunk_id"] for c in top] == ["d1:0001", "d1:0000", "d2:0000"]
    assert [c["score"] for c in top] == [pytest.approx(0.05), pytest.approx(0.01), pytest.approx(0.09)]


def test_rerank_multi_product_per_product_round_robin(monkeypatch):
    monkeypatch.setattr(settings, "RERANK_TOP_N", 5)
    pa = "易方达纯债债券型证券投资基金"
    pb = "易方达增强回报债券型证券投资基金"
    candidates = [
        _cand("a:0000", product=pa, rrf=0.03),
        _cand("a:0001", product=pa, rrf=0.02),
        _cand("a:0002", product=pa, rrf=0.01),
        _cand("b:0000", product=pb, rrf=0.03),
        _cand("b:0001", product=pb, rrf=0.02),
    ]

    def fn(**kw):
        q = kw["query"]
        docs = kw["documents"]
        if q.startswith(pa):
            # pool passed for pa is [a:0000, a:0001, a:0002]
            order = [(0, 0.65), (1, 0.55), (2, 0.50)]
        else:
            # pool passed for pb is [b:0000, b:0001]
            order = [(1, 0.70), (0, 0.60)]
        return [{"index": i, "relevance_score": s} for i, s in order if i < len(docs)][: kw["top_n"]]

    fake = _FakeRerank(fn)
    monkeypatch.setattr(d_rerank, "rerank", fake)
    top, degraded = d_rerank.rerank_candidates(
        "易方达纯债债券A和易方达增强回报债券A的管理费与风险等级有什么区别？",
        candidates,
        matched_products=[pa, pb],
        aspect_keywords=["管理费", "风险等级"],
    )
    assert degraded is False
    assert len(fake.calls) == 2
    queries = [c["query"] for c in fake.calls]
    assert f"{pa} 管理费 风险等级" in queries
    assert f"{pb} 管理费 风险等级" in queries
    # per-pool A = [a:0000 0.65, a:0001 0.55, a:0002 0.50], B = [b:0001 0.70, b:0000 0.60]
    # round-robin starting with the higher-scoring pool: B1, A1, B2, A2, A3
    assert [c["chunk_id"] for c in top] == ["b:0001", "a:0000", "b:0000", "a:0001", "a:0002"]
    assert sum(1 for c in top if c["product_name"] == pa) == 3
    assert sum(1 for c in top if c["product_name"] == pb) == 2
    assert all(c["score"] is not None for c in top)


def test_rerank_multi_product_failure_degrades(monkeypatch):
    monkeypatch.setattr(settings, "RERANK_TOP_N", 3)
    pa, pb = "产品甲基金", "产品乙基金"
    candidates = [_cand("a:0000", product=pa, rrf=0.01), _cand("b:0000", product=pb, rrf=0.05)]
    fake = _FakeRerank(lambda **kw: (_ for _ in ()).throw(RuntimeError("timeout")))
    monkeypatch.setattr(d_rerank, "rerank", fake)
    top, degraded = d_rerank.rerank_candidates("对比", candidates, matched_products=[pa, pb], aspect_keywords=[])
    assert degraded is True
    assert [c["chunk_id"] for c in top] == ["b:0000", "a:0000"]
    assert top[0]["score"] == pytest.approx(0.05)


# ------------------------------------------------- judge prompt metadata
def test_judge_prompt_includes_chunk_metadata_and_rule():
    chunk = {
        "source": "kb",
        "chunk_id": "x:0000",
        "text": "本基金的投资范围包括…",
        "section_path": "§1 重要提示",
        "filename": "易方达安心回报债券A-基金产品资料概要更新-20261130.pdf",
        "product_name": "易方达安心回报债券型证券投资基金",
        "product_type": "固收类",
        "risk_level": "R3",
    }
    user = build_judge_user("风险等级和投资范围是什么？", [chunk])
    assert (
        "[1] 章节：§1 重要提示｜来源：易方达安心回报债券A-基金产品资料概要更新-20261130.pdf"
        "｜产品：易方达安心回报债券型证券投资基金｜类型：固收类｜风险等级：R3"
    ) in user
    assert "风险等级" in JUDGE_SYSTEM_PROMPT and "元数据" in JUDGE_SYSTEM_PROMPT
