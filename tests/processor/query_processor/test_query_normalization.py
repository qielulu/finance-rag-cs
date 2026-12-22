"""Deterministic dialect / typo normalization and forced-rewrite end-to-end tests."""

from __future__ import annotations

import pytest

from processor.query_processor import observability
from processor.query_processor.query_normalization import (
    collapse_question,
    rewrite_reason,
    validate_normalized_question,
    validate_rewritten_query,
)
from processor.query_processor.service import answer_question


@pytest.mark.parametrize(
    "raw, normalized",
    [
        (
            "呢只蓝筹A管理废几多？",
            "易方达蓝筹精选混合A的管理费是多少？",
        ),
        (
            "听日深圳嘅天气点样",
            "明天深圳的天气怎么样？",
        ),
        (
            "易方达货币Ａ Management fee 几钱？",
            "易方达货币A的管理费是多少？",
        ),
        (
            "蓝酬精選混合A管理費幾多？",
            "易方达蓝筹精选混合A管理费是多少？",
        ),
        (
            "ETF赎回费率点计？",
            "ETF的赎回费率怎么计算？",
        ),
    ],
)
def test_common_normalization_examples_are_accepted(raw, normalized):
    result, accepted = validate_normalized_question(raw, normalized)
    assert accepted is True
    assert result == collapse_question(normalized)


def test_normalization_preserves_fullwidth_digits_negation_and_product_code():
    result, accepted = validate_normalized_question(
        "１１０００６嘅管理费唔可以超过０．２％？",
        "110006的管理费不可以超过0.2%吗？",
    )
    assert accepted is True
    assert result == "110006的管理费不可以超过0.2%吗？"


@pytest.mark.parametrize(
    "raw, unsafe_candidate",
    [
        ("易方达货币A管理费几多？", "易方达货币A管理费是0.15%吗？"),
        ("易方达货币A不收管理费吗？", "易方达货币A收管理费吗？"),
        ("易方达货币A的管理费？", "易方达蓝筹精选混合A的管理费？"),
        ("110006的管理费？", "易方达货币A的管理费？"),
        (
            "天弘余额宝货币市场基金的管理费？",
            "余额宝货币基金的管理费？",
        ),
    ],
)
def test_normalization_falls_back_if_facts_negation_or_product_change(raw, unsafe_candidate):
    result, accepted = validate_normalized_question(raw, unsafe_candidate)
    assert accepted is False
    assert result == collapse_question(raw)


def test_rewrite_validation_rejects_new_numbers_and_dropped_negation_or_product():
    assert validate_rewritten_query(
        "易方达货币A的管理费不高于0.2%吗？",
        "易方达货币A的管理费不高于0.3%吗？",
    )[1] is False
    assert validate_rewritten_query(
        "易方达货币A不收管理费吗？",
        "易方达货币A收管理费吗？",
    )[1] is False
    assert validate_rewritten_query(
        "易方达货币A的管理费？",
        "易方达蓝筹精选混合A的管理费？",
        slots={"fund_code": "110006"},
    )[1] is False


def test_rewrite_reason_values():
    assert rewrite_reason(
        normalized_question="呢只蓝筹管理废",
        rewritten_query="呢只蓝筹管理费是多少？",
        has_history=False,
        slots={},
        normalization_reason="dialect",
    ) == "dialect"
    assert rewrite_reason(
        normalized_question="它怎么样？",
        rewritten_query="易方达货币A怎么样？",
        has_history=True,
        slots={"fund_code": "110006"},
    ) == "multi_turn"
    assert rewrite_reason(
        normalized_question="管理费是多少？",
        rewritten_query="易方达货币市场基金的管理费是多少？",
        has_history=False,
        slots={"fund_code": "110006", "fee_type": "管理费"},
    ) == "slot_completion"
    assert rewrite_reason(
        normalized_question="管理费是多少？",
        rewritten_query="管理费是多少？",
        has_history=False,
        slots={},
        fell_back=True,
    ) == "fallback"


def test_end_to_end_cantonese_product_normalization_uses_one_intent_call_and_rewrite(env):
    raw = "呢只蓝筹A管理废几多？"
    normalized = "易方达蓝筹精选混合A的管理费是多少？"
    env.intent_response = {
        "intent": "product_qa",
        "normalized_question": normalized,
        "slots": {
            "product_name": "易方达蓝筹精选混合A",
            "fund_code": "005827",
            "share_class": "A",
            "fee_type": "管理费",
        },
        "emotion": "neutral",
        "confidence": 0.96,
        "normalization_reason": "dialect",
        "reason": "粤语与错别字规范化",
    }
    env.rewrite_response = normalized

    result = answer_question(raw, conversation_id="conv-dialect")
    assert result.intent == "product_qa"
    assert result.rewritten_query == normalized
    assert result.queried_funds == [
        {
            "fund_code": "005827",
            "product_name": "易方达蓝筹精选混合型证券投资基金",
            "short_name": "易方达蓝筹精选混合A",
        }
    ]
    assert result.dialogue_state["slots"]["fund_code"] == "005827"
    assert result.dialogue_state["slots"]["fee_type"] == "管理费"
    # One intent/normalization call, followed by the separate lightweight forced rewrite.
    assert len(env.intent_calls) == 1
    assert len(env.rewrite_calls) == 1
    assert env.embed_calls[0] == normalized


