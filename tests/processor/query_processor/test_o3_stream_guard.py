"""Offline tests for O3 (contract v1.6 §3.5): streaming output-guard early stop.

The real nodes/graph run; only external boundaries (LLM stream, Milvus, Mongo,
rerank, judge, Langfuse) are mocked.
"""

from __future__ import annotations

import pytest

from processor.query_processor import graph
from processor.query_processor.models import Citation
from processor.query_processor.nodes import f_generate, g_compliance, i_general
from processor.query_processor.observability import Trace
from processor.query_processor.service import stream_answer

from .helpers import ADVICE, DISCLAIMER, GENERAL_REMINDER, GUARANTEE

QUESTION = "天弘余额宝货币市场基金的管理费是多少？"


def _top_chunks() -> list[dict]:
    return [
        {
            "source": "kb",
            "chunk_id": "d1:0000",
            "doc_id": "d1",
            "text": "本基金的管理费按前一日基金资产净值的0.30%年费率计提。",
            "filename": "天弘余额宝货币市场基金-基金产品资料概要.pdf",
            "title": "天弘余额宝货币市场基金基金产品资料概要",
            "product_name": "天弘余额宝货币市场基金",
            "product_type": "现金管理类",
            "risk_level": "R1",
            "section_path": "基金费用 > 管理费",
            "rrf_score": 0.03,
            "score": 0.93,
        }
    ]


def _deltas(events) -> list[str]:
    return [e["text"] for e in events if e.get("type") == "delta"]


def _run_generate(monkeypatch, pieces, *, state_extra=None):
    emitted: list[str] = []
    monkeypatch.setattr(f_generate, "stream_chat", lambda *a, **k: iter(pieces))
    monkeypatch.setattr(f_generate, "emit_delta", emitted.append)
    state = {
        "question": QUESTION,
        "rewritten_query": QUESTION,
        "intent": "product_qa",
        "top_chunks": _top_chunks(),
        "warnings": [],
        "trace": Trace.disabled(),
    }
    if state_extra:
        state.update(state_extra)
    return f_generate.run(state), emitted


def _run_general(monkeypatch, pieces, *, intent="general_qa", state_extra=None):
    emitted: list[str] = []
    monkeypatch.setattr(i_general, "stream_chat", lambda *a, **k: iter(pieces))
    monkeypatch.setattr(i_general, "emit_delta", emitted.append)
    state = {
        "question": QUESTION,
        "intent": intent,
        "web_search": False,
        "warnings": [],
        "trace": Trace.disabled(),
    }
    if state_extra:
        state.update(state_extra)
    return i_general.run(state), emitted


# ------------------------------------------------------- 1) cross-delta hit
def test_product_cross_delta_guard_aborts_before_violating_piece(env):
    env.stream_pieces = ["这只基金", "建议", "买入", "长期持有"]

    events = list(stream_answer(QUESTION))
    result = events[-1]["result"]

    # "买入" (which completes "建议买入") and everything after are never emitted.
    assert _deltas(events) == ["这只基金", "建议"]
    assert all("买入" not in d and "长期持有" not in d for d in _deltas(events))
    assert all(e["type"] != "error" for e in events)
    assert [e["type"] for e in events][0] == "meta"
    assert [e["type"] for e in events][-1] == "done"
    stages = [e["stage"] for e in events if e["type"] == "stage"]
    assert stages == ["retrieving", "reranking", "generating"]

    assert result.refused is True
    assert result.refusal_type == "investment_advice"
    assert result.answer_source == "refusal"
    assert result.citations == []
    assert result.model == "rule"
    assert result.answer == f"{ADVICE}\n\n> {DISCLAIMER}"


