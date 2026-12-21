from __future__ import annotations

import sys
import types
from dataclasses import dataclass

from config.settings import settings
from web.query_server.services import mock_adapter, workflow_adapter


def test_mock_adapter_answer_refusal_and_normal_citation():
    normal = mock_adapter.answer_question("管理费是多少")
    assert normal.refused is False
    assert normal.intent == "product_qa"
    assert normal.trace_id is None
    assert normal.model == "mock"
    assert normal.latency_ms == 350
    assert "[1]" in normal.answer
    assert normal.citations[0].chunk_id == "mock:0000"
    assert normal.citations[0].filename == "示例基金产品资料概要.pdf"
    assert normal.citations[0].section_path == "产品概况 > 费率结构"

    advice = mock_adapter.answer_question("推荐一只稳赚基金")
    assert advice.refused is True
    assert advice.refusal_type == "investment_advice"
    assert advice.citations == []
    guarantee = mock_adapter.answer_question("这个产品保本吗")
    assert guarantee.refusal_type == "return_guarantee"


def test_mock_stream_order_and_chunk_sizes(monkeypatch):
    monkeypatch.setattr(mock_adapter.time, "sleep", lambda _seconds: None)
    events = list(mock_adapter.stream_answer("管理费是多少"))
    assert events[0]["type"] == "meta"
    assert events[-1]["type"] == "done"
    deltas = [event["text"] for event in events if event["type"] == "delta"]
    assert len(deltas) > 1
    assert all(1 <= len(chunk) <= 12 for chunk in deltas)
    assert "".join(deltas) == events[-1]["result"].answer
    assert events[-1]["result"].citations[0].chunk_id == "mock:0000"


def test_real_adapter_converts_objects_without_type_dependencies(monkeypatch):
    @dataclass
    class Citation:
        index: int
        chunk_id: str
        doc_id: str
        filename: str
        title: str
        product_name: str
        product_type: str
        risk_level: str
        section_path: str
        snippet: str
        score: float

    @dataclass
    class Answer:
        answer: str
        refused: bool
        refusal_type: str | None
        citations: list[Citation]
        rewritten_query: str
        intent: str
        trace_id: str | None
        latency_ms: int
        model: str

    class PipelineError(Exception):
        pass

    citation = Citation(
        1, "d:0000", "d", "f.pdf", "t", "p", "固收类", "R2", "s", "snip", 0.8
    )
    answer = Answer("answer", False, None, [citation], "rewrite", "product_qa", "t1", 99, "m")

    service_module = types.ModuleType("processor.query_processor.service")
    service_module.RetrievalPipelineError = PipelineError
    service_module.answer_question = lambda *_args, **_kwargs: answer
    service_module.stream_answer = lambda *_args, **_kwargs: iter(
        [
            {"type": "meta", "intent": "product_qa", "rewritten_query": "rewrite", "refused": False},
            {"type": "delta", "text": "a"},
            {"type": "done", "result": answer},
        ]
    )
    processor_module = types.ModuleType("processor")
    query_module = types.ModuleType("processor.query_processor")
    query_module.service = service_module
    monkeypatch.setitem(sys.modules, "processor", processor_module)
    monkeypatch.setitem(sys.modules, "processor.query_processor", query_module)
    monkeypatch.setitem(sys.modules, "processor.query_processor.service", service_module)
    monkeypatch.setattr(settings, "WORKFLOW_MODE", "real")

    converted = workflow_adapter.answer_question("question")
    assert isinstance(converted, workflow_adapter.AnswerResultView)
    assert converted.answer == "answer"
    assert converted.citations[0].chunk_id == "d:0000"
    assert converted.trace_id == "t1"

    events = list(workflow_adapter.stream_answer("question"))
    assert [event["type"] for event in events] == ["meta", "delta", "done"]
    assert events[-1]["result"].answer == "answer"
    assert events[-1]["result"].citations[0].filename == "f.pdf"

