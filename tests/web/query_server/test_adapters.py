from __future__ import annotations

import sys
import types
from dataclasses import dataclass

from config.settings import settings
from web.query_server.services import mock_adapter, workflow_adapter


def test_mock_adapter_answer_refusal_and_normal_citation():
    normal = mock_adapter.answer_question("管理费是多少", web_search=True)
    assert normal.refused is False
    assert normal.intent == "product_qa"
    assert normal.trace_id is None
    assert normal.model == "mock"
    assert normal.answer_source == "kb"
    assert normal.latency_ms == 350
    assert "[1]" in normal.answer
    assert normal.citations[0].chunk_id == "mock:0000"
    assert normal.citations[0].source == "kb"
    assert normal.citations[0].filename == "示例基金产品资料概要.pdf"
    assert normal.citations[0].section_path == "产品概况 > 费率结构"

    advice = mock_adapter.answer_question("推荐一只稳赚基金")
    assert advice.refused is True
    assert advice.answer_source == "refusal"
    assert advice.refusal_type == "investment_advice"
    assert advice.citations == []
    guarantee = mock_adapter.answer_question("这个产品保本吗")
    assert guarantee.refusal_type == "return_guarantee"


def test_mock_stream_order_and_chunk_sizes(monkeypatch):
    monkeypatch.setattr(mock_adapter.time, "sleep", lambda _seconds: None)
    events = list(mock_adapter.stream_answer("管理费是多少", web_search=True))
    assert events[0]["type"] == "meta"
    assert events[-1]["type"] == "done"
    deltas = [event["text"] for event in events if event["type"] == "delta"]
    assert len(deltas) > 1
    assert all(1 <= len(chunk) <= 12 for chunk in deltas)
    assert "".join(deltas) == events[-1]["result"].answer
    assert events[-1]["result"].citations[0].chunk_id == "mock:0000"


def test_real_adapter_converts_v15_objects_without_type_dependencies(monkeypatch):
    @dataclass
    class Citation:
        index: int
        source: str
        chunk_id: str | None
        doc_id: str | None
        filename: str
        title: str
        product_name: str
        product_type: str
        risk_level: str
        section_path: str
        snippet: str
        score: float | None
        url: str | None
        hostname: str | None
        provider: str | None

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
        answer_source: str

    class PipelineError(Exception):
        pass

    kb_citation = Citation(
        1, "kb", "d:0000", "d", "f.pdf", "t", "p", "固收类", "R2", "s", "snip", 0.8,
        None, None, None,
    )
    weather_citation = Citation(
        2, "weather", None, None, "", "深圳天气", "", "", "", "", "晴",
        None, "https://open-meteo.com/", None, "open-meteo",
    )
    answer = Answer(
        "answer", False, None, [kb_citation, weather_citation],
        "rewrite", "weather", "t1", 99, "m", "weather",
    )
    captured: dict[str, dict] = {}

    def real_answer(*_args, **kwargs):
        captured["answer"] = kwargs
        return answer

    def real_stream(*_args, **kwargs):
        captured["stream"] = kwargs
        return iter(
            [
                {"type": "meta", "intent": "weather", "rewritten_query": "rewrite", "refused": False},
                {"type": "stage", "stage": "weather", "message": "正在查询天气…"},
                {"type": "delta", "text": "a"},
                {"type": "future", "data": 1},
                {"type": "done", "result": answer},
            ]
        )

    service_module = types.ModuleType("processor.query_processor.service")
    service_module.RetrievalPipelineError = PipelineError
    service_module.answer_question = real_answer
    service_module.stream_answer = real_stream
    processor_module = types.ModuleType("processor")
    query_module = types.ModuleType("processor.query_processor")
    query_module.service = service_module
    monkeypatch.setitem(sys.modules, "processor", processor_module)
    monkeypatch.setitem(sys.modules, "processor.query_processor", query_module)
    monkeypatch.setitem(sys.modules, "processor.query_processor.service", service_module)
    monkeypatch.setattr(settings, "WORKFLOW_MODE", "real")

    converted = workflow_adapter.answer_question("question", web_search=True)
    assert isinstance(converted, workflow_adapter.AnswerResultView)
    assert converted.answer == "answer"
    assert converted.answer_source == "weather"
    assert converted.login_required is False
    assert converted.citations[0].chunk_id == "d:0000"
    assert converted.citations[0].score == 0.8
    assert converted.citations[1].source == "weather"
    assert converted.citations[1].chunk_id is None
    assert converted.citations[1].doc_id is None
    assert converted.citations[1].score is None
    assert converted.citations[1].provider == "open-meteo"
    assert converted.citations[1].url == "https://open-meteo.com/"
    assert converted.trace_id == "t1"
    assert captured["answer"]["web_search"] is True

    events = list(workflow_adapter.stream_answer("question", web_search=True))
    assert [event["type"] for event in events] == ["meta", "stage", "delta", "done"]
    assert events[1] == {
        "type": "stage",
        "stage": "weather",
        "message": "正在查询天气…",
    }
    assert events[-1]["result"].answer == "answer"
    assert events[-1]["result"].citations[0].filename == "f.pdf"
    assert events[-1]["result"].answer_source == "weather"
    assert captured["stream"]["web_search"] is True
