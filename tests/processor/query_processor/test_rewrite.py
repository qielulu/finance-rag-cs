"""Offline tests for always-on bounded fast query rewriting."""

from __future__ import annotations

import time

from processor.query_processor.nodes import b_rewrite
from processor.query_processor.prompts.rewrite_prompt import build_rewrite_user


HISTORY = [
    {"role": "user", "content": "易方达货币A的管理费和托管费是多少？"},
    {"role": "assistant", "content": "管理费为0.15%，托管费为0.05%[1]。"},
]
SLOTS = {
    "product_name": "易方达货币A",
    "fund_code": "110006",
    "share_class": "A",
    "fee_type": "管理费",
}


class _Chat:
    def __init__(self, result="", exc=None, delay=0.0):
        self.result = result
        self.exc = exc
        self.delay = delay
        self.calls: list[dict] = []

    def __call__(self, messages, **kwargs):
        if self.delay:
            time.sleep(self.delay)
        self.calls.append({"messages": messages, **kwargs})
        if self.exc is not None:
            raise self.exc
        return self.result


def test_no_history_still_calls_light_rewrite_and_returns_nonempty(monkeypatch):
    fake = _Chat("易方达蓝筹精选混合A的管理费是多少？")
    monkeypatch.setattr(b_rewrite, "chat", fake)
    rewritten, fell_back = b_rewrite.rewrite_question(
        "易方达蓝筹精选混合A的管理费是多少？",
        [],
        slots={"fund_code": "005827", "fee_type": "管理费"},
    )
    assert rewritten == "易方达蓝筹精选混合A的管理费是多少？"
    assert fell_back is False
    assert len(fake.calls) == 1
    call = fake.calls[0]
    assert call["model"] == "qwen3.8-flash"
    assert call["temperature"] == 0.0
    assert call["max_tokens"] == b_rewrite.REWRITE_MAX_TOKENS
    assert call["timeout"] == b_rewrite.REWRITE_TIMEOUT_SECONDS
    assert b_rewrite.REWRITE_TIMEOUT_SECONDS <= 2.0


def test_multi_turn_prompt_includes_history_slots_and_selected_products(monkeypatch):
    fake = _Chat("易方达货币A的托管费是多少？")
    monkeypatch.setattr(b_rewrite, "chat", fake)
    rewritten, fell_back = b_rewrite.rewrite_question(
        "那托管费呢？",
        HISTORY,
        slots=SLOTS,
        selected_products=["110006"],
    )
    assert rewritten == "易方达货币A的托管费是多少？"
    assert fell_back is False
    user = fake.calls[0]["messages"][1]["content"]
    assert "【对话历史】" in user
    assert "用户：易方达货币A的管理费和托管费是多少？" in user
    assert "【已知槽位】" in user and '"fund_code": "110006"' in user
    assert '["110006"]' in user
    assert "【规范化后的最新问题】\n那托管费呢？" in user


def test_single_turn_slot_completion_adds_known_product_without_new_facts(monkeypatch):
    monkeypatch.setattr(b_rewrite, "chat", _Chat("管理费是多少？"))
    rewritten, fell_back = b_rewrite.rewrite_question(
        "管理费是多少？",
        [],
        slots={"fund_code": "110006", "fee_type": "管理费"},
    )
    assert rewritten == "易方达货币市场基金的管理费是多少？"
    assert fell_back is False


def test_empty_overlong_exception_and_semantic_mismatch_fall_back(monkeypatch):
    normalized = "易方达货币A的管理费不能超过多少？"
    cases = [
        _Chat("   "),
        _Chat("问" * (b_rewrite.MAX_REWRITE_CHARS + 1)),
        _Chat(exc=RuntimeError("timeout")),
        _Chat("易方达货币A的管理费上限是多少？"),  # drops negation
        _Chat("易方达货币A的管理费是0.15%吗？"),  # adds unsupported number
    ]
    for fake in cases:
        monkeypatch.setattr(b_rewrite, "chat", fake)
        assert b_rewrite.rewrite_question(
            normalized,
            [],
            slots={"fund_code": "110006"},
        ) == (normalized, True)


