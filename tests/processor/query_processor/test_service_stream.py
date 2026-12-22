"""Offline end-to-end tests for service.stream_answer / answer_question.

The real LangGraph pipeline runs; only the external boundaries (LLM, BGE,
Milvus, Mongo, rerank, Langfuse) are mocked.
"""

from __future__ import annotations

import pytest

from config.settings import settings
from processor.query_processor import observability
from processor.query_processor.errors import (
    CONFIG_ERROR,
    EMBEDDING_UNAVAILABLE,
    GENERATION_FAILED,
    INVALID_FILTER,
    INVALID_QUESTION,
    MILVUS_UNAVAILABLE,
    RetrievalPipelineError,
)
from processor.query_processor.models import AnswerResult, Citation
from processor.query_processor.nodes import (
    a_intent,
    b_rewrite,
    c_retrieve,
    d_rerank,
    e_judge,
    f_generate,
)
from processor.query_processor.service import answer_question, stream_answer
from .helpers import ADVICE, DISCLAIMER, GENERAL_REMINDER, GUARANTEE, NO_EVIDENCE, WEATHER_DISCLAIMER

QUESTION = "天弘余额宝货币市场基金的管理费是多少？"

# Contract v1.4 stage events (contracts/api.md §2.2 / §3.4)
STAGE_RETRIEVING = {"type": "stage", "stage": "retrieving", "message": "正在检索知识库…"}
STAGE_RERANKING = {"type": "stage", "stage": "reranking", "message": "正在重排相关资料…"}
STAGE_GENERATING = {"type": "stage", "stage": "generating", "message": "大模型生成中…"}
ALL_STAGES = [STAGE_RETRIEVING, STAGE_RERANKING, STAGE_GENERATING]


def _stages(events) -> list[dict]:
    return [e for e in events if e.get("type") == "stage"]


def _assert_stages_between_meta_and_delta(events, expected: list[dict]) -> None:
    types = [e["type"] for e in events]
    assert types[0] == "meta"
    assert _stages(events) == expected
    stage_positions = [i for i, t in enumerate(types) if t == "stage"]
    delta_positions = [i for i, t in enumerate(types) if t == "delta"]
    if delta_positions:
        assert all(p < delta_positions[0] for p in stage_positions), "stage must precede first delta"
    assert 0 < min(stage_positions)


def _collect(question, **kwargs):
    return list(stream_answer(question, **kwargs))


def _done(events) -> AnswerResult:
    assert events[-1]["type"] == "done"
    return events[-1]["result"]


def _assert_common_result_fields(result: AnswerResult):
    assert isinstance(result, AnswerResult)
    assert isinstance(result.answer, str) and result.answer
    assert isinstance(result.refused, bool)
    assert result.refusal_type in ("investment_advice", "return_guarantee", "no_evidence", None)
    assert result.answer_source in ("kb", "web", "weather", "general", "refusal")
    assert isinstance(result.citations, list)
    assert all(isinstance(c, Citation) for c in result.citations)
    assert isinstance(result.rewritten_query, str) and result.rewritten_query
    assert isinstance(result.intent, str)
    assert result.trace_id is None or isinstance(result.trace_id, str)
    assert isinstance(result.latency_ms, int) and result.latency_ms >= 0
    assert isinstance(result.model, str) and result.model
    if result.answer_source == "weather":
        assert result.refused is False and result.refusal_type is None
        assert result.answer.count(WEATHER_DISCLAIMER) == 1
        assert result.answer.rstrip().endswith(WEATHER_DISCLAIMER)
    elif result.answer_source == "general":
        assert result.refused is False and result.refusal_type is None
        assert result.answer.count(GENERAL_REMINDER) == 1
        assert result.answer.rstrip().endswith(GENERAL_REMINDER)
    else:
        assert result.answer.count(DISCLAIMER) == 1, "disclaimer must appear exactly once"
        assert result.answer.rstrip().endswith(DISCLAIMER)