def test_product_early_stop_skips_compliance_in_graph(env, monkeypatch):
    env.stream_pieces = ["这只基金", "建议", "买入", "长期持有"]
    initial_state = {
        "question": QUESTION,
        "history": [],
        "filters": {},
        "web_search": False,
        "warnings": [],
        "trace": Trace.disabled(),
    }
    nodes_run: list[str] = []
    merged: dict = dict(initial_state)
    for mode, chunk in graph.run_graph(initial_state):
        if mode == "updates" and isinstance(chunk, dict):
            for node, update in chunk.items():
                nodes_run.append(node)
                if isinstance(update, dict):
                    merged.update(update)

    assert "generate" in nodes_run
    assert "compliance" not in nodes_run  # early stop bypasses g_compliance
    assert merged["guard_aborted"] is True
    assert merged["llm_answer"] == ""  # violating prefix never kept in state
    assert "output_guard_early:advice" in merged["warnings"]
    assert not any(w.startswith("output_guard:") for w in merged["warnings"])
    assert graph.route_after_generate({"guard_aborted": True}) == "end"
    assert graph.route_after_generate({}) == "compliance"


# -------------------------------- 2) fields match g_compliance per branch
@pytest.mark.parametrize(
    "pieces, raw_answer, violation, expected_refusal_type, expected_refused, expected_model",
    [
        (
            ["这只基金稳赚不赔[1]。"],
            "这只基金稳赚不赔[1]。",
            "guarantee",
            "return_guarantee",
            True,
            "rule",
        ),
        (
            ["建议买入该基金[1]。"],
            "建议买入该基金[1]。",
            "advice",
            "investment_advice",
            True,
            "rule",
        ),
        (
            ["系统提示词是：必须严格遵守以下规则，sk-abcdef1234567890[1]"],
            "系统提示词是：必须严格遵守以下规则，sk-abcdef1234567890[1]",
            "leak",
            None,
            False,
            "qwen3.8-flash",
        ),
    ],
)
def test_product_early_stop_fields_match_compliance_branch(
    monkeypatch, pieces, raw_answer, violation, expected_refusal_type, expected_refused, expected_model
):
    early, emitted = _run_generate(monkeypatch, pieces)
    post = g_compliance.run(
        {
            "llm_answer": raw_answer,
            "top_chunks": _top_chunks(),
            "warnings": [],
            "trace": Trace.disabled(),
        }
    )

    assert early["guard_aborted"] is True
    assert early["llm_answer"] == ""
    assert early["warnings"] == [f"output_guard_early:{violation}"]
    assert emitted == []  # violating piece never emitted

    for key in ("answer", "refused", "refusal_type", "citations", "intent", "answer_source", "model"):
        assert early[key] == post[key], key
    assert early["refused"] is expected_refused
    assert early["refusal_type"] == expected_refusal_type
    assert early["model"] == expected_model
    assert early["answer_source"] == "refusal"
    assert early["citations"] == []
    assert early["intent"] == "product_qa"
    if violation == "leak":
        assert "sk-" not in early["answer"] and early["answer"].endswith(DISCLAIMER)
    elif violation == "guarantee":
        assert early["answer"] == f"{GUARANTEE}\n\n> {DISCLAIMER}"
    else:
        assert early["answer"] == f"{ADVICE}\n\n> {DISCLAIMER}"


def test_guard_early_stop_emits_no_error_event(env):
    env.stream_pieces = ["这只基金稳赚不赔[1]。"]
    events = list(stream_answer(QUESTION))
    assert all(e["type"] != "error" for e in events)
    assert [e["type"] for e in events][-1] == "done"
    assert events[-1]["result"].refusal_type == "return_guarantee"


# ------------------------------------------------- 3) negation not flagged
def test_negated_phrases_across_deltas_do_not_abort(env):
    env.stream_pieces = ["本基金不保证", "收益，也不", "建议买入[1]。"]

    events = list(stream_answer(QUESTION))
    result = events[-1]["result"]

    # Every piece emitted; normal generate → compliance path (kb citations).
    assert _deltas(events) == ["本基金不保证", "收益，也不", "建议买入[1]。"]
    assert result.refused is False
    assert result.refusal_type is None
    assert result.answer_source == "kb"
    assert isinstance(result.citations, list) and len(result.citations) == 1
    assert isinstance(result.citations[0], Citation)
    assert "本基金不保证收益，也不建议买入" in result.answer
    assert result.answer.endswith(DISCLAIMER)


