"""Offline tests for contract v2.4 explicit multi-product objective comparison.

Covers Q013 prepare/pipeline behavior, the updated old multi-product assertion,
clarification boundaries (missing product, multi-select holdings, share class,
weather, no-comparison mention), rewrite/normalization fidelity, guest policy,
refusal intents and generic (non-hardcoded) multi-product answers.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from processor.query_processor import compliance, dialogue
from processor.query_processor.compliance import LOGIN_REQUIRED_TEXT
from processor.query_processor.query_normalization import (
    complete_from_slots,
    validate_normalized_question,
    validate_rewritten_query,
)
from processor.query_processor.service import answer_question, stream_answer
from .helpers import FakeChunks, FakeDocuments, FakeMilvus, doc_from_chunk, hit

Q013 = "易方达纯债债券A和易方达增强回报债券A的管理费与风险等级有什么区别？"
OLD_COMPARE = "易方达货币A和易方达蓝筹精选混合A哪个管理费低？"
CLARIFY_PROMPT = "您提到了多只基金，请问本次想查询哪一只"


def _chunk(
    chunk_id: str,
    *,
    text: str,
    product_name: str,
    filename: str,
    risk_level: str,
    product_type: str = "固收类",
    section_path: str = "基金费用",
) -> dict:
    return {
        "chunk_id": chunk_id,
        "doc_id": chunk_id.split(":")[0],
        "text": text,
        "filename": filename,
        "title": filename,
        "product_name": product_name,
        "product_type": product_type,
        "risk_level": risk_level,
        "section_path": section_path,
    }


def _configure_env(env, *, documents, chunks, stream_pieces):
    """Point the fake external boundaries at a distinguishable two-product corpus."""
    env.documents = FakeDocuments(docs=documents)
    env.chunks = FakeChunks([doc_from_chunk(c) for c in chunks])
    env.milvus = FakeMilvus(
        hits=[
            [
                hit(
                    c["chunk_id"],
                    0.031,
                    product_name=c["product_name"],
                    product_type=c["product_type"],
                    risk_level=c["risk_level"],
                )
                for c in chunks
            ]
        ]
    )
    # One chunk per product pool → each per-product rerank returns index 0.
    env.rerank_response = [{"index": 0, "relevance_score": 0.9}]
    env.judge_response = {"sufficient": True, "reason": "包含两只基金的客观信息"}
    env.stream_pieces = stream_pieces


def _configure_q13_env(env):
    documents = [
        {
            "_id": "d2",
            "product_name": "易方达纯债债券型证券投资基金",
            "filename": "易方达纯债债券A-基金产品资料概要更新.pdf",
        },
        {
            "_id": "d3",
            "product_name": "易方达增强回报债券型证券投资基金",
            "filename": "易方达增强回报债券A-基金产品资料概要更新.pdf",
        },
    ]
    chunks = [
        _chunk(
            "d2:0000",
            text="易方达纯债债券A的管理费年费率为0.30%，风险等级为R2。",
            product_name="易方达纯债债券型证券投资基金",
            filename="易方达纯债债券A-基金产品资料概要更新.pdf",
            risk_level="R2",
        ),
        _chunk(
            "d3:0000",
            text="易方达增强回报债券A的管理费年费率为0.65%，风险等级为R3。",
            product_name="易方达增强回报债券型证券投资基金",
            filename="易方达增强回报债券A-基金产品资料概要更新.pdf",
            risk_level="R3",
        ),
    ]
    _configure_env(
        env,
        documents=documents,
        chunks=chunks,
        stream_pieces=[
            "易方达纯债债券A的管理费为0.30%、风险等级为R2；"
            "易方达增强回报债券A的管理费为0.65%、风险等级为R3[1][2]。"
        ],
    )
    return env


def _configure_old_compare_env(env):
    documents = [
        {
            "_id": "d1",
            "product_name": "易方达货币市场基金",
            "filename": "易方达货币A-基金产品资料概要更新.pdf",
        },
        {
            "_id": "d5",
            "product_name": "易方达蓝筹精选混合型证券投资基金",
            "filename": "易方达蓝筹精选混合A-基金产品资料概要更新.pdf",
        },
    ]
    chunks = [
        _chunk(
            "d1:0000",
            text="易方达货币A的管理费年费率为0.15%。",
            product_name="易方达货币市场基金",
            filename="易方达货币A-基金产品资料概要更新.pdf",
            risk_level="R1",
            product_type="现金管理类",
        ),
        _chunk(
            "d5:0000",
            text="易方达蓝筹精选混合A的管理费年费率为1.20%。",
            product_name="易方达蓝筹精选混合型证券投资基金",
            filename="易方达蓝筹精选混合A-基金产品资料概要更新.pdf",
            risk_level="R4",
            product_type="混合类",
        ),
    ]
    _configure_env(
        env,
        documents=documents,
        chunks=chunks,
        stream_pieces=[
            "易方达货币A的管理费为0.15%；易方达蓝筹精选混合A的管理费为1.20%[1][2]。"
        ],
    )
    return env


# ------------------------------------------------------- dialogue / prepare_turn
def test_q013_prepare_turn_takes_normal_multi_product_path():
    resolution = dialogue.resolve_products(Q013)
    # resolve_products keeps its existing v2.0 return semantics.
    assert resolution.kind == "ambiguous_product"
    assert resolution.explicit is True
    assert [item.fund_code for item in resolution.products] == ["110037", "110017"]

    prepared = dialogue.prepare_turn(Q013)
    assert prepared.shortcut is False
    assert prepared.comparison is True
    assert prepared.dialogue_state["pending_clarification"] is None
    assert prepared.graph_question == Q013
    assert prepared.effective_question == Q013
    assert "易方达纯债债券A" in prepared.graph_question
    assert "易方达增强回报债券A" in prepared.graph_question
    assert [item.fund_code for item in prepared.resolved_funds] == ["110037", "110017"]
    assert [item["fund_code"] for item in prepared.queried_funds] == ["110037", "110017"]
    assert [item["short_name"] for item in prepared.queried_funds] == [
        "易方达纯债债券A",
        "易方达增强回报债券A",
    ]
    # Never write a single-product slot for an explicit comparison turn.
    assert "fund_code" not in prepared.dialogue_state["slots"]
    assert "product_name" not in prepared.dialogue_state["slots"]
    assert prepared.dialogue_state["slots"]["fee_type"] == "管理费"
    assert prepared.dialogue_state["last_intent"] == "product_qa"
    assert [item["fund_code"] for item in prepared.dialogue_state["last_products"]] == [
        "110037",
        "110017",
    ]


def test_old_multi_product_compare_question_now_prepares_normal_path():
    prepared = dialogue.prepare_turn(OLD_COMPARE)
    assert prepared.shortcut is False
    assert prepared.comparison is True
    assert prepared.dialogue_state["pending_clarification"] is None
    assert prepared.graph_question == OLD_COMPARE
    assert [item.fund_code for item in prepared.resolved_funds] == ["110006", "005827"]
    assert [item["fund_code"] for item in prepared.queried_funds] == ["110006", "005827"]


def test_non_comparison_multi_product_and_attribute_name_still_clarify():
    # No comparison semantics (merely naming two funds) → old single-select clarification.
    no_compare = dialogue.prepare_turn("易方达纯债债券A和易方达增强回报债券A")
    assert no_compare.shortcut is True
    assert no_compare.comparison is False
    assert no_compare.dialogue_state["pending_clarification"]["kind"] == "ambiguous_product"
    assert CLARIFY_PROMPT in no_compare.shortcut_state["answer"]
    assert len(no_compare.dialogue_state["pending_clarification"]["candidates"]) == 2

    # "业绩比较基准" is an attribute name, not the comparison word "比较".
    benchmark = dialogue.prepare_turn("易方达纯债债券A和易方达增强回报债券A的业绩比较基准是什么？")
    assert benchmark.shortcut is True
    assert benchmark.dialogue_state["pending_clarification"]["kind"] == "ambiguous_product"

    # Multi-select holdings without comparison semantics still ask which one.
    owned = dialogue.prepare_turn(
        "我的基金风险等级是什么？",
        selected_products=["005827", "110006"],
    )
    assert owned.shortcut is True
    assert owned.dialogue_state["pending_clarification"]["kind"] == "ambiguous_product"
    assert owned.queried_funds == []


def test_missing_product_and_share_clarifications_recover_unchanged():
    missing = dialogue.prepare_turn("管理费是多少？")
    assert missing.shortcut is True
    assert missing.dialogue_state["pending_clarification"]["kind"] == "missing_product"

    pronoun = dialogue.prepare_turn("这个基金的管理费是多少？")
    assert pronoun.shortcut is True
    assert pronoun.dialogue_state["pending_clarification"]["kind"] == "missing_product"

    share = dialogue.prepare_turn("易方达蓝筹精选混合C类的风险等级？")
    assert share.shortcut is True
    assert share.dialogue_state["pending_clarification"]["kind"] == "ambiguous_share_class"

    restored = dialogue.prepare_turn("A类", dialogue_state=share.dialogue_state)
    assert restored.shortcut is False
    assert restored.dialogue_state["pending_clarification"] is None
    assert restored.resolved_funds[0].fund_code == "005827"
    assert restored.queried_funds[0]["fund_code"] == "005827"

    # Unsupported share class on a two-fund comparison keeps the old clarification.
    unsupported = dialogue.prepare_turn("易方达纯债债券A和易方达增强回报债券A的C类份额有什么区别？")
    assert unsupported.shortcut is True
    assert unsupported.dialogue_state["pending_clarification"] is not None


def test_weather_clarifications_and_recovery_are_unchanged():
    missing_city = dialogue.prepare_turn("今天天气怎么样？")
    assert missing_city.shortcut is True
    assert missing_city.dialogue_state["pending_clarification"]["kind"] == "missing_city"

    district = dialogue.prepare_turn("朝阳区明天天气怎么样？")
    assert district.shortcut is True
    assert district.dialogue_state["pending_clarification"]["kind"] == "ambiguous_district"

    resumed = dialogue.prepare_turn("北京", dialogue_state=district.dialogue_state)
    assert resumed.shortcut is False
    assert resumed.dialogue_state["pending_clarification"] is None
    assert resumed.dialogue_state["slots"]["city"] == "北京市"
    assert resumed.dialogue_state["slots"]["district"] == "朝阳区"
    assert "北京市" in resumed.graph_question and "朝阳区" in resumed.graph_question


def test_previous_single_product_state_does_not_leak_into_comparison_turn():
    first = dialogue.prepare_turn("易方达蓝筹精选混合A的管理费是多少？")
    assert first.dialogue_state["slots"]["fund_code"] == "005827"

    second = dialogue.prepare_turn(Q013, dialogue_state=first.dialogue_state)
    assert second.shortcut is False
    assert second.comparison is True
    slots = second.dialogue_state["slots"]
    for key in ("product_name", "fund_code", "share_class", "product_type", "risk_level"):
        assert key not in slots
    assert "005827" not in slots.values()
    assert [item.fund_code for item in second.resolved_funds] == ["110037", "110017"]
    assert [item["fund_code"] for item in second.queried_funds] == ["110037", "110017"]
    assert second.dialogue_state["pending_clarification"] is None
    assert [item["fund_code"] for item in second.dialogue_state["last_products"]] == [
        "110037",
        "110017",
    ]


def test_finalize_turn_ignores_single_product_intent_slot_on_comparison():
    prepared = dialogue.prepare_turn(Q013)
    fields = dialogue.finalize_turn(
        prepared,
        intent="product_qa",
        refused=False,
        refusal_type=None,
        normalized_question=Q013,
        intent_slots={
            "product_name": "易方达纯债债券A",
            "fund_code": "110037",
            "share_class": "A",
            "product_type": "固收类",
            "risk_level": "R2",
            "fee_type": "管理费",
        },
    )
    state = fields["dialogue_state"]
    for key in ("product_name", "fund_code", "share_class", "product_type", "risk_level"):
        assert key not in state["slots"]
    assert state["slots"]["fee_type"] == "管理费"
    assert [item["fund_code"] for item in state["last_products"]] == ["110037", "110017"]
    assert [item["fund_code"] for item in fields["queried_funds"]] == ["110037", "110017"]

    merged = dialogue.merge_intent_slots(
        {"fund_code": "005827", "fee_type": "管理费"},
        {"product_name": "易方达纯债债券A", "fund_code": "110037", "risk_level": "R2"},
        raw_question=Q013,
        normalized_question=Q013,
    )
    assert "fund_code" not in merged
    assert "product_name" not in merged
    assert "risk_level" not in merged
    assert merged == {"fee_type": "管理费"}


# --------------------------------------------------------- rewrite / normalization
def test_normalization_and_rewrite_preserve_products_comparison_and_aspects():
    accepted, ok = validate_normalized_question(
        Q013,
        "易方达纯债债券A和易方达增强回报债券A的管理费和风险等级有什么不同？",
    )
    assert ok is True
    assert accepted == "易方达纯债债券A和易方达增强回报债券A的管理费和风险等级有什么不同？"

    dropped_compare, ok = validate_normalized_question(
        Q013,
        "易方达纯债债券A和易方达增强回报债券A的管理费与风险等级",
    )
    assert ok is False
    assert dropped_compare == Q013

    dropped_aspect, ok = validate_normalized_question(
        Q013,
        "易方达纯债债券A和易方达增强回报债券A的管理费有什么区别？",
    )
    assert ok is False
    assert dropped_aspect == Q013

    rewritten, ok = validate_rewritten_query(
        Q013,
        "易方达纯债债券A和易方达增强回报债券A的管理费和风险等级有什么不同？",
    )
    assert ok is True
    assert rewritten == "易方达纯债债券A和易方达增强回报债券A的管理费和风险等级有什么不同？"

    # Dropping either product, the comparison condition or an aspect falls back.
    for candidate in (
        "易方达纯债债券A的管理费与风险等级有什么区别？",
        "易方达增强回报债券A的管理费与风险等级有什么区别？",
        "易方达纯债债券A和易方达增强回报债券A的管理费与风险等级",
        "易方达纯债债券A和易方达增强回报债券A的管理费有什么区别？",
        "易方达纯债债券A和易方达增强回报债券A的风险等级有什么区别？",
    ):
        fallback, accepted = validate_rewritten_query(Q013, candidate)
        assert accepted is False, candidate
        assert fallback == Q013

    # A stale single-product slot must not reject or collapse the comparison.
    rewritten, ok = validate_rewritten_query(
        Q013,
        Q013,
        slots={"fund_code": "110037", "fee_type": "管理费"},
    )
    assert ok is True
    assert rewritten == Q013


def test_complete_from_slots_never_folds_comparison_to_one_product():
    assert complete_from_slots(Q013, {"fund_code": "110037", "fee_type": "管理费"}) == Q013
    assert (
        complete_from_slots(
            "易方达纯债债券A和易方达增强回报债券A的区别？",
            {"fund_code": "110006", "fee_type": "托管费"},
        )
        == "易方达纯债债券A和易方达增强回报债券A的区别？"
    )


# -------------------------------------------------------------------- pipeline
def test_q013_pipeline_returns_both_products_with_citations(env):
    _configure_q13_env(env)
    events = list(stream_answer(Q013, user_id="user", conversation_id="conv-q13"))
    result = events[-1]["result"]

    assert result.intent == "product_qa"
    assert result.refused is False and result.refusal_type is None
    assert result.answer_source == "kb"
    assert "您提到了多只基金，请问本次想查询哪一只" not in result.answer
    assert len(result.citations) == 2
    assert {c.product_name for c in result.citations} == {
        "易方达纯债债券型证券投资基金",
        "易方达增强回报债券型证券投资基金",
    }
    assert all(c.source == "kb" and c.snippet for c in result.citations)
    assert "易方达纯债债券A" in result.answer and "易方达增强回报债券A" in result.answer
    assert result.answer.endswith(compliance.get_disclaimer_text())
    assert result.dialogue_state["pending_clarification"] is None
    assert "fund_code" not in result.dialogue_state["slots"]
    assert "product_name" not in result.dialogue_state["slots"]
    assert [item["fund_code"] for item in result.queried_funds] == ["110037", "110017"]

    # Full question survived normalization/rewrite and reached multi-product
    # retrieval + per-product rerank.
    assert len(env.intent_calls) == 1
    assert len(env.rewrite_calls) == 1
    assert Q013 in env.rewrite_calls[0]["messages"][1]["content"]
    assert Q013 in env.embed_calls
    assert env.embed_calls[0] == Q013
    assert env.judge_calls
    assert len(env.rerank_calls) == 2
    rerank_queries = [call["query"] for call in env.rerank_calls]
    assert "易方达纯债债券型证券投资基金 管理费 风险等级" in rerank_queries
    assert "易方达增强回报债券型证券投资基金 管理费 风险等级" in rerank_queries


def test_q013_pipeline_ignores_single_product_intent_slots(env):
    _configure_q13_env(env)
    env.intent_response = {
        "intent": "product_qa",
        "normalized_question": Q013,
        "slots": {
            "product_name": "易方达纯债债券A",
            "fund_code": "110037",
            "share_class": "A",
            "product_type": "固收类",
            "risk_level": "R2",
            "fee_type": "管理费",
        },
        "emotion": "neutral",
        "confidence": 0.9,
        "normalization_reason": "none",
    }
    result = answer_question(Q013)

    assert result.intent == "product_qa" and result.answer_source == "kb"
    assert not result.refused and len(result.citations) == 2
    assert [item["fund_code"] for item in result.queried_funds] == ["110037", "110017"]
    for key in ("product_name", "fund_code", "share_class", "product_type", "risk_level"):
        assert key not in result.dialogue_state["slots"]
    assert [item["fund_code"] for item in result.dialogue_state["last_products"]] == [
        "110037",
        "110017",
    ]
    rewrite_user = env.rewrite_calls[0]["messages"][1]["content"]
    slots_block = rewrite_user.split("【已知槽位】", 1)[1].split("【持仓上下文】", 1)[0]
    assert "fund_code" not in slots_block
    assert "product_name" not in slots_block


def test_old_compare_question_pipeline_answers_both_products(env):
    _configure_old_compare_env(env)
    result = answer_question(OLD_COMPARE)

    assert result.intent == "product_qa"
    assert result.refused is False and result.answer_source == "kb"
    assert "您提到了多只基金，请问本次想查询哪一只" not in result.answer
    assert len(result.citations) == 2
    assert {c.product_name for c in result.citations} == {
        "易方达货币市场基金",
        "易方达蓝筹精选混合型证券投资基金",
    }
    assert "易方达货币A" in result.answer and "易方达蓝筹精选混合A" in result.answer
    assert [item["fund_code"] for item in result.queried_funds] == ["110006", "005827"]
    assert result.dialogue_state["pending_clarification"] is None


def test_multi_turn_single_product_then_comparison_does_not_inherit_slot(env):
    _configure_env(
        env,
        documents=[
            {
                "_id": "d5",
                "product_name": "易方达蓝筹精选混合型证券投资基金",
                "filename": "易方达蓝筹精选混合A-基金产品资料概要更新.pdf",
            }
        ],
        chunks=[
            _chunk(
                "d5:0000",
                text="易方达蓝筹精选混合A的管理费年费率为1.20%。",
                product_name="易方达蓝筹精选混合型证券投资基金",
                filename="易方达蓝筹精选混合A-基金产品资料概要更新.pdf",
                risk_level="R4",
                product_type="混合类",
            )
        ],
        stream_pieces=["易方达蓝筹精选混合A的管理费为1.20%[1]。"],
    )
    first = answer_question("易方达蓝筹精选混合A的管理费是多少？")
    assert [item["fund_code"] for item in first.queried_funds] == ["005827"]
    assert first.dialogue_state["slots"]["fund_code"] == "005827"

    _configure_q13_env(env)
    env.embed_calls.clear()
    env.rewrite_calls.clear()
    env.rerank_calls.clear()
    second = answer_question(
        Q013,
        history=[
            {"role": "user", "content": "易方达蓝筹精选混合A的管理费是多少？"},
            {"role": "assistant", "content": first.answer},
        ],
        dialogue_state=first.dialogue_state,
    )
    assert second.answer_source == "kb" and len(second.citations) == 2
    assert {c.product_name for c in second.citations} == {
        "易方达纯债债券型证券投资基金",
        "易方达增强回报债券型证券投资基金",
    }
    assert [item["fund_code"] for item in second.queried_funds] == ["110037", "110017"]
    assert "fund_code" not in second.dialogue_state["slots"]
    assert "005827" not in second.dialogue_state["slots"].values()
    rewrite_user = env.rewrite_calls[0]["messages"][1]["content"]
    assert '"fund_code": "005827"' not in rewrite_user


def test_rewrite_losing_product_or_comparison_falls_back_end_to_end(env):
    _configure_q13_env(env)
    for bad_rewrite in (
        "易方达纯债债券A的管理费与风险等级有什么区别？",
        "易方达纯债债券A和易方达增强回报债券A的管理费与风险等级",
        "易方达纯债债券A和易方达增强回报债券A的管理费有什么区别？",
    ):
        env.rewrite_response = bad_rewrite
        env.embed_calls.clear()
        result = answer_question(Q013)
        assert result.rewritten_query == Q013, bad_rewrite
        assert env.embed_calls[0] == Q013
        assert result.answer_source == "kb" and len(result.citations) == 2


def test_guest_q013_uses_normal_product_rag_not_login_gate(env):
    _configure_q13_env(env)
    events = list(
        stream_answer(Q013, is_authenticated=False, user_id="guest:test")
    )
    result = events[-1]["result"]
    assert result.intent == "product_qa"
    assert result.answer_source == "kb"
    assert result.login_required is False
    assert result.refused is False
    assert result.citations and len(result.citations) == 2
    assert LOGIN_REQUIRED_TEXT not in result.answer
    assert env.rewrite_calls and env.embed_calls and env.stream_calls


def test_non_comparison_boundaries_short_circuit_without_retrieval(env):
    # Two named funds without comparison semantics.
    events = list(stream_answer("易方达纯债债券A和易方达增强回报债券A"))
    result = events[-1]["result"]
    assert result.intent == "product_qa" and result.answer_source == "kb"
    assert result.citations == []
    assert CLARIFY_PROMPT in result.answer
    assert result.dialogue_state["pending_clarification"]["kind"] == "ambiguous_product"
    assert env.embed_calls == [] and env.rewrite_calls == []

    # Multi-select holdings without comparison semantics.
    owned_events = list(
        stream_answer("我的基金风险等级是什么？", selected_products=["005827", "110006"])
    )
    owned = owned_events[-1]["result"]
    assert owned.citations == []
    assert owned.dialogue_state["pending_clarification"]["kind"] == "ambiguous_product"
    assert "多只持仓基金" in owned.answer
    assert env.embed_calls == [] and env.rewrite_calls == []

    # Missing product and clarification rounds never become no_evidence.
    missing = answer_question("管理费是多少？")
    assert missing.refused is False
    assert missing.dialogue_state["pending_clarification"]["kind"] == "missing_product"
    assert env.embed_calls == []


def test_multi_product_comparison_wording_keeps_refusal_intents(env):
    cases = [
        ("易方达货币A和易方达蓝筹精选混合A哪个更值得买？", "investment_advice"),
        ("易方达纯债债券A和易方达增强回报债券A哪个保本？", "return_guarantee"),
    ]
    for question, expected in cases:
        result = answer_question(question)
        assert result.refused is True, question
        assert result.refusal_type == expected
        assert result.answer_source == "refusal"
        assert result.citations == []
    assert env.embed_calls == []
    assert env.rewrite_calls == []


def test_business_code_does_not_hardcode_q013_question_or_answer():
    package_dir = Path(dialogue.__file__).resolve().parent
    texts: list[str] = []
    for path in package_dir.rglob("*.py"):
        texts.append(path.read_text(encoding="utf-8"))
    joined = "\n".join(texts)
    assert Q013 not in joined
    assert "0.30" not in joined
    assert "0.65" not in joined