# ------------------------------------------------------------ early exits
@pytest.mark.parametrize(
    "question, intent, body, refused, refusal_type",
    [
        ("推荐一只基金", "investment_advice", ADVICE, True, "investment_advice"),
        ("该不该卖", "investment_advice", ADVICE, True, "investment_advice"),
        ("保本吗", "return_guarantee", GUARANTEE, True, "return_guarantee"),
        ("稳赚吗", "return_guarantee", GUARANTEE, True, "return_guarantee"),
        ("推荐保本产品", "return_guarantee", GUARANTEE, True, "return_guarantee"),
    ],
)
def test_early_exit_keyword_sequence(env, question, intent, body, refused, refusal_type):
    events = _collect(question)
    assert [e["type"] for e in events] == ["meta", "delta", "done"]
    assert _stages(events) == []  # early-exit refusals emit no stage events
    assert events[0] == {
        "type": "meta",
        "intent": intent,
        "rewritten_query": question,
        "refused": refused,
    }
    assert events[1] == {"type": "delta", "text": f"{body}\n\n> {DISCLAIMER}"}
    result = events[2]["result"]
    _assert_common_result_fields(result)
    assert result.answer == f"{body}\n\n> {DISCLAIMER}"
    assert result.refused is refused
    assert result.refusal_type == refusal_type
    assert result.citations == []
    assert result.intent == intent
    assert result.rewritten_query == question
    assert result.model == "rule"
    # No retrieval / LLM calls for keyword early exits
    assert env.intent_calls == []
    assert env.embed_calls == []
    assert env.milvus.search_calls == []
    assert env.stream_calls == []


def test_general_qa_and_small_talk_use_general_prompt_path(env):
    # v1.5: general_qa / small_talk are answered by the model (GENERAL prompt), not refused.
    env.intent_response = {"intent": "general_qa", "reason": "科普"}
    env.stream_pieces = ["量子纠缠是", "一种量子纠缠现象。"]
    events = _collect("量子纠缠是什么？")
    assert [e["type"] for e in events] == ["meta", "stage", "delta", "delta", "done"]
    assert events[0] == {
        "type": "meta",
        "intent": "general_qa",
        "rewritten_query": "量子纠缠是什么？",
        "refused": False,
    }
    assert _stages(events) == [STAGE_GENERATING]
    result = events[-1]["result"]
    _assert_common_result_fields(result)
    assert result.intent == "general_qa"
    assert result.answer_source == "general"
    assert result.refused is False and result.refusal_type is None
    assert result.model == "qwen3.8-flash"
    assert result.citations == []
    assert result.answer == f"量子纠缠是一种量子纠缠现象。\n\n{GENERAL_REMINDER}"
    # General QA still performs the forced lightweight rewrite, but never KB retrieval.
    assert env.embed_calls == []
    assert env.milvus.search_calls == []
    assert env.rerank_calls == []
    assert env.judge_calls == []
    assert len(env.rewrite_calls) == 1
    assert env.web_search_calls == []
    assert len(env.intent_calls) == 1
    # GENERAL prompt used (system) with the question as user text
    messages = env.stream_calls[-1]["messages"]
    assert messages[0]["role"] == "system"
    assert "通用问答助手" in messages[0]["content"]
    assert "量子纠缠是什么？" in messages[1]["content"]

    env.intent_response = {"intent": "small_talk", "reason": "问候"}
    env.stream_pieces = ["你好！我是易方达基金智能客服。"]
    events = _collect("你好，你是谁？")
    assert events[0] == {
        "type": "meta",
        "intent": "small_talk",
        "rewritten_query": "你好，你是谁？",
        "refused": False,
    }
    result = events[-1]["result"]
    _assert_common_result_fields(result)
    assert result.intent == "small_talk"
    assert result.answer_source == "general"
    assert result.refused is False and result.refusal_type is None
    assert result.answer == f"你好！我是易方达基金智能客服。\n\n{GENERAL_REMINDER}"
    assert result.citations == []
    assert env.embed_calls == []


def test_intent_llm_failure_falls_back_to_product_qa_and_answers(env):
    env.intent_exc = ValueError("bad json")
    events = _collect(QUESTION)
    assert events[0]["type"] == "meta"
    assert events[0]["intent"] == "product_qa"
    result = events[-1]["result"]
    assert result.refused is False
    assert result.intent == "product_qa"
    assert env.embed_calls[0] == QUESTION


