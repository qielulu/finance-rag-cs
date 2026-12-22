"""Offline tests for normalized-embedding / forced-rewrite overlap."""

from __future__ import annotations

import threading

from processor.query_processor.nodes import b_rewrite, c_retrieve
from processor.query_processor.service import answer_question, stream_answer
from .helpers import (
    DENSE,
    SPARSE,
    FakeChunks,
    FakeDocuments,
    FakeMilvus,
    doc_from_chunk,
    hit,
)

QUESTION = "天弘余额宝货币市场基金怎么样？"


def _decision(normalized=QUESTION, intent="product_qa"):
    return {
        "intent": intent,
        "normalized_question": normalized,
        "slots": {},
        "emotion": "neutral",
        "confidence": 0.9,
        "normalization_reason": "none",
        "reason": "test",
    }


def _chunk_doc(chunk_id="d1:0000"):
    return doc_from_chunk(
        {
            "chunk_id": chunk_id,
            "doc_id": "d1",
            "text": "本基金为货币市场基金，主要投资于货币市场工具。",
            "filename": "天弘余额宝货币市场基金-基金产品资料概要.pdf",
            "title": "天弘余额宝货币市场基金基金产品资料概要",
            "product_name": "天弘余额宝货币市场基金",
            "product_type": "现金管理类",
            "risk_level": "R1",
            "section_path": "产品概况",
        }
    )


def test_slow_rewrite_overlaps_normalized_embedding_and_exact_text_is_reused(env, monkeypatch):
    order: list[str] = []
    lock = threading.Lock()
    embed_done = threading.Event()
    embedded: list[str] = []

    def slow_rewrite(messages, **kwargs):
        with lock:
            order.append("rewrite_start")
        assert embed_done.wait(2.0)
        with lock:
            order.append("rewrite_end")
        return QUESTION

    def fake_embed(query):
        with lock:
            order.append("embed")
        embedded.append(query)
        embed_done.set()
        return DENSE, SPARSE

    env.intent_response = _decision()
    monkeypatch.setattr(b_rewrite, "chat", slow_rewrite)
    monkeypatch.setattr(c_retrieve, "embed_query", fake_embed)

    result = answer_question(QUESTION)
    assert order == ["rewrite_start", "embed", "rewrite_end"]
    assert embedded == [QUESTION]
    assert result.rewritten_query == QUESTION
    assert result.answer_source == "kb" and result.citations


def test_changed_rewrite_discards_normalized_prefetch_and_reencodes(env, monkeypatch):
    rewritten = "天弘余额宝货币市场基金介绍"
    embed_done = threading.Event()
    embedded: list[str] = []

    def slow_rewrite(messages, **kwargs):
        embed_done.wait(2.0)
        return rewritten

    def fake_embed(query):
        embedded.append(query)
        embed_done.set()
        return DENSE, SPARSE

    env.intent_response = _decision()
    monkeypatch.setattr(b_rewrite, "chat", slow_rewrite)
    monkeypatch.setattr(c_retrieve, "embed_query", fake_embed)

    result = answer_question(QUESTION)
    assert embedded == [QUESTION, rewritten]
    assert result.rewritten_query == rewritten
    assert result.answer_source == "kb"


def test_history_keeps_no_prefetch_and_embeds_final_rewrite_once(env):
    rewritten = "天弘余额宝货币市场基金的介绍"
    env.intent_response = _decision(normalized="它怎么样？")
    env.rewrite_response = rewritten
    history = [
        {"role": "user", "content": "你好"},
        {"role": "assistant", "content": "你好，请问想了解哪只产品？"},
    ]

    result = answer_question("它怎么样？", history=history)
    assert result.rewritten_query == rewritten
    assert env.embed_calls == [rewritten]
    assert "它怎么样？" not in env.embed_calls


def test_retrieve_ignores_prefetch_when_final_query_differs(monkeypatch):
    calls: list[str] = []

    def fake_embed(query):
        calls.append(query)
        return DENSE, SPARSE

    milvus = FakeMilvus(hits=[[hit("d1:0000", 0.031)]])
    chunks = FakeChunks([_chunk_doc()])
    documents = FakeDocuments(
        docs=[
            {
                "_id": "d1",
                "product_name": "天弘余额宝货币市场基金",
                "filename": "天弘余额宝货币市场基金-基金产品资料概要.pdf",
            }
        ]
    )

    monkeypatch.setattr(c_retrieve, "embed_query", fake_embed)
    monkeypatch.setattr(c_retrieve, "get_milvus_client", lambda: milvus)
    monkeypatch.setattr(
        c_retrieve,
        "get_collection",
        lambda name: documents if name == "documents" else chunks,
    )
    update = c_retrieve.run(
        {
            "question": QUESTION,
            "rewritten_query": "天弘余额宝货币市场基金",
            "embed_prefetch": {
                "query": QUESTION,
                "dense": [9.9],
                "sparse": {9: 9.9},
            },
            "filters": {},
            "warnings": [],
        }
    )
    assert calls == ["天弘余额宝货币市场基金"]
    assert update["candidates"]


def test_prefetch_failure_falls_back_to_normal_embedding(env, monkeypatch):
    attempts: list[str] = []
    started = threading.Event()

    def slow_rewrite(messages, **kwargs):
        started.wait(2.0)
        return QUESTION

    def fake_embed(query):
        attempts.append(query)
        started.set()
        if len(attempts) == 1:
            raise RuntimeError("cuda oom")
        return DENSE, SPARSE

    env.intent_response = _decision()
    monkeypatch.setattr(b_rewrite, "chat", slow_rewrite)
    monkeypatch.setattr(c_retrieve, "embed_query", fake_embed)
    result = answer_question(QUESTION)
    assert attempts == [QUESTION, QUESTION]
    assert result.refused is False and result.answer_source == "kb"


def test_refusal_skips_intent_rewrite_and_embedding(env):
    refusal = list(stream_answer("推荐一只基金"))
    assert refusal[-1]["result"].refused is True
    assert env.intent_calls == []
    assert env.rewrite_calls == []
    assert env.embed_calls == []


def test_weather_uses_intent_and_rewrite_but_never_embeds(env):
    env.intent_response = _decision(
        normalized="宝安区明天的天气怎么样？",
        intent="weather",
    )
    env.rewrite_response = "宝安区明天的天气怎么样？"
    result = answer_question("宝安区明天天气怎么样？")
    assert result.intent == "weather" and result.answer_source == "weather"
    assert len(env.intent_calls) == 1 and len(env.rewrite_calls) == 1
    assert env.embed_calls == []
    assert result.rewritten_query == "宝安区明天的天气怎么样？"


def test_general_uses_forced_rewrite_without_kb_embedding_or_retrieval(env):
    env.intent_response = _decision(
        normalized="量子纠缠是什么？",
        intent="general_qa",
    )
    env.rewrite_response = "请解释量子纠缠是什么。"
    env.stream_pieces = ["量子纠缠是一种量子力学现象。"]
    result = answer_question("量子纠缠是什么？")
    assert result.intent == "general_qa" and result.answer_source == "general"
    assert result.rewritten_query == "请解释量子纠缠是什么。"
    assert len(env.rewrite_calls) == 1
    assert env.embed_calls == []
    assert env.milvus.search_calls == [] and env.judge_calls == []
    assert "请解释量子纠缠是什么。" in env.stream_calls[-1]["messages"][1]["content"]