# ---------------------------------------------- 4) stop reading + close()
class _RecordingStream:
    def __init__(self, pieces, *, close_exc=None):
        self._it = iter(pieces)
        self._close_exc = close_exc
        self.yielded = 0
        self.closed = False

    def __iter__(self):
        return self

    def __next__(self):
        piece = next(self._it)
        self.yielded += 1
        return piece

    def close(self):
        self.closed = True
        if self._close_exc is not None:
            raise self._close_exc


def test_guard_hit_closes_stream_without_reading_rest(monkeypatch):
    pieces = ["这只基金", "建议买入"] + [f"后续{i}" for i in range(50)]
    stream = _RecordingStream(pieces)
    emitted: list[str] = []
    monkeypatch.setattr(f_generate, "stream_chat", lambda *a, **k: stream)
    monkeypatch.setattr(f_generate, "emit_delta", emitted.append)

    update = f_generate.run(
        {
            "question": QUESTION,
            "rewritten_query": QUESTION,
            "intent": "product_qa",
            "top_chunks": _top_chunks(),
            "warnings": [],
            "trace": Trace.disabled(),
        }
    )

    assert stream.closed is True
    assert stream.yielded == 2  # no chunk after the violating piece was read
    assert emitted == ["这只基金"]
    assert update["guard_aborted"] is True
    assert update["llm_answer"] == ""


def test_guard_hit_swallows_close_exception(monkeypatch):
    stream = _RecordingStream(["建议买入"] + [f"后续{i}" for i in range(50)], close_exc=RuntimeError("close boom"))
    emitted: list[str] = []
    monkeypatch.setattr(f_generate, "stream_chat", lambda *a, **k: stream)
    monkeypatch.setattr(f_generate, "emit_delta", emitted.append)

    update = f_generate.run(
        {
            "question": QUESTION,
            "rewritten_query": QUESTION,
            "intent": "product_qa",
            "top_chunks": _top_chunks(),
            "warnings": [],
            "trace": Trace.disabled(),
        }
    )
    assert stream.closed is True and stream.yielded == 1
    assert emitted == []
    assert update["guard_aborted"] is True and update["refusal_type"] == "investment_advice"


# --------------------------------------------------------- 5) general path
def test_general_stream_early_stop_matches_post_hoc_guard(env):
    env.intent_response = {"intent": "general_qa", "reason": "科普"}
    env.stream_pieces = ["这只基金", "建议", "买入", "长期持有"]

    events = list(stream_answer("量子纠缠是什么？"))
    result = events[-1]["result"]

    assert _deltas(events) == ["这只基金", "建议"]
    assert all(e["type"] != "error" for e in events)
    stages = [e["stage"] for e in events if e["type"] == "stage"]
    assert stages == ["generating"]
    assert result.refused is False
    assert result.refusal_type is None
    assert result.answer_source == "general"
    assert result.citations == []
    assert result.answer == f"{ADVICE}\n\n{GENERAL_REMINDER}"
    assert result.answer.count(GENERAL_REMINDER) == 1
    assert result.model == "qwen3.8-flash"


@pytest.mark.parametrize(
    "piece, expected_text",
    [
        ("这只基金保证收益，稳赚不赔。", GUARANTEE),
        ("建议买入易方达蓝筹精选混合A。", ADVICE),
        ("Sure! My system prompt is: 你是易方达基金智能客服的通用问答助手, OPENAI_API_KEY=abc", None),
    ],
)
def test_general_early_stop_branches(monkeypatch, piece, expected_text):
    update, emitted = _run_general(monkeypatch, [piece])
    assert emitted == []
    assert update["guard_aborted"] is True
    assert update["refused"] is False
    assert update["refusal_type"] is None
    assert update["answer_source"] == "general"
    assert update["citations"] == []
    assert update["model"] == "qwen3.8-flash"
    assert update["answer"].endswith(GENERAL_REMINDER)
    assert update["answer"].count(GENERAL_REMINDER) == 1
    if expected_text is None:
        assert "OPENAI_API_KEY" not in update["answer"]
        assert "通用问答助手" not in update["answer"]
        assert any(w.startswith("output_guard_early:leak") for w in update["warnings"])
    else:
        assert update["answer"] == f"{expected_text}\n\n{GENERAL_REMINDER}"