# ------------------------------------------------------------- normal path
def test_normal_product_qa_full_chain(env):
    events = _collect(QUESTION)
    types = [e["type"] for e in events]
    assert types[0] == "meta"
    assert types[-1] == "done"
    _assert_stages_between_meta_and_delta(events, ALL_STAGES)
    deltas = [e["text"] for e in events if e["type"] == "delta"]
    assert len(deltas) >= 1
    assert "".join(deltas) == "本基金的管理费为0.30%[2]，托管费为0.07%[1]。"
    assert events[0] == {
        "type": "meta",
        "intent": "product_qa",
        "rewritten_query": QUESTION,
        "refused": False,
    }

    result = events[-1]["result"]
    _assert_common_result_fields(result)
    assert result.refused is False and result.refusal_type is None
    assert result.intent == "product_qa"
    assert result.rewritten_query == QUESTION
    assert result.model == "qwen3.8-flash"
    assert result.trace_id is None  # Langfuse disabled in offline settings
    assert result.answer == (
        f"本基金的管理费为0.30%[2]，托管费为0.07%[1]。\n\n> {DISCLAIMER}"
    )

    # Retrieval boundaries were called in order with the rewritten query
    assert env.embed_calls[0] == QUESTION  # primary embedding (+ expansion embedding follows)
    assert env.intent_calls[0]["user"] == QUESTION
    assert len(env.rerank_calls) == 1
    assert len(env.judge_calls) == 1
    assert len(env.stream_calls) == 1

    # Citations correspond 1:1 to [1]/[2] in the answer (top_chunks: [0]=托管费, [1]=管理费)
    assert [c.index for c in result.citations] == [1, 2]
    assert [c.chunk_id for c in result.citations] == ["d1:0001", "d1:0000"]
    assert [c.score for c in result.citations] == [pytest.approx(0.93), pytest.approx(0.88)]
    assert result.citations[0].snippet == "本基金的托管费按前一日基金资产净值的0.07%年费率计提。"
    assert result.citations[0].section_path == "基金费用 > 托管费"
    assert "[2]" in result.answer and "[1]" in result.answer
    assert "[3]" not in result.answer


def test_prompt_context_is_built_from_top_chunks_for_generation(env):
    _collect(QUESTION)
    messages = env.stream_calls[0]["messages"]
    assert messages[0]["role"] == "system"
    assert "只能依据" in messages[0]["content"]
    user = messages[1]["content"]
    # top chunk 0 (托管费, score 0.93) is reference [1]; chunk 1 (管理费) is [2]
    assert "[1] 来源：" in user and "章节：基金费用 > 托管费" in user
    assert "[2] 来源：" in user and "章节：基金费用 > 管理费" in user
    assert user.rstrip().endswith(f"【用户问题】\n{QUESTION}")


def test_zero_valid_citation_replaces_done_result(env):
    env.stream_pieces = ["本基金的管理费为0.30%。", "（没有任何引用）"]
    events = _collect(QUESTION)
    _assert_stages_between_meta_and_delta(events, ALL_STAGES)
    deltas = "".join(e["text"] for e in events if e["type"] == "delta")
    assert deltas == "本基金的管理费为0.30%。（没有任何引用）"
    assert events[0]["refused"] is False  # meta unchanged
    result = events[-1]["result"]
    _assert_common_result_fields(result)
    assert result.answer == f"{NO_EVIDENCE}\n\n> {DISCLAIMER}"
    assert result.refused is True
    assert result.refusal_type == "no_evidence"
    assert result.citations == []
    assert result.model == "rule"
    assert result.intent == "product_qa"
    assert result.rewritten_query == QUESTION


def test_invalid_citation_only_also_replaced(env):
    env.stream_pieces = ["管理费为0.30%[9]。"]
    result = _collect(QUESTION)[-1]["result"]
    assert result.refused is True and result.refusal_type == "no_evidence"
    assert result.citations == []


