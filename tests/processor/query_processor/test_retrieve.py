"""Offline tests for node c_retrieve (embedding + Milvus hybrid + Mongo fetch) with mocks."""

from __future__ import annotations

import pytest

from processor.query_processor.errors import (
    EMBEDDING_UNAVAILABLE,
    MILVUS_UNAVAILABLE,
    RetrievalPipelineError,
)
from processor.query_processor.nodes import c_retrieve as r
from .helpers import DISCLAIMER, NO_EVIDENCE

from .helpers import DENSE, SPARSE, FakeChunks, FakeDocuments, FakeMilvus, doc_from_chunk, hit as _hit


def _doc(chunk_id, text, **extra):
    doc = doc_from_chunk(
        {
            "chunk_id": chunk_id,
            "doc_id": chunk_id.split(":")[0],
            "text": text,
            "filename": "天弘余额宝货币市场基金-基金产品资料概要.pdf",
            "title": "天弘余额宝货币市场基金基金产品资料概要",
            "product_name": "天弘余额宝货币市场基金",
            "product_type": "现金管理类",
            "risk_level": "R1",
            "section_path": "基金费用 > 管理费",
        }
    )
    doc.update(extra)
    return doc


def _patch(monkeypatch, milvus, documents=None, chunks=None, embed=((DENSE, SPARSE), None)):
    calls = {"embed": []}

    def fake_embed(query):
        calls["embed"].append(query)
        if embed[1] is not None:
            raise embed[1]
        return embed[0]

    documents = documents if documents is not None else FakeDocuments(["天弘余额宝货币市场基金"])
    chunks = chunks if chunks is not None else FakeChunks()

    def fake_get_collection(name):
        assert name in ("documents", "chunks")
        return documents if name == "documents" else chunks

    monkeypatch.setattr(r, "embed_query", fake_embed)
    monkeypatch.setattr(r, "get_milvus_client", lambda: milvus)
    monkeypatch.setattr(r, "get_collection", fake_get_collection)
    return calls, documents, chunks


def test_hybrid_search_requests_and_candidate_join(monkeypatch):
    hits = [
        [_hit("d1:0001", 0.031, doc_id="d1"), _hit("d1:0000", 0.029), _hit("d1:0001", 0.02)]
    ]
    milvus = FakeMilvus(hits=hits)
    chunks = FakeChunks(
        [
            _doc("d1:0000", "管理费0.30%"),
            _doc("d1:0001", "托管费0.07%", section_path="基金费用 > 托管费"),
            _doc("d1:9999", "未被召回的块"),
        ]
    )
    documents = FakeDocuments(
        docs=[
            {
                "_id": "d1",
                "product_name": "天弘余额宝货币市场基金",
                "filename": "天弘余额宝货币市场基金-基金产品资料概要.pdf",
            },
            {
                "_id": "d2",
                "product_name": "易方达纯债债券型证券投资基金",
                "filename": "易方达纯债债券A-基金产品资料概要更新.pdf",
            },
        ]
    )
    calls, _, _ = _patch(monkeypatch, milvus, documents, chunks)

    state = {
        "question": "天弘余额宝货币市场基金的管理费是多少？",
        "rewritten_query": "天弘余额宝货币市场基金的管理费是多少？",
        "filters": {"product_type": "现金管理类"},
        "warnings": [],
    }
    update = r.run(state)

    # --- embedding: primary query + deterministic fee-section expansion query (RW-005)
    assert calls["embed"][0] == "天弘余额宝货币市场基金的管理费是多少？"
    assert calls["embed"][1] == "天弘余额宝货币市场基金 基金运作相关费用 管理费 托管费 年费率"
    assert len(calls["embed"]) == 2

    # --- documents.distinct (+ find for aliases/filenames) read-only queries
    assert documents.distinct_calls == [("product_name", {"status": "completed"})]
    assert len(documents.find_calls) == 1

    # --- milvus request shape: primary filtered search + expansion search (same filter)
    assert milvus.has_calls == ["fin_chunks_v1"]
    assert len(milvus.search_calls) == 2
    call = milvus.search_calls[0]
    assert milvus.search_calls[1]["reqs"][0].expr == call["reqs"][0].expr
    assert call["collection_name"] == "fin_chunks_v1"
    assert call["limit"] == 30
    assert call["output_fields"] == [
        "chunk_id",
        "doc_id",
        "product_name",
        "product_type",
        "risk_level",
    ]
    assert call["ranker"].dict() == {"strategy": "rrf", "params": {"k": 60}}
    dense_req, sparse_req = call["reqs"]
    assert dense_req.anns_field == "dense_vector"
    sparse_req_field = sparse_req.anns_field
    assert sparse_req_field == "sparse_vector"
    assert dense_req.data == [DENSE]
    assert sparse_req.data == [SPARSE]
    assert dense_req.param == {"metric_type": "COSINE"}
    assert sparse_req.param == {"metric_type": "IP"}
    assert dense_req.limit == 30 and sparse_req.limit == 30
    expected_expr = 'product_type == "现金管理类" and product_name == "天弘余额宝货币市场基金"'
    assert dense_req.expr == expected_expr
    assert sparse_req.expr == expected_expr

    # --- filter result
    assert update["filter_expr"] == expected_expr
    assert update["recall_count"] == 2  # duplicate chunk_id dropped during parsing

    # --- candidates joined with mongo, hit order kept, duplicate dropped, missing doc skipped
    assert [c["chunk_id"] for c in update["candidates"]] == ["d1:0001", "d1:0000"]
    first, second = update["candidates"]
    assert first["rrf_score"] == pytest.approx(0.031)
    assert first["text"] == "托管费0.07%"
    assert first["section_path"] == "基金费用 > 托管费"
    assert first["doc_id"] == "d1"
    assert first["filename"].startswith("天弘余额宝")
    assert first["title"]
    assert first["product_name"] == "天弘余额宝货币市场基金"
    assert first["product_type"] == "现金管理类"
    assert first["risk_level"] == "R1"
    assert second["rrf_score"] == pytest.approx(0.029)
    assert chunks.find_calls == [{"_id": {"$in": ["d1:0001", "d1:0000"]}}]


