"""Offline tests for node b_rewrite (multi-turn rewriting)."""

from __future__ import annotations

from processor.query_processor.nodes import b_rewrite
from processor.query_processor.prompts.rewrite_prompt import build_rewrite_user


HISTORY = [
    {"role": "user", "content": "天弘余额宝货币市场基金的管理费和托管费是多少？"},
    {"role": "assistant", "content": "管理费为0.30%，托管费为0.07%[1]。"},
]


class _Chat:
    def __init__(self, result="", exc=None):
        self.result = result
        self.exc = exc
        self.calls: list[dict] = []

    def __call__(self, messages, **kwargs):
        self.calls.append({"messages": messages, **kwargs})
        if self.exc is not None:
            raise self.exc
        return self.result


def test_no_history_does_not_call_llm(monkeypatch):
    fake = _Chat("should not be called")
    monkeypatch.setattr(b_rewrite, "chat", fake)
    rewritten, fell_back = b_rewrite.rewrite_question("它的赎回费呢？", [])
    assert rewritten == "它的赎回费呢？"
    assert fell_back is False
    assert fake.calls == []


def test_normal_rewrite_passthrough(monkeypatch):
    fake = _Chat("  天弘余额宝货币市场基金的赎回费是多少？ \n")
    monkeypatch.setattr(b_rewrite, "chat", fake)
    rewritten, fell_back = b_rewrite.rewrite_question("它的赎回费呢？", HISTORY)
    assert rewritten == "天弘余额宝货币市场基金的赎回费是多少？"
    assert fell_back is False
    assert len(fake.calls) == 1
    call = fake.calls[0]
    assert call["model"] == "qwen3.8-flash"
    assert call["temperature"] == 0.0
    assert call["timeout"] == 20
    system_msg, user_msg = call["messages"]
    assert system_msg["role"] == "system"
    assert "独立完整" in system_msg["content"]
    assert "它的赎回费呢？" in user_msg["content"]
    assert "天弘余额宝货币市场基金的管理费和托管费是多少？" in user_msg["content"]


def test_empty_rewrite_falls_back(monkeypatch):
    monkeypatch.setattr(b_rewrite, "chat", _Chat("   \n"))
    assert b_rewrite.rewrite_question("它的赎回费呢？", HISTORY) == ("它的赎回费呢？", True)


def test_overlong_rewrite_falls_back(monkeypatch):
    monkeypatch.setattr(b_rewrite, "chat", _Chat("长" * 501))
    assert b_rewrite.rewrite_question("它的赎回费呢？", HISTORY) == ("它的赎回费呢？", True)


def test_exception_falls_back(monkeypatch):
    monkeypatch.setattr(b_rewrite, "chat", _Chat(exc=RuntimeError("timeout")))
    assert b_rewrite.rewrite_question("它的赎回费呢？", HISTORY) == ("它的赎回费呢？", True)


def test_exactly_500_chars_is_accepted(monkeypatch):
    text = "问" * 500
    monkeypatch.setattr(b_rewrite, "chat", _Chat(text))
    assert b_rewrite.rewrite_question("问题", HISTORY) == (text, False)


def test_run_emits_meta_with_rewritten_query(monkeypatch):
    fake = _Chat("天弘余额宝货币市场基金的赎回费是多少？")
    monkeypatch.setattr(b_rewrite, "chat", fake)
    emitted: list[dict] = []
    monkeypatch.setattr(
        b_rewrite,
        "emit_meta",
        lambda **kw: emitted.append({"type": "meta", **kw}) or True,
    )
    update = b_rewrite.run({"question": "它的赎回费呢？", "history": HISTORY, "warnings": []})
    assert update["rewritten_query"] == "天弘余额宝货币市场基金的赎回费是多少？"
    assert update["intent"] == "product_qa"
    assert update["warnings"] == []
    assert emitted == [
        {
            "type": "meta",
            "intent": "product_qa",
            "rewritten_query": "天弘余额宝货币市场基金的赎回费是多少？",
            "refused": False,
        }
    ]


def test_run_without_history_skips_llm_and_adds_warning_on_fallback(monkeypatch):
    fake = _Chat(exc=RuntimeError("boom"))
    monkeypatch.setattr(b_rewrite, "chat", fake)
    update = b_rewrite.run({"question": "管理费是多少？", "history": [], "warnings": []})
    assert update["rewritten_query"] == "管理费是多少？"
    assert fake.calls == []

    update = b_rewrite.run({"question": "它的赎回费呢？", "history": HISTORY, "warnings": []})
    assert update["rewritten_query"] == "它的赎回费呢？"
    assert "rewrite_fallback" in update["warnings"]


def test_build_rewrite_user_format():
    user = build_rewrite_user("它的赎回费呢？", HISTORY)
    assert "【对话历史】" in user
    assert "用户：天弘余额宝货币市场基金的管理费和托管费是多少？" in user
    assert "助手：管理费为0.30%，托管费为0.07%[1]。" in user
    assert "【最新问题】\n它的赎回费呢？" in user
