"""Offline tests for node d_rerank (normal path + RRF fallback)."""

from __future__ import annotations

import pytest

from processor.query_processor.nodes import d_rerank


class _Rerank:
    def __init__(self, result=None, exc=None):
        self.result = result
        self.exc = exc
        self.calls: list[dict] = []

    def __call__(self, **kwargs):
        self.calls.append(kwargs)
        if self.exc is not None:
            raise self.exc
        return self.result


def _candidates(make_chunk):
    return [
        make_chunk("d1:0000", text="管理费0.30%", rrf_score=0.010),
        make_chunk("d1:0001", text="托管费0.07%", rrf_score=0.050),
        make_chunk("d1:0002", text="投资范围", rrf_score=0.030),
        make_chunk("d1:0003", text="申购费", rrf_score=0.040),
        make_chunk("d1:0004", text="赎回费", rrf_score=0.020),
        make_chunk("d1:0005", text="风险等级", rrf_score=0.005),
    ]


def test_rerank_normal_maps_scores_and_top5(monkeypatch, make_chunk):
    fake = _Rerank(
        [
            {"index": 1, "relevance_score": 0.95},
            {"index": 3, "relevance_score": 0.80},
            {"index": 4, "relevance_score": 0.70},
            {"index": 2, "relevance_score": 0.60},
            {"index": 0, "relevance_score": 0.50},
        ]
    )
    monkeypatch.setattr(d_rerank, "rerank", fake)
    candidates = _candidates(make_chunk)
    top, degraded = d_rerank.rerank_candidates("天弘余额宝的费率", candidates)
    assert degraded is False
    assert [c["chunk_id"] for c in top] == ["d1:0001", "d1:0003", "d1:0004", "d1:0002", "d1:0000"]
    assert [c["score"] for c in top] == [0.95, 0.80, 0.70, 0.60, 0.50]
    call = fake.calls[0]
    assert call["query"] == "天弘余额宝的费率"
    assert call["top_n"] == 5
    assert call["instruct"] == "针对给定的查询，检索能够解答该查询的相关段落"
    assert len(call["documents"]) == 6


def test_rerank_truncates_documents_to_2000_chars(monkeypatch, make_chunk):
    fake = _Rerank([{"index": 0, "relevance_score": 0.9}])
    monkeypatch.setattr(d_rerank, "rerank", fake)
    long_chunk = make_chunk("d1:0000", text="字" * 2500)
    d_rerank.rerank_candidates("q", [long_chunk])
    docs = fake.calls[0]["documents"]
    assert len(docs[0]) == 2000


def test_rerank_error_degrades_to_rrf_top5(monkeypatch, make_chunk):
    monkeypatch.setattr(d_rerank, "rerank", _Rerank(exc=RuntimeError("dashscope 500")))
    candidates = _candidates(make_chunk)
    top, degraded = d_rerank.rerank_candidates("q", candidates)
    assert degraded is True
    assert [c["chunk_id"] for c in top] == ["d1:0001", "d1:0003", "d1:0002", "d1:0004", "d1:0000"]
    assert [c["score"] for c in top] == [0.050, 0.040, 0.030, 0.020, 0.010]
    assert all(c["rerank_score"] is None for c in top)
    assert len(top) == 5


def test_rerank_empty_result_degrades(monkeypatch, make_chunk):
    monkeypatch.setattr(d_rerank, "rerank", _Rerank([]))
    top, degraded = d_rerank.rerank_candidates("q", _candidates(make_chunk))
    assert degraded is True and len(top) == 5


def test_rerank_invalid_index_degrades(monkeypatch, make_chunk):
    monkeypatch.setattr(d_rerank, "rerank", _Rerank([{"index": 99, "relevance_score": 0.9}]))
    top, degraded = d_rerank.rerank_candidates("q", _candidates(make_chunk))
    assert degraded is True and len(top) == 5


def test_rerank_fewer_than_top_n_candidates(monkeypatch, make_chunk):
    fake = _Rerank([{"index": 1, "relevance_score": 0.9}, {"index": 0, "relevance_score": 0.4}])
    monkeypatch.setattr(d_rerank, "rerank", fake)
    top, degraded = d_rerank.rerank_candidates("q", [make_chunk("a:0"), make_chunk("a:1")])
    assert degraded is False
    assert fake.calls[0]["top_n"] == 2
    assert len(top) == 2


def test_run_sets_warning_when_degraded(monkeypatch, make_chunk):
    monkeypatch.setattr(d_rerank, "rerank", _Rerank(exc=RuntimeError("down")))
    update = d_rerank.run(
        {"rewritten_query": "q", "candidates": _candidates(make_chunk), "warnings": ["x"]}
    )
    assert update["rerank_degraded"] is True
    assert update["warnings"] == ["x", "rerank_degraded"]
    assert len(update["top_chunks"]) == 5
    assert "refused" not in update


def test_run_empty_candidates_no_evidence():
    update = d_rerank.run({"rewritten_query": "q", "candidates": [], "warnings": []})
    assert update["refused"] is True
    assert update["refusal_type"] == "no_evidence"
    assert update["top_chunks"] == []
