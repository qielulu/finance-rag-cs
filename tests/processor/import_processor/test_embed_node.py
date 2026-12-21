"""Offline tests for nodes.e_embed (mocked embedding_utils.embed_documents)."""

from __future__ import annotations

import math

import pytest

from processor.import_processor.errors import EMBEDDING_FAILED, ImportPipelineError
from processor.import_processor.nodes import e_embed


def make_state(n=5):
    chunks = [{"_id": f"d:{i:04d}", "text": f"文本{i}"} for i in range(n)]
    return {"doc_id": "d", "chunks": chunks, "warnings": []}


def fake_vec(seed=0):
    v = [0.0] * 1024
    v[seed % 1024] = 1.0
    return v


def test_embed_batches_and_progress(monkeypatch):
    monkeypatch.setattr(e_embed.settings, "BGE_BATCH_SIZE", 2)
    monkeypatch.setattr(e_embed.settings, "EMBEDDING_DIM", 1024)
    batches = []

    def fake_embed(texts):
        batches.append(list(texts))
        return {
            "dense": [fake_vec(i) for i in range(len(texts))],
            "sparse": [{i + 1: 0.5} for i in range(len(texts))],
        }

    monkeypatch.setattr(e_embed.embedding_utils, "embed_documents", fake_embed)
    events = []
    state = make_state(5)
    out = e_embed.embed_node(state, lambda s, p, m: events.append((s, p, m)))
    assert batches == [["文本0", "文本1"], ["文本2", "文本3"], ["文本4"]]
    assert len(out["dense_vectors"]) == 5 and len(out["sparse_vectors"]) == 5
    assert all(len(v) == 1024 for v in out["dense_vectors"])
    assert events == [
        ("embedding", 55, "正在生成向量（0/3 批）"),
        ("embedding", 65, "正在生成向量（1/3 批）"),
        ("embedding", 75, "正在生成向量（2/3 批）"),
        ("embedding", 85, "正在生成向量（3/3 批）"),
    ]
    assert out["warnings"] == []


def test_embed_single_batch_progress_matches_formula(monkeypatch):
    monkeypatch.setattr(e_embed.settings, "BGE_BATCH_SIZE", 16)
    monkeypatch.setattr(
        e_embed.embedding_utils,
        "embed_documents",
        lambda texts: {"dense": [fake_vec() for _ in texts], "sparse": [{1: 1.0} for _ in texts]},
    )
    events = []
    e_embed.embed_node(make_state(3), lambda s, p, m: events.append((p, m)))
    assert events == [(55, "正在生成向量（0/1 批）"), (85, "正在生成向量（1/1 批）")]


def test_embed_wrong_dimension_raises_embedding_failed(monkeypatch):
    monkeypatch.setattr(e_embed.settings, "EMBEDDING_DIM", 1024)
    monkeypatch.setattr(
        e_embed.embedding_utils,
        "embed_documents",
        lambda texts: {"dense": [[0.1] * 512 for _ in texts], "sparse": [{1: 1.0} for _ in texts]},
    )
    with pytest.raises(ImportPipelineError) as ei:
        e_embed.embed_node(make_state(2))
    assert ei.value.code == EMBEDDING_FAILED


def test_embed_non_finite_raises_embedding_failed(monkeypatch):
    monkeypatch.setattr(e_embed.settings, "EMBEDDING_DIM", 3)
    bad = [0.1, math.nan, 0.2]
    monkeypatch.setattr(
        e_embed.embedding_utils,
        "embed_documents",
        lambda texts: {"dense": [bad for _ in texts], "sparse": [{1: 1.0} for _ in texts]},
    )
    with pytest.raises(ImportPipelineError) as ei:
        e_embed.embed_node(make_state(1))
    assert ei.value.code == EMBEDDING_FAILED
    assert "有限" in ei.value.message


def test_embed_count_mismatch_raises_embedding_failed(monkeypatch):
    monkeypatch.setattr(e_embed.settings, "EMBEDDING_DIM", 4)
    monkeypatch.setattr(
        e_embed.embedding_utils,
        "embed_documents",
        lambda texts: {"dense": [[0.0] * 4], "sparse": [{1: 1.0} for _ in texts]},
    )
    with pytest.raises(ImportPipelineError) as ei:
        e_embed.embed_node(make_state(2))
    assert ei.value.code == EMBEDDING_FAILED


def test_embed_exception_raises_actionable_embedding_failed(monkeypatch):
    def boom(texts):
        raise RuntimeError("CUDA out of memory")

    monkeypatch.setattr(e_embed.embedding_utils, "embed_documents", boom)
    with pytest.raises(ImportPipelineError) as ei:
        e_embed.embed_node(make_state(2))
    assert ei.value.code == EMBEDDING_FAILED
    assert "BGE_BATCH_SIZE" in ei.value.message and "cpu" in ei.value.message
    assert "CUDA out of memory" in ei.value.message


def test_embed_empty_sparse_filled_with_warning(monkeypatch):
    monkeypatch.setattr(e_embed.settings, "EMBEDDING_DIM", 4)
    monkeypatch.setattr(
        e_embed.embedding_utils,
        "embed_documents",
        lambda texts: {"dense": [[0.0] * 4 for _ in texts], "sparse": [{} for _ in texts]},
    )
    state = make_state(2)
    out = e_embed.embed_node(state)
    assert all(v == {0: 1e-6} for v in out["sparse_vectors"])
    assert any("sparse" in w and "1e-6" in w for w in out["warnings"])


def test_embed_sparse_key_types_normalized(monkeypatch):
    monkeypatch.setattr(e_embed.settings, "EMBEDDING_DIM", 4)
    monkeypatch.setattr(
        e_embed.embedding_utils,
        "embed_documents",
        lambda texts: {"dense": [[0.0] * 4 for _ in texts], "sparse": [{"5": 0.25} for _ in texts]},
    )
    out = e_embed.embed_node(make_state(1))
    assert out["sparse_vectors"] == [{5: 0.25}]
    assert all(isinstance(k, int) and isinstance(v, float) for k, v in out["sparse_vectors"][0].items())


def test_embed_progress_callback_exception_is_swallowed(monkeypatch):
    monkeypatch.setattr(e_embed.settings, "EMBEDDING_DIM", 4)
    monkeypatch.setattr(
        e_embed.embedding_utils,
        "embed_documents",
        lambda texts: {"dense": [[0.0] * 4 for _ in texts], "sparse": [{1: 1.0} for _ in texts]},
    )

    def bad_cb(*a):
        raise RuntimeError("cb")

    out = e_embed.embed_node(make_state(1), bad_cb)
    assert len(out["dense_vectors"]) == 1
