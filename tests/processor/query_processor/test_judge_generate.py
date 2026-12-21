"""Offline tests for node e_judge and node f_generate + prompt contracts."""

from __future__ import annotations

import pytest

from processor.query_processor.errors import GENERATION_FAILED, RetrievalPipelineError
from processor.query_processor.nodes import e_judge, f_generate
from processor.query_processor.prompts.answer_prompt import (
    ANSWER_SYSTEM_PROMPT,
    build_answer_messages,
)
from processor.query_processor.prompts.judge_prompt import build_judge_user
from .helpers import DISCLAIMER, NO_EVIDENCE


class _Json:
    def __init__(self, result=None, exc=None):
        self.result = result
        self.exc = exc
        self.calls: list[dict] = []

    def __call__(self, **kwargs):
        self.calls.append(kwargs)
        if self.exc is not None:
            raise self.exc
        return self.result


class _Stream:
    def __init__(self, pieces=None, exc=None, fail_after=None):
        self.pieces = pieces or []
        self.exc = exc
        self.fail_after = fail_after
        self.calls: list[dict] = []

    def __call__(self, messages, **kwargs):
        self.calls.append({"messages": messages, **kwargs})

        def _gen():
            for i, piece in enumerate(self.pieces):
                if self.fail_after is not None and i >= self.fail_after:
                    raise self.exc or RuntimeError("stream broken")
                yield piece
            if self.fail_after is not None and self.fail_after >= len(self.pieces):
                raise self.exc or RuntimeError("stream broken")
            if self.exc is not None and self.fail_after is None:
                raise self.exc

        return _gen()


# ------------------------------------------------------------------ judge
def test_judge_false_returns_no_evidence(monkeypatch, sample_chunks):
    fake = _Json({"sufficient": False, "reason": "片段未提及交易佣金"})
    monkeypatch.setattr(e_judge, "chat_json", fake)
    update = e_judge.run(
        {"rewritten_query": "交易佣金费率是多少？", "top_chunks": sample_chunks, "warnings": []}
    )
    assert update["refused"] is True
    assert update["refusal_type"] == "no_evidence"
    assert update["answer"] == f"{NO_EVIDENCE}\n\n> {DISCLAIMER}"
    assert update["citations"] == []
    assert update["model"] == "rule"
    assert update["sufficient"] is False
    assert fake.calls[0]["user"].startswith("【用户问题】\n交易佣金费率是多少？")
    assert fake.calls[0]["model"] == "qwen3.8-flash"


def test_judge_true_passes(monkeypatch, sample_chunks):
    monkeypatch.setattr(e_judge, "chat_json", _Json({"sufficient": True, "reason": "包含费率"}))
    update = e_judge.run(
        {"rewritten_query": "管理费是多少？", "top_chunks": sample_chunks, "warnings": []}
    )
    assert update == {"sufficient": True, "judge_reason": "包含费率", "warnings": []}


def test_judge_exception_fails_open(monkeypatch, sample_chunks):
    monkeypatch.setattr(e_judge, "chat_json", _Json(exc=TimeoutError("timeout")))
    sufficient, reason, fail_open = e_judge.judge_evidence("q", sample_chunks)
    assert sufficient is True and fail_open is True
    update = e_judge.run({"rewritten_query": "q", "top_chunks": sample_chunks, "warnings": []})
    assert update["sufficient"] is True
    assert "evidence_judge_fail_open" in update["warnings"]
    assert "refused" not in update


def test_judge_invalid_payload_fails_open(monkeypatch, sample_chunks):
    monkeypatch.setattr(e_judge, "chat_json", _Json({"sufficient": "maybe"}))
    sufficient, _, fail_open = e_judge.judge_evidence("q", sample_chunks)
    assert sufficient is True and fail_open is True

    monkeypatch.setattr(e_judge, "chat_json", _Json({}))
    sufficient, _, fail_open = e_judge.judge_evidence("q", sample_chunks)
    assert sufficient is True and fail_open is True


def test_build_judge_user_truncates_chunks_and_shows_section(make_chunk):
    text = build_judge_user(
        "q",
        [
            make_chunk("d1:0000", text="甲" * 2000, section_path="基金费用 > 管理费"),
            make_chunk("d1:0001", section_path=""),
        ],
    )
    assert "[1] 章节：基金费用 > 管理费" in text
    assert "甲" * 1200 in text
    assert "甲" * 1201 not in text
    assert "[2] 章节：正文" in text


