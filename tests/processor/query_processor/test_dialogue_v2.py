"""Offline v2.0 dialogue-state, slot, handoff and observability tests."""

from __future__ import annotations

import pytest

from config.settings import settings
from processor.query_processor import compliance, dialogue, observability
from processor.query_processor.service import answer_question, stream_answer
from .helpers import DISCLAIMER, WEATHER_DISCLAIMER


def _codes(result) -> list[str]:
    return [item["fund_code"] for item in result.queried_funds]


# ---------------------------------------------------------- state and slots
def test_empty_state_and_normalization_use_standard_contract_fields():
    state = dialogue.empty_dialogue_state(now="2026-12-22T00:00:00.000Z")
    assert state == {
        "version": 1,
        "last_intent": None,
        "slots": {},
        "pending_clarification": None,
        "last_products": [],
        "last_selected_products": [],
        "last_question": "",
        "updated_at": "2026-12-22T00:00:00.000Z",
    }

    normalized = dialogue.normalize_dialogue_state(
        {
            "version": 99,
            "last_intent": " product_qa ",
            "slots": {
                "fund_code": "005827",
                "share_class": "",
                "not_a_slot": "drop",
            },
            "pending_clarification": {
                "kind": "missing_product",
                "prompt": "请问哪只基金？",
                "slots": {"fee_type": "管理费", "bad": "drop"},
                "candidates": ["易方达蓝筹精选混合A（005827）"],
            },
            "last_products": [{"fund_code": "005827"}, {"fund_code": "bad"}],
            "last_selected_products": ["005827", "unknown", "005827"],
            "last_question": "  管理费  多少 ",
            "updated_at": "2026-12-22T00:00:00.000Z",
        }
    )
    assert normalized["version"] == 1
    assert normalized["slots"] == {"fund_code": "005827"}
    assert normalized["pending_clarification"]["slots"] == {"fee_type": "管理费"}
    assert normalized["last_selected_products"] == ["005827"]
    assert normalized["last_products"][0]["short_name"] == "易方达蓝筹精选混合A"
    assert normalized["last_question"] == "管理费 多少"


def test_catalog_resolution_prefers_longest_aliases_and_reports_multi_product():
    one = dialogue.resolve_products("易方达蓝筹精选混合A的管理费是多少？")
    assert one.kind == "ok"
    assert [item.fund_code for item in one.products] == ["005827"]

    by_code = dialogue.resolve_products("请查 110006 的托管费")
    assert by_code.kind == "ok"
    assert by_code.products[0].short_name == "易方达货币A"

    derived_alias = dialogue.resolve_products("易方达中国互联网50ETF的风险等级？")
    assert derived_alias.kind == "ok"
    assert derived_alias.products[0].fund_code == "513050"

    many = dialogue.resolve_products("易方达货币A和易方达蓝筹精选混合A哪个管理费低？")
    assert many.kind == "ambiguous_product"
    assert [item.fund_code for item in many.products] == ["110006", "005827"]


def test_explicit_product_initializes_all_product_slots_and_fee_slot():
    prepared = dialogue.prepare_turn("易方达蓝筹精选混合A的管理费是多少？")
    assert prepared.shortcut is False
    assert prepared.dialogue_state["slots"] == {
        "product_name": "易方达蓝筹精选混合型证券投资基金",
        "fund_code": "005827",
        "share_class": "A",
        "product_type": "混合类",
        "risk_level": "R4",
        "fee_type": "管理费",
    }
    assert prepared.queried_funds == [
        {
            "fund_code": "005827",
            "product_name": "易方达蓝筹精选混合型证券投资基金",
            "short_name": "易方达蓝筹精选混合A",
        }
    ]


def test_follow_up_inherits_product_and_updates_fee_or_risk_slot():
    first = dialogue.prepare_turn("易方达蓝筹精选混合A的管理费是多少？")
    fee = dialogue.prepare_turn(
        "那托管费呢？",
        dialogue_state=first.dialogue_state,
    )
    assert fee.shortcut is False
    assert fee.resolved_funds[0].fund_code == "005827"
    assert fee.dialogue_state["slots"]["fee_type"] == "托管费"
    assert "易方达蓝筹精选混合型证券投资基金" in fee.effective_question
    assert fee.graph_question == "那托管费呢？"
    assert fee.queried_funds[0]["fund_code"] == "005827"

    risk = dialogue.prepare_turn(
        "它的风险等级是什么？",
        dialogue_state=first.dialogue_state,
    )
    assert risk.shortcut is False
    assert risk.dialogue_state["slots"]["risk_level"] == "R4"
    assert risk.queried_funds[0]["fund_code"] == "005827"