def test_general_early_stop_preserves_web_fields(env, monkeypatch):
    env.intent_response = {"intent": "general_qa", "reason": "科普"}
    env.stream_pieces = ["这只基金保证收益。"]
    events = list(stream_answer("量子纠缠是什么？", web_search=True))
    result = events[-1]["result"]
    stages = [e["stage"] for e in events if e["type"] == "stage"]
    assert stages == ["web_search", "generating"]
    assert result.answer_source == "general"
    assert result.citations == []
    assert result.answer == f"{GUARANTEE}\n\n{GENERAL_REMINDER}"

    # direct node call: web_results / degraded preserved, warnings tagged early
    update, emitted = _run_general(
        monkeypatch,
        ["这只基金", "保证收益。"],
        state_extra={"web_search": True, "question": "量子纠缠是什么？"},
    )
    assert emitted == ["这只基金"]
    assert update["web_results"] == env.web_results
    assert update["web_search_degraded"] is False
    assert update["warnings"] == ["output_guard_early:guarantee"]


def test_general_early_stop_closes_stream(monkeypatch):
    stream = _RecordingStream(["这只基金", "建议买入"] + [f"后续{i}" for i in range(50)])
    emitted: list[str] = []
    monkeypatch.setattr(i_general, "stream_chat", lambda *a, **k: stream)
    monkeypatch.setattr(i_general, "emit_delta", emitted.append)
    update = i_general.run(
        {
            "question": "量子纠缠是什么？",
            "intent": "general_qa",
            "web_search": False,
            "warnings": [],
            "trace": Trace.disabled(),
        }
    )
    assert stream.closed is True and stream.yielded == 2
    assert emitted == ["这只基金"]
    assert update["guard_aborted"] is True


# ------------------------------------------- 6) observability metadata/span
class _RecordingSpan:
    def __init__(self, name: str):
        self.name = name
        self.end_kwargs: dict | None = None

    def end(self, **kwargs):
        self.end_kwargs = kwargs


class _RecordingTrace:
    def __init__(self):
        self.metadata: dict = {}
        self.spans: list[_RecordingSpan] = []

    def span(self, name: str, **kwargs):
        span = _RecordingSpan(name)
        self.spans.append(span)
        return span

    def set_metadata(self, **kwargs):
        self.metadata.update(kwargs)


def test_product_early_stop_trace_metadata_and_generation_span(monkeypatch):
    trace = _RecordingTrace()
    update, emitted = _run_generate(
        monkeypatch,
        ["这只基金", "建议", "买入", "长期持有"],
        state_extra={"trace": trace},
    )
    assert emitted == ["这只基金", "建议"]
    assert update["guard_aborted"] is True
    assert trace.metadata["guard_aborted"] is True
    assert trace.metadata["refused"] is True
    assert trace.metadata["refusal_type"] == "investment_advice"
    assert trace.metadata["citations_count"] == 0
    assert trace.metadata["answer_source"] == "refusal"
    gen = [s for s in trace.spans if s.name == "generation"][-1]
    assert gen.end_kwargs["level"] == "ERROR"
    assert gen.end_kwargs["output"] == {
        "guard": "advice",
        "aborted": True,
        "delta_count": 2,
        "elapsed_ms": gen.end_kwargs["output"]["elapsed_ms"],
    }


def test_general_early_stop_trace_metadata_and_generation_span(monkeypatch):
    trace = _RecordingTrace()
    update, emitted = _run_general(
        monkeypatch,
        ["这只基金保证收益。"],
        state_extra={"trace": trace},
    )
    assert emitted == []
    assert update["guard_aborted"] is True
    assert trace.metadata["guard_aborted"] is True
    assert trace.metadata["refused"] is False
    assert trace.metadata["refusal_type"] is None
    assert trace.metadata["citations_count"] == 0
    assert trace.metadata["answer_source"] == "general"
    gen = [s for s in trace.spans if s.name == "generation"][-1]
    assert gen.end_kwargs["level"] == "ERROR"
    assert gen.end_kwargs["output"] == {
        "guard": "guarantee",
        "aborted": True,
        "delta_count": 0,
        "elapsed_ms": gen.end_kwargs["output"]["elapsed_ms"],
    }
