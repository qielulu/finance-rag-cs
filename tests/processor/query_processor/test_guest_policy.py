from __future__ import annotations

import pytest

from processor.query_processor import observability, service
from processor.query_processor.compliance import LOGIN_REQUIRED_TEXT
from processor.query_processor.models import AnswerResult


LOGIN_TEXT = "登录后可使用天气查询、通用问答与闲聊等更多功能。请点击“去登录”继续。"
QUESTION_BY_INTENT = {
    "weather": "明天深圳的天气怎么样？",
    "general_qa": "量子纠缠是什么？",
    "small_talk": "你好，你是谁？",
}


def _intent_response(intent: str, normalized: str) -> dict:
    return {
        "intent": intent,
        "normalized_question": normalized,
        "slots": {},
        "emotion": "neutral",
        "confidence": 0.91,
        "normalization_reason": "none",
        "reason": "guest-policy-test",
    }


class _CapturedSpan:
    def update(self, **_kwargs) -> None:
        pass

    def end(self, **_kwargs) -> None:
        pass


class _CapturedTrace:
    trace_id = None

    def __init__(self) -> None:
        self.metadata: dict = {"login_required": False}
        self.final_metadata: dict = {}

    def span(self, *_args, **_kwargs):
        return _CapturedSpan()

    def set_metadata(self, **values) -> None:
        self.metadata.update(values)

    def finish(self, *, metadata=None, **_kwargs) -> None:
        if metadata:
            self.final_metadata.update(metadata)
            self.metadata.update(metadata)

    def finish_error(self, *_args, **_kwargs) -> None:
        pass


def test_guest_product_qa_keeps_rag_normal(env):
    normalized = "易方达蓝筹精选混合A的管理费是多少？"
    env.intent_response = _intent_response("product_qa", normalized)

    events = list(
        service.stream_answer(
            "呢只蓝筹A管理废几多？",
            is_authenticated=False,
            user_id="guest:test",
        )
    )
    result = events[-1]["result"]

    assert result.intent == "product_qa"
    assert result.answer_source == "kb"
    assert result.login_required is False
    assert result.refused is False
    assert result.citations
    assert env.rewrite_calls
    assert env.embed_calls
    assert env.stream_calls
    assert LOGIN_TEXT not in result.answer


@pytest.mark.parametrize("intent", ["weather", "general_qa", "small_talk"])
def test_guest_direct_intents_short_circuit_before_rewrite_or_answer_nodes(env, intent):
    normalized = QUESTION_BY_INTENT[intent]
    env.intent_response = _intent_response(intent, normalized)

    events = list(
        service.stream_answer(
            normalized,
            is_authenticated=False,
            user_id="guest:test",
            web_search=True,
        )
    )
    result = events[-1]["result"]

    assert [event["type"] for event in events] == ["meta", "delta", "done"]
    assert events[1]["text"] == LOGIN_REQUIRED_TEXT
    assert all(event["type"] != "error" for event in events)
    assert result.answer == LOGIN_REQUIRED_TEXT
    assert result.answer_source == "login_required"
    assert result.login_required is True
    assert result.refused is False
    assert result.refusal_type is None
    assert result.citations == []
    assert result.model == "rule"
    assert result.intent == intent
    assert result.rewritten_query == normalized
    assert result.handoff_suggested is False
    assert result.handoff_requested is False

    assert len(env.intent_calls) == 1
    assert env.rewrite_calls == []
    assert env.weather_calls == []
    assert env.stream_calls == []
    assert env.web_search_calls == []
    assert env.embed_calls == []
    assert env.rerank_calls == []
    assert env.judge_calls == []


def test_guest_weather_clarification_shortcut_is_also_gated(env):
    events = list(
        service.stream_answer(
            "今天天气怎么样？",
            is_authenticated=False,
            user_id="guest:test",
        )
    )
    result = events[-1]["result"]

    assert [event["type"] for event in events] == ["meta", "delta", "done"]
    assert events[1]["text"] == LOGIN_REQUIRED_TEXT
    assert result.intent == "weather"
    assert result.answer == LOGIN_REQUIRED_TEXT
    assert result.answer_source == "login_required"
    assert result.login_required is True
    assert result.refused is False
    assert result.rewritten_query == "今天天气怎么样？"
    assert env.weather_calls == []
    assert env.rewrite_calls == []
    assert env.stream_calls == []
    assert env.web_search_calls == []


