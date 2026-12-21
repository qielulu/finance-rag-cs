"""Offline tests for events.py: meta / stage / delta emission helpers (contract v1.4)."""

from __future__ import annotations

import langgraph.config as lg_config

from processor.query_processor import events

CONTRACT_STAGES = {
    "retrieving": "正在检索知识库…",
    "reranking": "正在重排相关资料…",
    "generating": "大模型生成中…",
}


def test_stage_messages_are_contract_literals():
    assert events.STAGE_MESSAGES == CONTRACT_STAGES
    for message in CONTRACT_STAGES.values():
        assert message.endswith("\u2026")  # single-char ellipsis per contracts/api.md


def test_emit_stage_outside_runnable_context_is_noop():
    # No LangGraph run context in a plain unit test → silent False, no exception.
    assert events.emit_stage("retrieving") is False
    assert events.emit_stage("unknown") is False
    assert events.emit_event({"type": "stage"}) is False


def test_emit_stage_writes_contract_event(monkeypatch):
    captured: list[dict] = []
    monkeypatch.setattr(lg_config, "get_stream_writer", lambda: captured.append)
    assert events.emit_stage("retrieving") is True
    assert events.emit_stage("reranking") is True
    assert events.emit_stage("generating") is True
    assert captured == [
        {"type": "stage", "stage": "retrieving", "message": "正在检索知识库…"},
        {"type": "stage", "stage": "reranking", "message": "正在重排相关资料…"},
        {"type": "stage", "stage": "generating", "message": "大模型生成中…"},
    ]


def test_emit_stage_rejects_unknown_stage_or_empty_message(monkeypatch):
    captured: list[dict] = []
    monkeypatch.setattr(lg_config, "get_stream_writer", lambda: captured.append)
    assert events.emit_stage("unknown") is False
    assert events.emit_stage("retrieving", message="") is False
    assert events.emit_stage("retrieving", message=None) is True
    assert captured == [
        {"type": "stage", "stage": "retrieving", "message": "正在检索知识库…"},
    ]


def test_emit_stage_swallows_writer_errors(monkeypatch):
    def broken_writer(event):
        raise RuntimeError("writer broken")

    monkeypatch.setattr(lg_config, "get_stream_writer", lambda: broken_writer)
    assert events.emit_stage("retrieving") is False  # never raises


def test_emit_stage_swallows_get_writer_errors(monkeypatch):
    def broken_get_writer():
        raise RuntimeError("no writer")

    monkeypatch.setattr(lg_config, "get_stream_writer", broken_get_writer)
    assert events.emit_stage("reranking") is False


def test_emit_meta_and_delta_unchanged(monkeypatch):
    captured: list[dict] = []
    monkeypatch.setattr(lg_config, "get_stream_writer", lambda: captured.append)
    assert events.emit_meta(intent="product_qa", rewritten_query="q", refused=False) is True
    assert events.emit_delta("你好") is True
    assert events.emit_delta("") is False
    assert captured == [
        {"type": "meta", "intent": "product_qa", "rewritten_query": "q", "refused": False},
        {"type": "delta", "text": "你好"},
    ]