def test_explicit_new_fund_overrides_inherited_product():
    first = dialogue.prepare_turn("易方达蓝筹精选混合A的风险等级？")
    second = dialogue.prepare_turn(
        "易方达货币A的管理费多少？",
        dialogue_state=first.dialogue_state,
    )
    assert second.resolved_funds[0].fund_code == "110006"
    assert second.dialogue_state["slots"]["fund_code"] == "110006"
    assert second.dialogue_state["slots"]["risk_level"] == "R1"
    assert second.queried_funds[0]["fund_code"] == "110006"


def test_selected_products_are_used_only_for_ownership_context():
    owned = dialogue.prepare_turn(
        "我的基金风险等级是什么？",
        selected_products=["005827", "110006", "005827", "bad"],
    )
    # Multiple selected holdings ask for the most important unresolved item:
    # which one product the user means.
    assert owned.shortcut is True
    assert owned.dialogue_state["pending_clarification"]["kind"] == "ambiguous_product"
    assert owned.dialogue_state["last_selected_products"] == ["005827", "110006"]
    assert owned.queried_funds == []

    one_owned = dialogue.prepare_turn(
        "我持有基金的托管费是多少？",
        selected_products=["005827"],
    )
    assert one_owned.shortcut is False
    assert one_owned.resolved_funds[0].fund_code == "005827"
    assert one_owned.queried_funds[0]["fund_code"] == "005827"

    explicit_other = dialogue.prepare_turn(
        "我的基金里，易方达货币A的管理费是多少？",
        selected_products=["005827"],
    )
    assert explicit_other.resolved_funds[0].fund_code == "110006"
    assert explicit_other.queried_funds[0]["fund_code"] == "110006"

    explicit_non_catalog = dialogue.prepare_turn(
        "我的基金里，天弘余额宝货币市场基金的管理费是多少？",
        selected_products=["005827"],
    )
    assert explicit_non_catalog.resolved_funds == []
    assert explicit_non_catalog.queried_funds == []
    assert explicit_non_catalog.graph_question.startswith("我的基金里")


def test_missing_and_multi_product_clarifications_save_pending_without_answering():
    missing = dialogue.prepare_turn("管理费是多少？")
    assert missing.shortcut is True
    assert missing.shortcut_state["intent"] == "product_qa"
    assert missing.shortcut_state["answer_source"] == "kb"
    pending = missing.dialogue_state["pending_clarification"]
    assert pending["kind"] == "missing_product"
    assert pending["slots"]["fee_type"] == "管理费"
    assert "哪一只基金" in pending["prompt"]

    pronoun = dialogue.prepare_turn("这个基金的管理费是多少？")
    assert pronoun.shortcut is True
    assert pronoun.dialogue_state["pending_clarification"]["kind"] == "missing_product"

    # v2.4: an explicit objective comparison goes through the normal multi-product
    # path instead of asking which single product the user means.
    many = dialogue.prepare_turn("易方达货币A和易方达蓝筹精选混合A哪个管理费低？")
    assert many.shortcut is False
    assert many.dialogue_state["pending_clarification"] is None
    assert many.graph_question == "易方达货币A和易方达蓝筹精选混合A哪个管理费低？"
    assert [p.fund_code for p in many.resolved_funds] == ["110006", "005827"]
    assert [item["fund_code"] for item in many.queried_funds] == ["110006", "005827"]

    # Mentioning multiple funds without comparison semantics still clarifies.
    no_compare = dialogue.prepare_turn("易方达纯债债券A和易方达增强回报债券A")
    assert no_compare.shortcut is True
    assert no_compare.dialogue_state["pending_clarification"]["kind"] == "ambiguous_product"
    assert len(no_compare.dialogue_state["pending_clarification"]["candidates"]) == 2


def test_product_clarification_resumes_the_saved_aspect_and_clears_pending():
    missing = dialogue.prepare_turn("管理费是多少？")
    resumed = dialogue.prepare_turn(
        "易方达货币A",
        dialogue_state=missing.dialogue_state,
    )
    assert resumed.shortcut is False
    assert resumed.dialogue_state["pending_clarification"] is None
    assert resumed.dialogue_state["slots"]["fee_type"] == "管理费"
    assert "易方达货币A" in resumed.graph_question
    assert resumed.queried_funds[0]["fund_code"] == "110006"


