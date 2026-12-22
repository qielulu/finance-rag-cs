"""Offline tests for the retrieval workflow CLI."""

from __future__ import annotations

import dataclasses
import json

from processor.query_processor import cli
from processor.query_processor.models import AnswerResult, Citation


def _sample_result() -> AnswerResult:
    return AnswerResult(
        answer="管理费为0.30%[1]。\n\n> 以上信息仅供参考，不构成投资建议。产品有风险，投资需谨慎。",
        refused=False,
        refusal_type=None,
        citations=[
            Citation(
                index=1,
                chunk_id="d1:0000",
                doc_id="d1",
                filename="a.pdf",
                title="t",
                product_name="p",
                product_type="固收类",
                risk_level="R2",
                section_path="基金费用",
                snippet="管理费为0.30%。",
                score=0.91,
            )
        ],
        rewritten_query="管理费是多少？",
        intent="product_qa",
        trace_id="trace-123",
        latency_ms=1234,
        model="qwen3.8-flash",
    )


def test_parse_args_builds_filters():
    parser = cli.build_parser()
    args = parser.parse_args(["问题", "--product-type", "固收类", "--risk-level", "R2"])
    assert cli.build_filters(args) == {"product_type": "固收类", "risk_level": "R2"}
    args = parser.parse_args(["问题"])
    assert cli.build_filters(args) is None


def test_non_stream_outputs_json(monkeypatch, capsys):
    captured: dict = {}

    def fake_answer_question(question, history=None, filters=None, user_id=None, conversation_id=None, web_search=False):
        captured.update(question=question, history=history, filters=filters, web_search=web_search)
        return _sample_result()

    monkeypatch.setattr(cli, "answer_question", fake_answer_question)
    code = cli.main(["管理费是多少？", "--product-type", "固收类", "--user-id", "admin"])
    assert code == 0
    out = capsys.readouterr().out
    data = json.loads(out)
    assert data["answer"].startswith("管理费为0.30%[1]")
    assert data["refused"] is False
    assert data["intent"] == "product_qa"
    assert data["trace_id"] == "trace-123"
    assert data["citations"][0]["chunk_id"] == "d1:0000"
    assert data["citations"][0]["score"] == 0.91
    assert set(data.keys()) == {
        "answer",
        "refused",
        "refusal_type",
        "citations",
        "rewritten_query",
        "intent",
        "trace_id",
        "latency_ms",
        "model",
        "answer_source",
        "dialogue_state",
        "queried_funds",
        "emotion",
        "handoff_suggested",
        "handoff_requested",
        "login_required",
    }
    assert captured["question"] == "管理费是多少？"
    assert captured["filters"] == {"product_type": "固收类"}
    assert captured["history"] is None
    assert captured["web_search"] is False
    assert data["answer_source"] == "kb"


def test_history_file_loaded(monkeypatch, capsys, tmp_path):
    history = [
        {"role": "user", "content": "上一轮问题"},
        {"role": "assistant", "content": "上一轮回答"},
    ]
    history_file = tmp_path / "history.json"
    history_file.write_text(json.dumps(history, ensure_ascii=False), encoding="utf-8")
    captured: dict = {}

    def fake_answer_question(question, history=None, filters=None, user_id=None, conversation_id=None, web_search=False):
        captured["history"] = history
        return _sample_result()

    monkeypatch.setattr(cli, "answer_question", fake_answer_question)
    assert cli.main(["它的费率呢？", "--history-file", str(history_file)]) == 0
    assert captured["history"] == history
    capsys.readouterr()


def test_history_file_object_form_and_errors(monkeypatch, capsys, tmp_path):
    wrapped = tmp_path / "wrapped.json"
    wrapped.write_text(json.dumps({"history": [{"role": "user", "content": "hi"}]}), encoding="utf-8")
    assert cli.load_history(str(wrapped)) == [{"role": "user", "content": "hi"}]

    bad = tmp_path / "bad.json"
    bad.write_text("{\"not\": \"a list\"}", encoding="utf-8")
    code = cli.main(["q", "--history-file", str(bad)])
    assert code == 1
    err = json.loads(capsys.readouterr().err)
    assert err["error"]["code"] == "INVALID_HISTORY"


def test_stream_mode_prints_meta_deltas_and_done(monkeypatch, capsys):
    result = _sample_result()
    events = [
        {"type": "meta", "intent": "product_qa", "rewritten_query": "管理费是多少？", "refused": False},
        {"type": "delta", "text": "管理费为"},
        {"type": "delta", "text": "0.30%[1]。"},
        {"type": "done", "result": result},
    ]

    def fake_stream_answer(question, history=None, filters=None, user_id=None, conversation_id=None, web_search=False):
        captured["web_search"] = web_search
        return iter(events)

    captured: dict = {}
    monkeypatch.setattr(cli, "stream_answer", fake_stream_answer)
    code = cli.main(["管理费是多少？", "--stream"])
    assert code == 0
    out = capsys.readouterr().out
    assert "[meta] intent=product_qa refused=False" in out
    assert "管理费为0.30%[1]。" in out
    assert "[done] refused=False refusal_type=None" in out
    assert "citations=1" in out and "trace_id=trace-123" in out
    assert "chunk_id=d1:0000" in out