@pytest.mark.parametrize("user_id", ["user", "user2", "admin"])
@pytest.mark.parametrize("intent", ["weather", "general_qa", "small_talk"])
def test_authenticated_direct_intents_keep_normal_paths(env, user_id, intent):
    normalized = QUESTION_BY_INTENT[intent]
    env.intent_response = _intent_response(intent, normalized)

    result = service.answer_question(
        normalized,
        user_id=user_id,
        is_authenticated=True,
    )

    assert result.intent == intent
    assert result.login_required is False
    assert result.answer_source == ("weather" if intent == "weather" else "general")
    assert LOGIN_TEXT not in result.answer
    assert len(env.rewrite_calls) == 1
    if intent == "weather":
        assert len(env.weather_calls) == 1
        assert env.stream_calls == []
    else:
        assert env.weather_calls == []
        assert env.stream_calls


@pytest.mark.parametrize(
    "intent,question",
    [
        ("investment_advice", "您觉得现在适合投资吗？"),
        ("return_guarantee", "这个产品未来一定不会亏损吗？"),
    ],
)
def test_guest_refusal_intents_remain_standard_refusals(env, intent, question):
    env.intent_response = _intent_response(intent, question)

    result = service.answer_question(question, is_authenticated=False)

    assert result.intent == intent
    assert result.refused is True
    assert result.refusal_type == intent
    assert result.answer_source == "refusal"
    assert result.login_required is False
    assert result.citations == []
    assert LOGIN_TEXT not in result.answer


def test_guest_no_evidence_remains_no_evidence_refusal(env):
    normalized = "易方达蓝筹精选混合A的某条不存在的条款是什么？"
    env.intent_response = _intent_response("product_qa", normalized)
    env.judge_response = {"sufficient": False, "reason": "无可靠依据"}

    result = service.answer_question(normalized, is_authenticated=False)

    assert result.refused is True
    assert result.refusal_type == "no_evidence"
    assert result.answer_source == "refusal"
    assert result.login_required is False
    assert result.citations == []
    assert LOGIN_TEXT not in result.answer


def test_guest_handoff_shortcut_is_not_replaced_by_capability_gate(env):
    del env
    result = service.answer_question("我要转人工", is_authenticated=False)

    assert result.intent == "handoff"
    assert result.answer_source == "handoff"
    assert result.handoff_requested is True
    assert result.login_required is False
    assert result.refused is False
    assert result.citations == []


def test_answer_result_login_required_defaults_false_for_compatibility():
    result = AnswerResult(
        answer="answer",
        refused=False,
        refusal_type=None,
        citations=[],
        rewritten_query="question",
        intent="product_qa",
        trace_id=None,
        latency_ms=0,
        model="rule",
    )
    assert result.answer_source == "kb"
    assert result.login_required is False


def test_langfuse_metadata_tracks_login_required_and_rewrite_skip(env, monkeypatch):
    traces: list[_CapturedTrace] = []

    def start_trace(**_kwargs):
        trace = _CapturedTrace()
        traces.append(trace)
        return trace

    monkeypatch.setattr(observability, "start_trace", start_trace)
    normalized = QUESTION_BY_INTENT["weather"]
    env.intent_response = _intent_response("weather", normalized)

    list(service.stream_answer(normalized, is_authenticated=False))
    list(service.stream_answer(normalized, is_authenticated=True, user_id="user"))

    assert traces[0].metadata["login_required"] is True
    assert traces[0].metadata["answer_source"] == "login_required"
    assert traces[0].metadata["rewrite_skipped"] is True
    assert traces[1].metadata["login_required"] is False
    assert traces[1].final_metadata["login_required"] is False