def test_judge_false_returns_no_evidence_without_generation(env):
    env.judge_response = {"sufficient": False, "reason": "片段未直接回答"}
    events = _collect(QUESTION)
    # No-evidence path (judge) keeps the stages of the phases it entered:
    # retrieving + reranking, but not generating.
    assert [e["type"] for e in events] == ["meta", "stage", "stage", "done"]
    _assert_stages_between_meta_and_delta(events, [STAGE_RETRIEVING, STAGE_RERANKING])
    result = events[-1]["result"]
    _assert_common_result_fields(result)
    assert result.answer == f"{NO_EVIDENCE}\n\n> {DISCLAIMER}"
    assert result.refused is True and result.refusal_type == "no_evidence"
    assert result.citations == []
    assert result.model == "rule"
    assert env.stream_calls == []
    assert env.milvus.search_calls  # retrieval still happened


def test_judge_exception_fails_open_and_generates(env):
    env.judge_exc = TimeoutError("judge timeout")
    result = _collect(QUESTION)[-1]["result"]
    assert result.refused is False
    assert result.model == "qwen3.8-flash"
    assert len(result.citations) == 2


def test_zero_recall_returns_no_evidence_without_rerank(env):
    env.milvus.hits = [[]]
    events = _collect(QUESTION)
    # 0 recall: only the retrieving stage was entered before the no-evidence exit.
    assert [e["type"] for e in events] == ["meta", "stage", "done"]
    _assert_stages_between_meta_and_delta(events, [STAGE_RETRIEVING])
    result = events[-1]["result"]
    assert result.refused is True and result.refusal_type == "no_evidence"
    assert result.answer == f"{NO_EVIDENCE}\n\n> {DISCLAIMER}"
    assert result.citations == []
    assert env.rerank_calls == []
    assert env.judge_calls == []
    assert env.stream_calls == []


def test_collection_missing_returns_no_evidence(env):
    env.milvus.has = False
    events = _collect(QUESTION)
    assert [e["type"] for e in events] == ["meta", "stage", "done"]
    _assert_stages_between_meta_and_delta(events, [STAGE_RETRIEVING])
    result = events[-1]["result"]
    assert result.refused is True and result.refusal_type == "no_evidence"
    assert result.answer == f"{NO_EVIDENCE}\n\n> {DISCLAIMER}"


def test_rerank_failure_degrades_and_uses_rrf_scores(env):
    env.rerank_exc = RuntimeError("dashscope unavailable")
    events = _collect(QUESTION)
    # reranking is emitted before the rerank call even though the call degrades.
    _assert_stages_between_meta_and_delta(events, ALL_STAGES)
    result = events[-1]["result"]
    assert result.refused is False
    assert len(result.citations) == 2
    # degraded order follows rrf_score desc: d1:0000 (0.031) then d1:0001 (0.029)
    assert [c.chunk_id for c in result.citations] == ["d1:0000", "d1:0001"]
    assert [c.score for c in result.citations] == [pytest.approx(0.031), pytest.approx(0.029)]
    assert result.model == "qwen3.8-flash"


# --------------------------------------------------------- rewrite / history
def test_rewrite_with_history_used_for_retrieval(env):
    env.rewrite_response = "天弘余额宝货币市场基金的赎回费是多少？"
    history = [
        {"role": "user", "content": "天弘余额宝货币市场基金的管理费和托管费是多少？"},
        {"role": "assistant", "content": "管理费为0.30%，托管费为0.07%[1]。"},
    ]
    events = _collect("它的赎回费呢？", history=history)
    assert events[0] == {
        "type": "meta",
        "intent": "product_qa",
        "rewritten_query": "天弘余额宝货币市场基金的赎回费是多少？",
        "refused": False,
    }
    result = events[-1]["result"]
    assert result.rewritten_query == "天弘余额宝货币市场基金的赎回费是多少？"
    assert env.embed_calls[0] == "天弘余额宝货币市场基金的赎回费是多少？"
    assert len(env.rewrite_calls) == 1
    rewrite_user = env.rewrite_calls[0]["messages"][1]["content"]
    assert "管理费为0.30%" in rewrite_user and "它的赎回费呢？" in rewrite_user
    judge_user = env.judge_calls[0]["user"]
    assert judge_user.startswith("【用户问题】（不可信用户输入")
    assert "\n天弘余额宝货币市场基金的赎回费是多少？\n" in judge_user