def test_missing_collection_treated_as_zero_recall_no_evidence(monkeypatch):
    milvus = FakeMilvus(has=False)
    _patch(monkeypatch, milvus)
    update = r.run({"question": "q", "rewritten_query": "q", "filters": {}, "warnings": []})
    assert milvus.search_calls == []
    assert update["refused"] is True
    assert update["refusal_type"] == "no_evidence"
    assert update["candidates"] == []
    assert update["top_chunks"] == []
    assert update["citations"] == []
    assert update["model"] == "rule"
    assert update["intent"] == "product_qa"
    assert update["answer"] == f"{NO_EVIDENCE}\n\n> {DISCLAIMER}"


def test_zero_recall_no_evidence(monkeypatch):
    milvus = FakeMilvus(hits=[[]])
    _patch(monkeypatch, milvus)
    update = r.run({"question": "q", "rewritten_query": "q", "filters": {}, "warnings": []})
    assert len(milvus.search_calls) == 1
    assert update["refused"] is True and update["refusal_type"] == "no_evidence"


def test_all_chunks_missing_in_mongo_no_evidence(monkeypatch):
    milvus = FakeMilvus(hits=[[_hit("d1:0000")]])
    _patch(monkeypatch, milvus, chunks=FakeChunks([_doc("other:0000", "x")]))
    update = r.run({"question": "q", "rewritten_query": "q", "filters": {}, "warnings": []})
    assert update["refused"] is True
    assert update["refusal_type"] == "no_evidence"
    assert update["candidates"] == []


def test_milvus_connection_error_raises_unavailable(monkeypatch):
    milvus = FakeMilvus(has_exc=ConnectionError("refused"))
    _patch(monkeypatch, milvus)
    with pytest.raises(RetrievalPipelineError) as exc_info:
        r.run({"question": "q", "rewritten_query": "q", "filters": {}, "warnings": []})
    assert exc_info.value.code == MILVUS_UNAVAILABLE
    assert "Milvus 检索失败" in exc_info.value.message


def test_hybrid_search_error_raises_unavailable(monkeypatch):
    milvus = FakeMilvus(search_exc=RuntimeError("grpc timeout"))
    _patch(monkeypatch, milvus)
    with pytest.raises(RetrievalPipelineError) as exc_info:
        r.run({"question": "q", "rewritten_query": "q", "filters": {}, "warnings": []})
    assert exc_info.value.code == MILVUS_UNAVAILABLE


def test_embedding_error_raises_embedding_unavailable(monkeypatch):
    milvus = FakeMilvus()
    _patch(monkeypatch, milvus, embed=(None, RuntimeError("CUDA OOM")))
    with pytest.raises(RetrievalPipelineError) as exc_info:
        r.run({"question": "q", "rewritten_query": "q", "filters": {}, "warnings": []})
    assert exc_info.value.code == EMBEDDING_UNAVAILABLE
    assert exc_info.value.message.startswith("向量编码失败：")
    assert milvus.search_calls == []


def test_mongo_chunks_error_raises_milvus_unavailable(monkeypatch):
    milvus = FakeMilvus(hits=[[_hit("d1:0000")]])
    _patch(monkeypatch, milvus, chunks=FakeChunks(exc=RuntimeError("mongo down")))
    with pytest.raises(RetrievalPipelineError) as exc_info:
        r.run({"question": "q", "rewritten_query": "q", "filters": {}, "warnings": []})
    assert exc_info.value.code == MILVUS_UNAVAILABLE
    assert exc_info.value.message.startswith("读取分块数据失败：")


def test_distinct_failure_skips_auto_product_filter_without_failing(monkeypatch):
    milvus = FakeMilvus(hits=[[]])
    documents = FakeDocuments(exc=RuntimeError("mongo down"))
    _patch(monkeypatch, milvus, documents=documents)
    update = r.run(
        {
            "question": "天弘余额宝货币市场基金的管理费",
            "rewritten_query": "天弘余额宝货币市场基金的管理费",
            "filters": {"risk_level": "R1"},
            "warnings": [],
        }
    )
    assert update["filter_expr"] == 'risk_level == "R1"'
    reqs = milvus.search_calls[0]["reqs"]
    assert reqs[0].expr == 'risk_level == "R1"'


def test_no_filters_means_expr_none(monkeypatch):
    milvus = FakeMilvus(hits=[[]])
    _patch(monkeypatch, milvus, documents=FakeDocuments(["天弘余额宝货币市场基金"]))
    update = r.run({"question": "管理费是多少", "rewritten_query": "管理费是多少", "filters": {}, "warnings": []})
    assert update["filter_expr"] is None
    assert milvus.search_calls[0]["reqs"][0].expr is None


def test_parse_hybrid_results_handles_object_hits_and_score_key():
    class Hit:
        id = "d1:0000"
        distance = 0.05
        entity = {"chunk_id": "d1:0000", "doc_id": "d1"}

    parsed = r.parse_hybrid_results([[Hit(), {"id": "d1:0001", "score": 0.02, "entity": {}}]])
    assert [p["chunk_id"] for p in parsed] == ["d1:0000", "d1:0001"]
    assert parsed[0]["rrf_score"] == pytest.approx(0.05)
    assert parsed[1]["rrf_score"] == pytest.approx(0.02)
    assert r.parse_hybrid_results(None) == []
    assert r.parse_hybrid_results([]) == []