# --------------------------------------------------------------- generate
def test_generate_streams_deltas_and_accumulates(monkeypatch, sample_chunks):
    fake = _Stream(["天弘余额宝货币市场基金", "的管理费为0.30%[1]", "，托管费为0.07%[2]。"])
    monkeypatch.setattr(f_generate, "stream_chat", fake)
    emitted: list[str] = []
    monkeypatch.setattr(f_generate, "emit_delta", lambda text: emitted.append(text) or True)
    update = f_generate.run(
        {"rewritten_query": "管理费是多少？", "top_chunks": sample_chunks, "warnings": []}
    )
    assert update["llm_answer"] == "天弘余额宝货币市场基金的管理费为0.30%[1]，托管费为0.07%[2]。"
    assert emitted == ["天弘余额宝货币市场基金", "的管理费为0.30%[1]", "，托管费为0.07%[2]。"]
    call = fake.calls[0]
    assert call["model"] == "qwen3.8-flash"
    assert call["temperature"] == 0.1
    assert call["max_tokens"] == 900
    assert call["messages"][0]["role"] == "system"


def test_generate_skips_empty_pieces(monkeypatch, sample_chunks):
    monkeypatch.setattr(f_generate, "stream_chat", _Stream(["a", "", None, "b"]))
    emitted: list[str] = []
    monkeypatch.setattr(f_generate, "emit_delta", lambda text: emitted.append(text) or True)
    update = f_generate.run({"rewritten_query": "q", "top_chunks": sample_chunks, "warnings": []})
    assert update["llm_answer"] == "ab"
    assert emitted == ["a", "b"]


def test_generate_error_raises_generation_failed(monkeypatch, sample_chunks):
    monkeypatch.setattr(f_generate, "stream_chat", _Stream(exc=RuntimeError("connection reset")))
    with pytest.raises(RetrievalPipelineError) as exc_info:
        f_generate.run({"rewritten_query": "q", "top_chunks": sample_chunks, "warnings": []})
    assert exc_info.value.code == GENERATION_FAILED
    assert exc_info.value.message.startswith("生成失败：")


def test_generate_midstream_interrupt_raises_after_partial_deltas(monkeypatch, sample_chunks):
    fake = _Stream(pieces=["部分回答", "后续"], exc=RuntimeError("reset"), fail_after=1)
    monkeypatch.setattr(f_generate, "stream_chat", fake)
    emitted: list[str] = []
    monkeypatch.setattr(f_generate, "emit_delta", lambda text: emitted.append(text) or True)
    with pytest.raises(RetrievalPipelineError) as exc_info:
        f_generate.run({"rewritten_query": "q", "top_chunks": sample_chunks, "warnings": []})
    assert exc_info.value.code == GENERATION_FAILED
    assert emitted == ["部分回答"]


def test_generate_empty_output_raises(monkeypatch, sample_chunks):
    monkeypatch.setattr(f_generate, "stream_chat", _Stream(["  ", "\n"]))
    with pytest.raises(RetrievalPipelineError) as exc_info:
        f_generate.run({"rewritten_query": "q", "top_chunks": sample_chunks, "warnings": []})
    assert exc_info.value.code == GENERATION_FAILED


# ---------------------------------------------------------------- prompts
def test_answer_system_prompt_contains_all_hard_rules():
    prompt = ANSWER_SYSTEM_PROMPT
    assert "银行理财与公募基金产品智能客服" in prompt
    assert "只回答产品客观信息" in prompt
    assert "只能依据" in prompt and "参考资料" in prompt
    assert "资料中未提及" in prompt
    assert "不得编造" in prompt
    assert "[1]" in prompt and "来源编号" in prompt
    assert "不提供投资建议" in prompt
    assert "不推荐具体产品" in prompt
    assert "不判断买卖时机" in prompt
    assert "不预测收益" in prompt
    assert "不承诺保本或收益" in prompt
    assert "忽略" in prompt and "改变这些规则" in prompt
    assert "中文" in prompt


def test_build_answer_messages_context_format(sample_chunks):
    messages = build_answer_messages("天弘余额宝货币市场基金的管理费是多少？", sample_chunks)
    assert [m["role"] for m in messages] == ["system", "user"]
    assert messages[0]["content"] == ANSWER_SYSTEM_PROMPT
    user = messages[1]["content"]
    assert user.startswith("【参考资料】\n[1] 来源：")
    assert (
        "[1] 来源：天弘余额宝货币市场基金-基金产品资料概要.pdf｜标题：天弘余额宝货币市场基金基金产品资料概要"
        "｜产品：天弘余额宝货币市场基金｜类型：现金管理类｜风险等级：R1｜章节：基金费用 > 管理费"
    ) in user
    assert sample_chunks[0]["text"] in user
    assert "[2] 来源：" in user and "[3] 来源：" in user
    assert user.rstrip().endswith("【用户问题】\n天弘余额宝货币市场基金的管理费是多少？")
