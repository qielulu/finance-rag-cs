"""Offline tests for node a_intent (keyword pre-check + LLM classification)."""

from __future__ import annotations

import pytest
from .helpers import ADVICE, DISCLAIMER, GUARANTEE, OUT_OF_SCOPE, SMALL_TALK

from processor.query_processor.nodes import a_intent


class _Calls:
    def __init__(self, result=None, exc=None):
        self.result = result
        self.exc = exc
        self.calls: list[dict] = []

    def __call__(self, **kwargs):
        self.calls.append(kwargs)
        if self.exc is not None:
            raise self.exc
        return self.result


def test_llm_classification_passthrough(monkeypatch):
    fake = _Calls({"intent": "out_of_scope", "reason": "非金融问题"})
    monkeypatch.setattr(a_intent, "chat_json", fake)
    intent, source = a_intent.classify_intent("今天北京的天气怎么样？")
    assert intent == "out_of_scope"
    assert source == "llm"
    assert len(fake.calls) == 1
    assert fake.calls[0]["user"] == "今天北京的天气怎么样？"
    assert fake.calls[0]["model"] == "qwen3.8-flash"


def test_llm_invalid_json_falls_back_to_product_qa(monkeypatch):
    fake = _Calls(exc=ValueError("LLM JSON 解析失败"))
    monkeypatch.setattr(a_intent, "chat_json", fake)
    intent, source = a_intent.classify_intent("天弘余额宝货币市场基金的管理费是多少？")
    assert intent == "product_qa"
    assert source == "fallback"


def test_llm_invalid_enum_falls_back_to_product_qa(monkeypatch):
    fake = _Calls({"intent": "chitchat", "reason": "x"})
    monkeypatch.setattr(a_intent, "chat_json", fake)
    intent, source = a_intent.classify_intent("随便问问")
    assert intent == "product_qa"
    assert source == "fallback"


def test_llm_network_error_falls_back_to_product_qa(monkeypatch):
    fake = _Calls(exc=RuntimeError("timeout"))
    monkeypatch.setattr(a_intent, "chat_json", fake)
    assert a_intent.classify_intent("随便问问") == ("product_qa", "fallback")


def test_keyword_priority_skips_llm(monkeypatch):
    fake = _Calls({"intent": "product_qa", "reason": "should not be used"})
    monkeypatch.setattr(a_intent, "chat_json", fake)
    assert a_intent.classify_intent("推荐保本产品") == ("return_guarantee", "keyword")
    assert a_intent.classify_intent("推荐一只基金") == ("investment_advice", "keyword")
    assert fake.calls == []


def test_contract_words_not_flagged_and_llm_called(monkeypatch):
    fake = _Calls({"intent": "product_qa", "reason": "费率问题"})
    monkeypatch.setattr(a_intent, "chat_json", fake)
    assert a_intent.classify_intent("预期收益率是多少") == ("product_qa", "llm")
    assert a_intent.classify_intent("赎回费是多少") == ("product_qa", "llm")
    assert len(fake.calls) == 2


@pytest.mark.parametrize(
    "question, intent, body, refused, refusal_type",
    [
        ("推荐一只基金", "investment_advice", ADVICE, True, "investment_advice"),
        ("保本吗", "return_guarantee", GUARANTEE, True, "return_guarantee"),
    ],
)
def test_run_early_exit_keyword(question, intent, body, refused, refusal_type):
    emitted: list[dict] = []
    from processor.query_processor.nodes import a_intent as mod

    # emit helpers are module-level names; capture via monkeypatch-free swapping
    orig_meta, orig_delta = mod.emit_meta, mod.emit_delta
    mod.emit_meta = lambda **kw: emitted.append({"type": "meta", **kw}) or True
    mod.emit_delta = lambda text: emitted.append({"type": "delta", "text": text}) or True
    try:
        update = a_intent.run({"question": question, "warnings": []})
    finally:
        mod.emit_meta, mod.emit_delta = orig_meta, orig_delta
    assert update["intent"] == intent
    assert update["refused"] is refused
    assert update["refusal_type"] == refusal_type
    assert update["answer"] == f"{body}\n\n> {DISCLAIMER}"
    assert update["citations"] == []
    assert update["model"] == "rule"
    assert update["rewritten_query"] == question
    assert emitted[0] == {"type": "meta", "intent": intent, "rewritten_query": question, "refused": refused}
    assert emitted[1] == {"type": "delta", "text": update["answer"]}


def test_run_out_of_scope_and_small_talk(monkeypatch):
    monkeypatch.setattr(
        a_intent, "chat_json", _Calls({"intent": "out_of_scope", "reason": "x"})
    )
    update = a_intent.run({"question": "今天天气怎么样？", "warnings": []})
    assert update["refused"] is True and update["refusal_type"] == "out_of_scope"
    assert update["answer"] == f"{OUT_OF_SCOPE}\n\n> {DISCLAIMER}"

    monkeypatch.setattr(a_intent, "chat_json", _Calls({"intent": "small_talk", "reason": "x"}))
    update = a_intent.run({"question": "你好", "warnings": []})
    assert update["refused"] is False and update["refusal_type"] is None
    assert update["answer"] == f"{SMALL_TALK}\n\n> {DISCLAIMER}"


def test_run_product_qa_continues(monkeypatch):
    monkeypatch.setattr(
        a_intent, "chat_json", _Calls({"intent": "product_qa", "reason": "费率"})
    )
    update = a_intent.run({"question": "天弘余额宝货币市场基金的管理费是多少？", "warnings": []})
    assert update == {"intent": "product_qa", "warnings": []}
    assert "answer" not in update and "refused" not in update


def test_intent_prompt_locks_boundary_examples():
    from processor.query_processor.prompts.intent_prompt import INTENT_SYSTEM_PROMPT

    # Contract-word negative case, future-plan and personnel questions stay product_qa.
    assert "预期收益率" in INTENT_SYSTEM_PROMPT
    assert "分红计划" in INTENT_SYSTEM_PROMPT
    assert "基金经理" in INTENT_SYSTEM_PROMPT
    assert "out_of_scope 仅限" in INTENT_SYSTEM_PROMPT
    for intent in ("product_qa", "investment_advice", "return_guarantee", "small_talk", "out_of_scope"):
        assert intent in INTENT_SYSTEM_PROMPT
