"""Offline tests for O4: first-turn (no history) intent LLM ∥ query embedding.

The real LangGraph pipeline runs; only external boundaries are mocked. The
question used for "exactly one embedding call" assertions avoids RW-005
expansion keywords so only the primary query embedding is issued.
"""

from __future__ import annotations

import threading

from processor.query_processor.nodes import a_intent, c_retrieve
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

QUESTION = "天弘余额宝货币市场基金怎么样？"  # no precheck keyword, no expansion keyword


def _chunk_doc(chunk_id: str = "d1:0000") -> dict:
    return doc_from_chunk(
        {
            "chunk_id": chunk_id,
            "doc_id": chunk_id.split(":")[0],
            "text": "本基金为货币市场基金，主要投资于货币市场工具。",
            "filename": "天弘余额宝货币市场基金-基金产品资料概要.pdf",
            "title": "天弘余额宝货币市场基金基金产品资料概要",
            "product_name": "天弘余额宝货币市场基金",
            "product_type": "现金管理类",
            "risk_level": "R1",
            "section_path": "产品概况",
        }
    )


def test_o4_no_history_embedding_overlaps_intent_and_is_reused(env, monkeypatch):
    order: list[str] = []
    order_lock = threading.Lock()
    embed_calls: list[str] = []
    embed_done = threading.Event()

    def fake_intent(**kwargs):
        with order_lock:
            order.append("intent_start")
        # The intent LLM is still in flight until the query embedding has run.
        embed_done.wait(2.0)
        with order_lock:
            order.append("intent_end")
        return {"intent": "product_qa", "reason": "产品咨询"}

    def fake_embed(query):
        with order_lock:
            order.append("embed")
        embed_calls.append(query)
        embed_done.set()
        return DENSE, SPARSE

    monkeypatch.setattr(a_intent, "chat_json", fake_intent)
    monkeypatch.setattr(c_retrieve, "embed_query", fake_embed)

    events = list(stream_answer(QUESTION))
    result = events[-1]["result"]

    # Concurrency evidence: embedding ran between intent start and intent end.
    assert order == ["intent_start", "embed", "intent_end"]
    # Prefetch reused by c_retrieve → exactly one embedding call for the question.
    assert embed_calls == [QUESTION]

    # Behavior unchanged: answer / citations / stages.
    assert result.refused is False
    assert result.answer_source == "kb"
    assert result.citations and result.rewritten_query == QUESTION
    types = [e["type"] for e in events]
    assert types[0] == "meta" and types[-1] == "done"
    stages = [e["stage"] for e in events if e["type"] == "stage"]
    assert stages == ["retrieving", "reranking", "generating"]


def test_o4_with_history_no_prefetch_and_rewritten_query_embedded_once(env):
    env.intent_response = {"intent": "product_qa", "reason": "追问"}
    env.rewrite_response = "天弘余额宝货币市场基金的介绍"  # no expansion keyword
    history = [
        {"role": "user", "content": "你好"},
        {"role": "assistant", "content": "你好，请问想了解哪只产品？"},
    ]

    events = list(stream_answer("它怎么样？", history=history))
    result = events[-1]["result"]

    assert result.refused is False and result.answer_source == "kb"
    assert result.rewritten_query == env.rewrite_response
    assert len(env.rewrite_calls) == 1
    assert env.embed_calls == [env.rewrite_response]
    assert "它怎么样？" not in env.embed_calls


def test_o4_retrieve_ignores_prefetch_when_rewritten_query_differs(monkeypatch):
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

    def fake_get_collection(name):
        return documents if name == "documents" else chunks

    monkeypatch.setattr(c_retrieve, "embed_query", fake_embed)
    monkeypatch.setattr(c_retrieve, "get_milvus_client", lambda: milvus)
    monkeypatch.setattr(c_retrieve, "get_collection", fake_get_collection)

    state = {
        "question": QUESTION,
        "rewritten_query": "天弘余额宝货币市场基金",
        "embed_prefetch": {
            "query": QUESTION,
            "dense": [9.9, 9.9],
            "sparse": {9: 9.9},
        },
        "filters": {},
        "warnings": [],
    }
    update = c_retrieve.run(state)

    # Mismatch → prefetch ignored, normal embedding for the rewritten query.
    assert calls == ["天弘余额宝货币市场基金"]
    assert update["candidates"]
    assert update["recall_count"] == 1


def test_o4_prefetch_failure_falls_back_to_normal_embedding(env, monkeypatch):
    attempts: list[str] = []
    first_attempt = threading.Event()

    def fake_embed(query):
        attempts.append(query)
        if len(attempts) == 1:
            first_attempt.set()
            raise RuntimeError("cuda oom")
        return DENSE, SPARSE

    def slow_intent(**kwargs):
        first_attempt.wait(2.0)
        return {"intent": "product_qa", "reason": "产品咨询"}

    monkeypatch.setattr(c_retrieve, "embed_query", fake_embed)
    monkeypatch.setattr(a_intent, "chat_json", slow_intent)

    events = list(stream_answer(QUESTION))
    result = events[-1]["result"]

    assert attempts == [QUESTION, QUESTION]  # failed prefetch + c_retrieve fallback
    assert result.refused is False
    assert result.answer_source == "kb"
    assert result.citations
    assert "EMBEDDING_UNAVAILABLE" not in result.answer


def test_o4_keyword_routes_do_not_start_intent_or_embedding(env):
    refusal = list(stream_answer("推荐一只基金"))
    assert refusal[-1]["result"].refused is True
    assert env.intent_calls == [] and env.embed_calls == []

    weather = list(stream_answer("宝安区明天天气怎么样？"))
    w_result = weather[-1]["result"]
    assert w_result.intent == "weather" and w_result.answer_source == "weather"
    assert env.intent_calls == [] and env.embed_calls == []


def test_o4_llm_general_route_does_not_embed_kb_query(env):
    env.intent_response = {"intent": "general_qa", "reason": "科普"}
    env.stream_pieces = ["量子纠缠是一种量子力学现象。"]

    result = answer_question("量子纠缠是什么？")

    assert result.intent == "general_qa" and result.answer_source == "general"
    assert env.intent_calls  # LLM classified (fast mock → no speculative prefetch)
    assert env.embed_calls == []
    assert env.milvus.search_calls == [] and env.judge_calls == []