def test_missing_deictic_date_asks_one_detail_and_resumes_same_product():
    first = dialogue.prepare_turn("易方达蓝筹精选混合A的管理费是多少？")
    missing = dialogue.prepare_turn(
        "那天托管费呢？",
        dialogue_state=first.dialogue_state,
    )
    assert missing.shortcut is True
    assert missing.dialogue_state["pending_clarification"]["kind"] == "missing_detail"
    assert missing.dialogue_state["pending_clarification"]["candidates"] == ["date_range"]
    assert "哪一天" in missing.shortcut_state["answer"]

    resumed = dialogue.prepare_turn(
        "明天",
        dialogue_state=missing.dialogue_state,
    )
    assert resumed.shortcut is False
    assert resumed.dialogue_state["pending_clarification"] is None
    assert resumed.dialogue_state["slots"]["fund_code"] == "005827"
    assert resumed.dialogue_state["slots"]["date_range"] == "明天"
    assert resumed.queried_funds[0]["fund_code"] == "005827"
    assert "明天" in resumed.graph_question and "托管费" in resumed.graph_question


def test_share_class_ambiguity_persists_and_accepts_one_share_at_a_time():
    first = dialogue.prepare_turn("易方达蓝筹精选混合C类的风险等级？")
    assert first.shortcut is True
    assert first.dialogue_state["pending_clarification"]["kind"] == "ambiguous_share_class"

    wrong = dialogue.prepare_turn("C类？", dialogue_state=first.dialogue_state)
    assert wrong.shortcut is True
    assert wrong.dialogue_state["pending_clarification"]["kind"] == "ambiguous_share_class"

    restored = dialogue.prepare_turn("A类", dialogue_state=first.dialogue_state)
    assert restored.shortcut is False
    assert restored.dialogue_state["pending_clarification"] is None
    assert restored.resolved_funds[0].fund_code == "005827"
    assert restored.queried_funds[0]["fund_code"] == "005827"


# -------------------------------------------------------------- weather state
def test_weather_clarification_saves_city_and_recovers_on_next_turn():
    first = dialogue.prepare_turn("今天天气怎么样？")
    assert first.shortcut is True
    assert first.shortcut_state["intent"] == "weather"
    assert first.shortcut_state["answer_source"] == "weather"
    pending = first.dialogue_state["pending_clarification"]
    assert pending["kind"] == "missing_city"
    assert pending["slots"]["date_range"] == "今天"

    resumed = dialogue.prepare_turn(
        "深圳",
        dialogue_state=first.dialogue_state,
    )
    assert resumed.shortcut is False
    assert resumed.dialogue_state["pending_clarification"] is None
    assert resumed.dialogue_state["slots"]["city"] == "深圳市"
    assert resumed.dialogue_state["slots"]["date_range"] == "今天"
    assert "深圳市" in resumed.graph_question and "天气" in resumed.graph_question


def test_duplicate_district_asks_city_then_restores_original_weather_task():
    first = dialogue.prepare_turn("朝阳区明天天气怎么样？")
    assert first.shortcut is True
    pending = first.dialogue_state["pending_clarification"]
    assert pending["kind"] == "ambiguous_district"
    assert pending["slots"]["district"] == "朝阳区"
    assert set(pending["candidates"]) == {"北京市", "长春市"}

    resumed = dialogue.prepare_turn(
        "北京",
        dialogue_state=first.dialogue_state,
    )
    assert resumed.shortcut is False
    assert resumed.dialogue_state["pending_clarification"] is None
    assert resumed.dialogue_state["slots"]["city"] == "北京市"
    assert resumed.dialogue_state["slots"]["district"] == "朝阳区"
    assert resumed.dialogue_state["slots"]["date_range"] == "明天"
    assert "北京市" in resumed.graph_question and "朝阳区" in resumed.graph_question


# --------------------------------------------------------- emotion / handoff
@pytest.mark.parametrize(
    "text, emotion, suggested",
    [
        ("谢谢，回答很清楚", "positive", False),
        ("这个结果让我有点失望", "negative", False),
        ("你这是什么破服务，我要投诉", "angry", True),
        ("账户异常，资金被扣了，请救命", "distress", True),
    ],
)
def test_emotion_thresholds(text, emotion, suggested):
    assert dialogue.detect_emotion(text) == (emotion, suggested)