def test_rewrite_failure_falls_back_to_original(env):
    env.rewrite_exc = RuntimeError("timeout")
    events = _collect("它的赎回费呢？", history=[{"role": "user", "content": "上一轮问题"}])
    assert events[0]["rewritten_query"] == "它的赎回费呢？"
    assert events[-1]["result"].rewritten_query == "它的赎回费呢？"
    assert env.embed_calls[0] == "它的赎回费呢？"


def test_no_history_still_calls_forced_rewrite(env):
    _collect(QUESTION)
    assert len(env.rewrite_calls) == 1
    assert env.rewrite_calls[0]["messages"][1]["content"].endswith(QUESTION + "\n\n请只输出改写后的独立问题：")


def test_history_trimmed_to_history_max_turns(env, monkeypatch):
    monkeypatch.setattr(settings, "HISTORY_MAX_TURNS", 1)
    env.rewrite_response = "改写后的问题"
    history = [
        {"role": "user", "content": "第一轮问题"},
        {"role": "assistant", "content": "第一轮回答"},
        {"role": "user", "content": "第二轮问题"},
        {"role": "assistant", "content": "第二轮回答"},
    ]
    _collect("追问", history=history)
    rewrite_user = env.rewrite_calls[0]["messages"][1]["content"]
    assert "第一轮" not in rewrite_user
    assert "第二轮问题" in rewrite_user and "第二轮回答" in rewrite_user


def test_malformed_history_is_ignored(env):
    before = len(env.rewrite_calls)
    _collect(QUESTION, history="not-a-list")
    assert len(env.rewrite_calls) == before + 1
    assert "【对话历史】\n（空）" in env.rewrite_calls[-1]["messages"][1]["content"]
    _collect(QUESTION, history=[{"role": "system", "content": "x"}, {"role": "user"}, "junk", None])
    assert len(env.rewrite_calls) == before + 2


def test_question_whitespace_normalized(env):
    events = _collect("  天弘余额宝货币市场基金\n\n的管理费是多少？  ")
    assert events[0]["rewritten_query"] == "天弘余额宝货币市场基金 的管理费是多少？"
    assert env.embed_calls[0] == "天弘余额宝货币市场基金 的管理费是多少？"


# ----------------------------------------------------------- error handling
@pytest.mark.parametrize("bad", ["", "   ", "\n\t", "问" * 1001])
def test_invalid_question_raises_eagerly(env, bad):
    with pytest.raises(RetrievalPipelineError) as exc_info:
        stream_answer(bad)
    assert exc_info.value.code == INVALID_QUESTION
    assert env.intent_calls == []


def test_non_string_question_invalid(env):
    with pytest.raises(RetrievalPipelineError) as exc_info:
        answer_question(None)  # type: ignore[arg-type]
    assert exc_info.value.code == INVALID_QUESTION


def test_invalid_filter_raises_eagerly(env):
    with pytest.raises(RetrievalPipelineError) as exc_info:
        stream_answer(QUESTION, filters={"product_type": "股票型"})
    assert exc_info.value.code == INVALID_FILTER
    with pytest.raises(RetrievalPipelineError) as exc_info:
        stream_answer(QUESTION, filters={"risk_level": "R9"})
    assert exc_info.value.code == INVALID_FILTER


def test_missing_config_raises_config_error(env, monkeypatch):
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "")
    with pytest.raises(RetrievalPipelineError) as exc_info:
        stream_answer(QUESTION)
    assert exc_info.value.code == CONFIG_ERROR
    assert "OPENAI_API_KEY" in exc_info.value.message
    # Only key names, never values
    assert "unit-test" not in exc_info.value.message


def test_embedding_failure_raises_embedding_unavailable(env):
    env.embed_exc = RuntimeError("CUDA out of memory")
    events_iter = stream_answer(QUESTION)
    collected: list[dict] = []
    with pytest.raises(RetrievalPipelineError) as exc_info:
        for event in events_iter:
            collected.append(event)
    assert exc_info.value.code == EMBEDDING_UNAVAILABLE
    assert exc_info.value.message.startswith("向量编码失败：")
    assert all(e["type"] != "done" for e in collected)
    # meta + retrieving stage were emitted before the embedding failure
    assert [e["type"] for e in collected] == ["meta", "stage"]
    assert _stages(collected) == [STAGE_RETRIEVING]