def test_pipeline_error_exit_code_and_json(monkeypatch, capsys):
    from processor.query_processor.errors import INVALID_QUESTION, RetrievalPipelineError

    def fake_answer_question(*args, **kwargs):
        raise RetrievalPipelineError(INVALID_QUESTION, "问题不能为空")

    monkeypatch.setattr(cli, "answer_question", fake_answer_question)
    code = cli.main(["   "])
    assert code == 1
    err = json.loads(capsys.readouterr().err)
    assert err == {"error": {"code": "INVALID_QUESTION", "message": "问题不能为空"}}


def test_real_keyword_early_exit_via_main(capsys):
    """Runs the real graph (no mocks): keyword refusal needs no network."""
    code = cli.main(["推荐一只基金"])
    assert code == 0
    data = json.loads(capsys.readouterr().out)
    assert data["refused"] is True
    assert data["refusal_type"] == "investment_advice"
    assert data["model"] == "rule"
    assert data["citations"] == []
    assert data["intent"] == "investment_advice"
    assert "不构成投资建议" in data["answer"]
    assert data["answer"].rstrip().endswith("产品有风险，投资需谨慎。")
    assert data["trace_id"] is None
    assert data["latency_ms"] >= 0


def test_real_invalid_filter_via_stream_mode(capsys):
    code = cli.main(["管理费是多少？", "--product-type", "不存在的类型", "--stream"])
    assert code == 1
    err = json.loads(capsys.readouterr().err)
    assert err["error"]["code"] == "INVALID_FILTER"


def test_stream_mode_prints_stage_events(monkeypatch, capsys):
    result = _sample_result()
    events = [
        {"type": "meta", "intent": "product_qa", "rewritten_query": "管理费是多少？", "refused": False},
        {"type": "stage", "stage": "retrieving", "message": "正在检索知识库…"},
        {"type": "stage", "stage": "reranking", "message": "正在重排相关资料…"},
        {"type": "stage", "stage": "generating", "message": "大模型生成中…"},
        {"type": "delta", "text": "管理费为0.30%[1]。"},
        {"type": "done", "result": result},
    ]
    monkeypatch.setattr(cli, "stream_answer", lambda *a, **k: iter(events))
    code = cli.main(["管理费是多少？", "--stream"])
    assert code == 0
    out = capsys.readouterr().out
    lines = out.splitlines()
    assert lines[0].startswith("[meta] ")
    assert lines[1] == "[stage] retrieving 正在检索知识库…"
    assert lines[2] == "[stage] reranking 正在重排相关资料…"
    assert lines[3] == "[stage] generating 大模型生成中…"
    assert "[done] refused=False" in out
    # stage lines precede the first delta text
    assert out.index("[stage] retrieving") < out.index("[stage] reranking") < out.index("[stage] generating")
    assert out.index("[stage] generating") < out.index("管理费为0.30%[1]。")


def test_web_search_flag_parsed_and_forwarded(monkeypatch, capsys):
    captured: dict = {}

    def fake_answer_question(question, history=None, filters=None, user_id=None, conversation_id=None, web_search=False):
        captured["web_search"] = web_search
        return _sample_result()

    monkeypatch.setattr(cli, "answer_question", fake_answer_question)
    assert cli.main(["易方达基金官网是什么？", "--web-search"]) == 0
    assert captured["web_search"] is True
    capsys.readouterr()

    assert cli.main(["易方达基金官网是什么？"]) == 0
    assert captured["web_search"] is False
    capsys.readouterr()

    def fake_stream_answer(question, history=None, filters=None, user_id=None, conversation_id=None, web_search=False):
        captured["stream_web_search"] = web_search
        return iter([
            {"type": "meta", "intent": "general_qa", "rewritten_query": "易方达基金官网是什么？", "refused": False},
            {"type": "stage", "stage": "web_search", "message": "正在联网搜索…"},
            {"type": "stage", "stage": "generating", "message": "大模型生成中…"},
            {"type": "delta", "text": "易方达基金官网为 https://www.efunds.com.cn/ [1]。"},
            {"type": "done", "result": _sample_result()},
        ])

    monkeypatch.setattr(cli, "stream_answer", fake_stream_answer)
    assert cli.main(["易方达基金官网是什么？", "--stream", "--web-search"]) == 0
    assert captured["stream_web_search"] is True
    out = capsys.readouterr().out
    assert "[stage] web_search 正在联网搜索…" in out
    assert "[stage] generating 大模型生成中…" in out
    assert "[done] refused=False refusal_type=None intent=product_qa source=kb" in out


def test_stream_done_and_non_kb_citations(capsys, monkeypatch):
    from processor.query_processor.models import Citation

    result = _sample_result()
    result.citations = [
        Citation(index=1, source="web", title="易方达基金官网", url="https://www.efunds.com.cn/", snippet="官网", hostname="www.efunds.com.cn"),
        Citation(index=2, source="weather", provider="open-meteo", title="深圳市 2026-12-22 天气预报", url="https://open-meteo.com/", snippet="阴"),
    ]
    result.answer_source = "web"
    monkeypatch.setattr(
        cli,
        "stream_answer",
        lambda *a, **k: iter([{"type": "delta", "text": "x"}, {"type": "done", "result": result}]),
    )
    assert cli.main(["q", "--stream"]) == 0
    out = capsys.readouterr().out
    assert "[done] refused=False refusal_type=None intent=product_qa source=web" in out
    assert "web title=\"易方达基金官网\" url=https://www.efunds.com.cn/ provider=None" in out
    assert "weather title=\"深圳市 2026-12-22 天气预报\" url=https://open-meteo.com/ provider=open-meteo" in out