def test_handoff_keyword_is_first_and_streams_without_delta(env, monkeypatch):
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "")
    events = list(
        stream_answer(
            "气死我了，转 人 工",
            user_id="user",
            conversation_id="conv-handoff",
            selected_products=["005827"],
        )
    )
    assert [event["type"] for event in events] == ["meta", "stage", "done"]
    assert events[0]["intent"] == "handoff"
    assert events[1]["stage"] == "handoff"
    result = events[-1]["result"]
    assert result.answer == dialogue.HANDOFF_ANSWER
    assert result.intent == "handoff"
    assert result.answer_source == "handoff"
    assert result.refused is False and result.refusal_type is None
    assert result.citations == []
    assert result.handoff_requested is True
    assert result.emotion == "angry"
    assert result.dialogue_state["last_intent"] == "handoff"
    assert result.dialogue_state["last_selected_products"] == ["005827"]
    assert DISCLAIMER not in result.answer
    assert env.intent_calls == []
    assert env.embed_calls == []
    assert env.milvus.search_calls == []
    assert env.rerank_calls == []
    assert env.stream_calls == []
    assert env.weather_calls == []
    assert env.web_search_calls == []


def test_blank_handoff_setting_falls_back_to_default(monkeypatch):
    monkeypatch.setattr(settings, "HANDOFF_KEYWORD", "   ")
    assert dialogue.handoff_keyword() == "转人工"
    assert dialogue.contains_handoff_keyword("请帮我转 人 工") is True


# ------------------------------------------------------- public result / flow
def test_clarification_round_is_not_turned_into_no_evidence(env):
    events = list(stream_answer("管理费是多少？"))
    assert [event["type"] for event in events] == ["meta", "delta", "done"]
    result = events[-1]["result"]
    assert result.intent == "product_qa"
    assert result.answer_source == "kb"
    assert result.refused is False and result.refusal_type is None
    assert result.citations == []
    assert "哪一只基金" in result.answer
    assert DISCLAIMER in result.answer
    assert result.dialogue_state["pending_clarification"]["kind"] == "missing_product"
    assert env.embed_calls == []
    assert env.milvus.search_calls == []


def test_queried_funds_include_inherited_product_and_keep_first_code_order(env):
    first = answer_question(
        "易方达蓝筹精选混合A的管理费是多少？",
        conversation_id="conv-product",
    )
    assert _codes(first) == ["005827"]

    env.rewrite_response = "易方达蓝筹精选混合A的托管费是多少？"
    second = answer_question(
        "那托管费呢？",
        history=[
            {"role": "user", "content": "易方达蓝筹精选混合A的管理费是多少？"},
            {"role": "assistant", "content": first.answer},
        ],
        dialogue_state=first.dialogue_state,
        conversation_id="conv-product",
    )
    assert second.intent == "product_qa"
    assert _codes(second) == ["005827"]
    assert second.dialogue_state["slots"]["fee_type"] == "托管费"
    assert "易方达蓝筹精选混合A" in second.rewritten_query


def test_weather_recovery_runs_tool_with_restored_city(env):
    first = answer_question("今天天气怎么样？", conversation_id="conv-weather")
    assert first.intent == "weather"
    assert first.answer_source == "weather"
    assert first.citations == []
    assert WEATHER_DISCLAIMER in first.answer
    assert first.dialogue_state["pending_clarification"]["kind"] == "missing_city"

    second = answer_question(
        "深圳",
        dialogue_state=first.dialogue_state,
        conversation_id="conv-weather",
    )
    assert second.intent == "weather"
    assert second.answer_source == "weather"
    assert second.dialogue_state["pending_clarification"] is None
    assert second.dialogue_state["slots"]["city"] == "深圳市"
    assert second.queried_funds == []
    assert len(env.weather_calls) == 1
    assert "深圳市" in env.weather_calls[0]


def test_no_evidence_never_auto_suggests_handoff(env):
    env.judge_response = {"sufficient": False, "reason": "证据不足"}
    result = answer_question("易方达蓝筹精选混合A的冷门信息是什么？")
    assert result.refusal_type == "no_evidence"
    assert result.handoff_suggested is False
    assert _codes(result) == ["005827"]


# ---------------------------------------------------------------- observability
class _Root:
    def __init__(self, trace_id: str = "trace-v2"):
        self.trace_id = trace_id
        self.updates: list[dict] = []
        self.ended = False

    def update(self, **kwargs):
        self.updates.append(kwargs)

    def end(self):
        self.ended = True

    def start_observation(self, **kwargs):
        return _Root(self.trace_id)

    @property
    def metadata(self) -> dict:
        merged: dict = {}
        for update in self.updates:
            merged.update(update.get("metadata") or {})
        return merged