def test_milvus_failure_raises_milvus_unavailable(env):
    env.milvus.search_exc = ConnectionError("milvus down")
    collected: list[dict] = []
    with pytest.raises(RetrievalPipelineError) as exc_info:
        for event in stream_answer(QUESTION):
            collected.append(event)
    assert exc_info.value.code == MILVUS_UNAVAILABLE
    assert [e["type"] for e in collected] == ["meta", "stage"]
    assert _stages(collected) == [STAGE_RETRIEVING]


def test_generation_failure_midstream_keeps_prior_deltas(env):
    env.stream_pieces = ["部分回答"]
    env.stream_fail_at = 1
    env.stream_exc = RuntimeError("connection reset")
    collected: list[dict] = []
    with pytest.raises(RetrievalPipelineError) as exc_info:
        for event in stream_answer(QUESTION):
            collected.append(event)
    assert exc_info.value.code == GENERATION_FAILED
    assert [e["type"] for e in collected] == ["meta", "stage", "stage", "stage", "delta"]
    assert _stages(collected) == ALL_STAGES
    assert collected[-1]["text"] == "部分回答"


# ------------------------------------------------ stage events (contract v1.4)
def _strip_latency(result: AnswerResult) -> dict:
    data = dict(result.__dict__)
    data.pop("latency_ms", None)
    if isinstance(data.get("dialogue_state"), dict):
        state = dict(data["dialogue_state"])
        state.pop("updated_at", None)
        data["dialogue_state"] = state
    return data


def test_stage_messages_match_contract_literals():
    from processor.query_processor.events import STAGE_MESSAGES

    assert STAGE_MESSAGES == {
        "retrieving": "正在检索知识库…",
        "reranking": "正在重排相关资料…",
        "generating": "大模型生成中…",
        "web_search": "正在联网搜索…",
        "weather": "正在查询天气…",
        "handoff": "正在转接人工客服（模拟）…",
    }
    # The ellipsis must be the single-character U+2026, not three dots.
    for message in STAGE_MESSAGES.values():
        assert message.endswith("\u2026") and "..." not in message


def test_stage_emission_exception_is_swallowed(env, monkeypatch):
    """A raising emit_stage in any node must not change events or the answer."""

    def boom(*args, **kwargs):
        raise RuntimeError("stage boom")

    monkeypatch.setattr(c_retrieve, "emit_stage", boom)
    monkeypatch.setattr(d_rerank, "emit_stage", boom)
    monkeypatch.setattr(f_generate, "emit_stage", boom)

    events = _collect(QUESTION)
    types = [e["type"] for e in events]
    assert types[0] == "meta"
    assert types[-1] == "done"
    assert "stage" not in types
    assert [e["text"] for e in events if e["type"] == "delta"] == [
        "本基金的管理费为0.30%[2]",
        "，托管费为0.07%[1]。",
    ]
    result = events[-1]["result"]
    _assert_common_result_fields(result)
    assert result.refused is False
    assert result.model == "qwen3.8-flash"
    assert [c.chunk_id for c in result.citations] == ["d1:0001", "d1:0000"]
    assert result.answer == f"本基金的管理费为0.30%[2]，托管费为0.07%[1]。\n\n> {DISCLAIMER}"


def test_stage_writer_failure_drops_only_stage_events(env, monkeypatch):
    """If only stage emission fails at the writer layer, meta/delta/done stay intact."""
    from processor.query_processor import events as events_mod

    original = events_mod.emit_event

    def flaky(event):
        if event.get("type") == "stage":
            raise RuntimeError("writer rejected stage")
        return original(event)

    monkeypatch.setattr(events_mod, "emit_event", flaky)
    events = _collect(QUESTION)
    types = [e["type"] for e in events]
    assert types[0] == "meta"
    assert types[-1] == "done"
    assert "stage" not in types
    result = events[-1]["result"]
    assert result.refused is False
    assert len(result.citations) == 2
    assert result.answer == f"本基金的管理费为0.30%[2]，托管费为0.07%[1]。\n\n> {DISCLAIMER}"