def test_end_to_end_cantonese_weather_rewrites_before_weather_tool(env):
    raw = "听日深圳嘅天气点样"
    normalized = "明天深圳的天气怎么样？"
    env.intent_response = {
        "intent": "weather",
        "normalized_question": normalized,
        "slots": {"city": "深圳", "date_range": "明天"},
        "emotion": "neutral",
        "confidence": 0.93,
        "normalization_reason": "dialect",
        "reason": "天气方言",
    }
    env.rewrite_response = normalized

    result = answer_question(raw)
    assert result.intent == "weather" and result.answer_source == "weather"
    assert result.rewritten_query == normalized
    assert env.weather_calls == [normalized]
    assert result.dialogue_state["slots"]["date_range"] == "明天"
    assert result.dialogue_state["slots"]["city"] == "深圳市"
    assert env.embed_calls == []


def test_multi_turn_slot_completion_reaches_rewrite_and_retrieval(env):
    first = answer_question("易方达货币A的管理费是多少？")
    env.rewrite_response = "易方达货币A的托管费是多少？"
    second = answer_question(
        "那托管费呢？",
        history=[
            {"role": "user", "content": "易方达货币A的管理费是多少？"},
            {"role": "assistant", "content": first.answer},
        ],
        dialogue_state=first.dialogue_state,
    )
    assert second.rewritten_query == "易方达货币A的托管费是多少？"
    assert second.queried_funds[0]["fund_code"] == "110006"
    assert second.dialogue_state["slots"]["fee_type"] == "托管费"
    assert env.intent_calls[-1]["user"] == "那托管费呢？"
    prompt = env.rewrite_calls[-1]["messages"][1]["content"]
    assert '"fund_code": "110006"' in prompt
    assert env.embed_calls[-1].startswith("易方达货币A的托管费")


def test_rewrite_exception_falls_back_to_normalized_question_end_to_end(env):
    raw = "易方达同埋蓝筹A管理废几多"
    normalized = "易方达货币A和易方达蓝筹精选混合A的管理费是多少？"
    env.intent_response = {
        "intent": "product_qa",
        "normalized_question": normalized,
        "slots": {},
        "emotion": "neutral",
        "confidence": 0.8,
        "normalization_reason": "dialect",
    }
    env.rewrite_exc = TimeoutError("rewrite timeout")

    result = answer_question(raw)
    assert result.rewritten_query == normalized
    assert env.embed_calls[0] == normalized


class _RecordingTrace(observability.Trace):
    def __init__(self):
        super().__init__()
        self.trace_id = "trace-recording"
        self.metadata: dict = {}
        self.finished_metadata: dict = {}

    @property
    def enabled(self):
        return False

    def set_metadata(self, **values):
        self.metadata.update(values)

    def span(self, *args, **kwargs):
        return observability.Span()

    def finish(self, *, output=None, metadata=None, level=None, status_message=None):
        self.metadata.update(metadata or {})
        self.finished_metadata = dict(self.metadata)


def test_trace_metadata_records_raw_normalized_rewrite_reason_and_skip(env, monkeypatch):
    trace = _RecordingTrace()
    monkeypatch.setattr(observability, "start_trace", lambda **kwargs: trace)
    raw = "呢只蓝筹A管理废几多？"
    normalized = "易方达蓝筹精选混合A的管理费是多少？"
    env.intent_response = {
        "intent": "product_qa",
        "normalized_question": normalized,
        "slots": {"fund_code": "005827", "fee_type": "管理费"},
        "emotion": "neutral",
        "confidence": 0.95,
        "normalization_reason": "dialect",
    }
    env.rewrite_response = normalized

    answer_question(raw, conversation_id="conv-meta-rewrite")
    meta = trace.finished_metadata
    assert meta["raw_question"] == raw
    assert meta["normalized_question"] == normalized
    assert meta["rewritten_query"] == normalized
    assert meta["rewrite_reason"] == "dialect"
    assert meta["rewrite_skipped"] is False

    trace2 = _RecordingTrace()
    monkeypatch.setattr(observability, "start_trace", lambda **kwargs: trace2)
    handoff = answer_question("帮我转人工", conversation_id="conv-handoff-meta")
    assert handoff.handoff_requested is True
    assert trace2.finished_metadata["raw_question"] == "帮我转人工"
    assert trace2.finished_metadata["normalized_question"] == "帮我转人工"
    assert trace2.finished_metadata["rewritten_query"] == "帮我转人工"
    assert trace2.finished_metadata["rewrite_reason"] == "fallback"
    assert trace2.finished_metadata["rewrite_skipped"] is True


def test_programmatic_rewritten_query_is_nonempty_on_short_normalized_input(env):
    env.intent_response = {
        "intent": "product_qa",
        "normalized_question": "管理费呢？",
        "slots": {"fund_code": "110006", "fee_type": "管理费"},
        "emotion": "neutral",
        "confidence": 0.7,
    }
    env.rewrite_response = "管理费是多少？"
    result = answer_question("呢个呢？")
    # Slot completion supplies the catalog product deterministically.
    assert result.rewritten_query == "易方达货币市场基金的管理费是多少？"
    assert result.rewritten_query