class _Client:
    def __init__(self, exists: bool = True, fail_score: bool = False):
        self.roots = []
        self.exists = exists
        self.fail_score = fail_score
        self.scores = []
        self.updates = []
        self.flush_count = 0

    def start_observation(self, **kwargs):
        root = _Root()
        self.roots.append(root)
        return root

    def update_trace(self, **kwargs):
        self.updates.append(kwargs)

    def create_score(self, **kwargs):
        if self.fail_score:
            raise RuntimeError("score failed")
        self.scores.append(kwargs)

    def flush(self):
        self.flush_count += 1

    @property
    def api(self):
        client = self

        class Observations:
            def get_many(self, **kwargs):
                return {"data": [{"trace_id": kwargs["trace_id"]}] if client.exists else []}

        class API:
            observations = Observations()

        return API()


def _enable_langfuse(monkeypatch):
    monkeypatch.setattr(settings, "LANGFUSE_HOST", "http://langfuse.invalid")
    monkeypatch.setattr(settings, "LANGFUSE_PUBLIC_KEY", "pk-test")
    monkeypatch.setattr(settings, "LANGFUSE_SECRET_KEY", "sk-test")
    observability.reset_observability()


def test_trace_metadata_helpers_success_and_feedback_values(monkeypatch):
    _enable_langfuse(monkeypatch)
    client = _Client()
    monkeypatch.setattr(observability, "_get_client", lambda: client)
    trace = observability.start_trace(
        question="q",
        user_id="admin",
        conversation_id="conv",
        metadata={
            "session_id": "conv",
            "selected_products": ["005827"],
            "slots": {"fund_code": "005827"},
            "emotion": "neutral",
            "handoff_suggested": False,
            "handoff_requested": False,
            "queried_funds": [],
        },
    )
    assert trace.trace_id == "trace-v2"
    trace.finish(output={"answer": "ok"})
    assert observability.update_trace_metadata("trace-v2", ticket_no="HD-20261222-0001") is True
    assert client.updates[-1]["metadata"] == {"ticket_no": "HD-20261222-0001"}

    assert observability.record_user_feedback("trace-v2", "up", user_id="admin") is True
    assert observability.record_user_feedback("trace-v2", "down") is True
    assert client.scores[0] == {
        "name": "user_feedback",
        "value": 1,
        "trace_id": "trace-v2",
        "data_type": "NUMERIC",
        "metadata": {"user_id": "admin"},
    }
    assert client.scores[1]["value"] == 0
    assert client.scores[1]["metadata"] is None


def test_trace_helpers_swallow_missing_unknown_and_sdk_failures(monkeypatch):
    _enable_langfuse(monkeypatch)
    client = _Client(exists=False)
    monkeypatch.setattr(observability, "_get_client", lambda: client)
    assert observability.update_trace_metadata("unknown", ticket_no="x") is False
    assert observability.record_user_feedback("unknown", "up") is False
    assert client.scores == []

    client.exists = True
    client.fail_score = True
    assert observability.record_user_feedback("remote-trace", "up") is False
    assert observability.record_user_feedback("", "up") is False
    assert observability.record_user_feedback("remote-trace", "sideways") is False
    monkeypatch.setattr(observability, "_get_client", lambda: None)
    assert observability.update_trace_metadata("remote-trace", x=1) is False


def test_every_round_trace_metadata_contains_v2_fields(env, monkeypatch):
    _enable_langfuse(monkeypatch)
    client = _Client()
    monkeypatch.setattr(observability, "_get_client", lambda: client)

    result = answer_question(
        "易方达蓝筹精选混合A的管理费是多少？",
        user_id="user",
        conversation_id="conv-meta",
        selected_products=["005827", "110006"],
    )
    assert result.trace_id == "trace-v2"
    metadata = client.roots[-1].metadata
    for key in (
        "user_id",
        "session_id",
        "selected_products",
        "slots",
        "emotion",
        "handoff_suggested",
        "handoff_requested",
        "queried_funds",
    ):
        assert key in metadata
    assert metadata["user_id"] == "user"
    assert metadata["session_id"] == "conv-meta"
    assert metadata["selected_products"] == ["005827", "110006"]
    assert metadata["slots"]["fund_code"] == "005827"
    assert metadata["queried_funds"][0]["fund_code"] == "005827"