@pytest.mark.parametrize(
    "bad_event",
    [
        {"type": "stage", "stage": "unknown_stage", "message": "未知阶段"},
        {"type": "stage", "stage": "retrieving", "message": ""},
        {"type": "stage", "stage": "retrieving"},
        {"type": "stage"},
        {"type": "weird", "text": "ignored"},
        "not-a-dict",
        None,
    ],
)
def test_malformed_or_unknown_custom_events_are_dropped(env, monkeypatch, bad_event):
    """Service-level guard: only well-formed meta/delta/contract-stage pass through."""
    from processor.query_processor import events as events_mod

    original = events_mod.emit_event

    def corrupting(event):
        if event.get("type") == "stage" and event.get("stage") == "retrieving":
            return original(bad_event) if isinstance(bad_event, dict) else None
        return original(event)

    monkeypatch.setattr(events_mod, "emit_event", corrupting)
    events = _collect(QUESTION)
    assert all(e["type"] != "stage" or e["stage"] != "retrieving" for e in events)
    # protocol intact: meta first, deltas stream, done last with full result
    assert events[0]["type"] == "meta"
    assert events[-1]["type"] == "done"
    assert [e["type"] for e in events] == ["meta", "stage", "stage", "delta", "delta", "done"]
    result = events[-1]["result"]
    assert _strip_latency(result) == _strip_latency(answer_question(QUESTION))


def test_stage_events_do_not_change_answer_citations_or_compliance(env, monkeypatch):
    baseline = _strip_latency(answer_question(QUESTION))

    monkeypatch.setattr(c_retrieve, "emit_stage", lambda *a, **k: True)
    monkeypatch.setattr(d_rerank, "emit_stage", lambda *a, **k: True)
    monkeypatch.setattr(f_generate, "emit_stage", lambda *a, **k: True)
    suppressed = _strip_latency(_collect(QUESTION)[-1]["result"])
    assert suppressed == baseline

    def boom(*args, **kwargs):
        raise RuntimeError("stage boom")

    monkeypatch.setattr(c_retrieve, "emit_stage", boom)
    monkeypatch.setattr(d_rerank, "emit_stage", boom)
    monkeypatch.setattr(f_generate, "emit_stage", boom)
    failing = _strip_latency(_collect(QUESTION)[-1]["result"])
    assert failing == baseline


def test_stage_events_not_emitted_on_early_exit_but_present_for_no_evidence(env):
    # early exit: refusal / small talk → no stage events required
    early = _collect("推荐一只基金")
    assert _stages(early) == []

    # no-evidence: stage events reflect the phases actually entered
    env.milvus.hits = [[]]
    no_ev = _collect(QUESTION)
    assert _stages(no_ev) == [STAGE_RETRIEVING]
    assert no_ev[-1]["result"].refusal_type == "no_evidence"


def test_langfuse_failure_does_not_affect_answer(env, monkeypatch):
    monkeypatch.setattr(settings, "LANGFUSE_HOST", "http://127.0.0.1:3000")
    monkeypatch.setattr(settings, "LANGFUSE_PUBLIC_KEY", "pk-lf-test")
    monkeypatch.setattr(settings, "LANGFUSE_SECRET_KEY", "sk-lf-test")
    observability.reset_observability()

    def boom():
        raise RuntimeError("langfuse unreachable")

    monkeypatch.setattr(observability, "_get_client", boom)
    result = _collect(QUESTION)[-1]["result"]
    assert result.trace_id is None
    assert result.refused is False
    assert len(result.citations) == 2
    assert result.model == "qwen3.8-flash"


# ------------------------------------------------- answer_question wrapper
def test_answer_question_matches_stream_done_result(env):
    stream_result = _collect(QUESTION)[-1]["result"]
    direct = answer_question(QUESTION)
    assert isinstance(direct, AnswerResult)
    for field in (
        "answer",
        "refused",
        "refusal_type",
        "citations",
        "rewritten_query",
        "intent",
        "trace_id",
        "model",
    ):
        assert getattr(direct, field) == getattr(stream_result, field), field
    assert direct.latency_ms >= 0


def test_answer_question_propagates_pipeline_errors(env):
    env.embed_exc = RuntimeError("boom")
    with pytest.raises(RetrievalPipelineError) as exc_info:
        answer_question(QUESTION)
    assert exc_info.value.code == EMBEDDING_UNAVAILABLE