def test_rewrite_preserves_numbers_negation_and_catalog_product(monkeypatch):
    normalized = "易方达货币A的管理费不高于0.2%吗？"
    candidate = "请问易方达货币A的管理费是否不高于0.2%？"
    monkeypatch.setattr(b_rewrite, "chat", _Chat(candidate))
    rewritten, fell_back = b_rewrite.rewrite_question(
        normalized,
        [],
        slots={"fund_code": "110006"},
    )
    assert rewritten == candidate
    assert fell_back is False


def test_run_emits_meta_and_tracks_single_turn_reason(monkeypatch):
    monkeypatch.setattr(b_rewrite, "chat", _Chat("易方达货币A的管理费是多少？"))
    emitted: list[dict] = []
    monkeypatch.setattr(
        b_rewrite,
        "emit_meta",
        lambda **kw: emitted.append({"type": "meta", **kw}) or True,
    )
    update = b_rewrite.run(
        {
            "raw_question": "易方达货币A管理费几多？",
            "question": "易方达货币A的管理费是多少？",
            "normalized_question": "易方达货币A的管理费是多少？",
            "intent": "product_qa",
            "history": [],
            "slots": {"fund_code": "110006"},
            "selected_products": [],
            "normalization_reason": "dialect",
            "warnings": [],
        }
    )
    assert update["rewritten_query"] == "易方达货币A的管理费是多少？"
    assert update["rewrite_reason"] == "dialect"
    assert update["rewrite_skipped"] is False
    assert emitted == [
        {
            "type": "meta",
            "intent": "product_qa",
            "rewritten_query": "易方达货币A的管理费是多少？",
            "refused": False,
        }
    ]


def test_timeout_falls_back_immediately_to_normalized_question(monkeypatch):
    monkeypatch.setattr(b_rewrite, "REWRITE_TIMEOUT_SECONDS", 0.03)
    monkeypatch.setattr(b_rewrite, "REWRITE_PREFETCH_GRACE_SECONDS", 0.005)
    monkeypatch.setattr(b_rewrite, "chat", _Chat("迟到结果", delay=0.3))
    monkeypatch.setattr(b_rewrite, "_prefetch_embedding", lambda query: None)
    started = time.perf_counter()
    update = b_rewrite.run(
        {
            "raw_question": "蓝筹A管理废几多",
            "question": "蓝筹A管理费是多少？",
            "normalized_question": "蓝筹A管理费是多少？",
            "intent": "product_qa",
            "history": [],
            "slots": {},
            "warnings": [],
        }
    )
    elapsed = time.perf_counter() - started
    assert elapsed < 0.15
    assert update["rewritten_query"] == "蓝筹A管理费是多少？"
    assert update["rewrite_reason"] == "fallback"
    assert "rewrite_fallback" in update["warnings"]


def test_timeout_fallback_keeps_resolved_product_and_fee_slots(monkeypatch):
    monkeypatch.setattr(b_rewrite, "REWRITE_TIMEOUT_SECONDS", 0.03)
    monkeypatch.setattr(b_rewrite, "REWRITE_PREFETCH_GRACE_SECONDS", 0.005)
    monkeypatch.setattr(b_rewrite, "chat", _Chat("迟到结果", delay=0.3))
    monkeypatch.setattr(b_rewrite, "_prefetch_embedding", lambda query: None)
    update = b_rewrite.run(
        {
            "raw_question": "那托管费呢？",
            "question": "托管费是多少？",
            "normalized_question": "托管费是多少？",
            "intent": "product_qa",
            "history": [
                {"role": "user", "content": "易方达蓝筹精选混合A的管理费是多少？"},
                {"role": "assistant", "content": "已有回答"},
            ],
            "slots": {"fund_code": "005827", "fee_type": "托管费"},
            "warnings": [],
        }
    )
    assert "易方达蓝筹精选混合型证券投资基金" in update["rewritten_query"]
    assert "托管费" in update["rewritten_query"]
    assert update["rewrite_reason"] == "fallback"
    assert "rewrite_fallback" in update["warnings"]


def test_build_rewrite_user_empty_history_is_explicit():
    user = build_rewrite_user(
        "易方达货币A的管理费是多少？",
        [],
        slots={"fund_code": "110006"},
        selected_products=["110006"],
    )
    assert "【对话历史】\n（空）" in user
    assert "【已知槽位】" in user
    assert "【持仓上下文】" in user
    assert "【规范化后的最新问题】" in user
