from __future__ import annotations

import copy
import json
import re
from datetime import datetime, timedelta, timezone

from pymongo.errors import DuplicateKeyError

from config.fund_catalog import FUND_CATALOG
from utils import mongo_utils
from web.common.auth import CurrentUser, RequestIdentity
from web.query_server.services import chat as chat_service
from web.query_server.services import handoffs
from web.query_server.services import holdings as holding_service
from web.query_server.services import observability as observation_service
from web.query_server.services import workflow_adapter
from web.query_server.services.conversations import serialize_message
from web.query_server.services.workflow_adapter import AnswerResultView


def _result(
    answer: str = "最终回答",
    *,
    intent: str = "product_qa",
    dialogue_state: dict | None = None,
    queried_funds: list[dict] | None = None,
    trace_id: str | None = "trace-v2",
    handoff_suggested: bool = False,
    handoff_requested: bool = False,
    answer_source: str | None = None,
    refused: bool = False,
) -> AnswerResultView:
    return AnswerResultView(
        answer=answer,
        refused=refused,
        refusal_type="no_evidence" if refused else None,
        citations=[],
        rewritten_query="rewritten",
        intent=intent,
        trace_id=trace_id,
        latency_ms=123,
        model="fake",
        answer_source=answer_source or ("refusal" if refused else "kb"),
        dialogue_state=dialogue_state or {},
        queried_funds=queried_funds or [],
        handoff_suggested=handoff_suggested,
        handoff_requested=handoff_requested,
    )


def test_holding_lookup_projection_uses_inclusion_only(monkeypatch):
    captured: dict = {}

    class Collection:
        @staticmethod
        def find(query, projection):
            captured["query"] = query
            captured["projection"] = projection
            return []

    monkeypatch.setattr(
        mongo_utils, "get_collection", lambda name: Collection()
    )
    identity = RequestIdentity(
        authenticated=True, user_id="user", role="user"
    )

    assert holding_service.holding_codes(identity) == set()
    assert captured["query"] == {"username": "user"}
    projection = captured["projection"]
    assert projection == {"_id": 0, "fund_code": 1}
    included = {key for key, value in projection.items() if value == 1}
    excluded = {key for key, value in projection.items() if value == 0}
    assert included.isdisjoint(excluded)


def _insert_holding(database, username: str, code: str) -> None:
    database.get_collection("holdings").insert_one(
        {"_id": f"{username}:{code}", "username": username, "fund_code": code}
    )


def _insert_conversation(database, conversation_id: str, owner: str) -> dict:
    now = datetime(2026, 12, 22, 1, tzinfo=timezone.utc)
    document = {
        "_id": conversation_id,
        "user_id": owner,
        "title": "历史会话",
        "message_count": 0,
        "created_at": now,
        "updated_at": now,
    }
    database.get_collection("conversations").insert_one(document)
    return document


def _guest_id(client) -> str:
    assert client.get("/api/conversations").status_code == 200
    guest_id = client.cookies.get("finrag_guest")
    assert guest_id
    return guest_id


def _parse_sse(body: str) -> list[tuple[str, dict]]:
    events = []
    for block in re.split(r"\r?\n\r?\n", body.strip()):
        if not block:
            continue
        name = "message"
        data: list[str] = []
        for line in block.splitlines():
            if line.startswith("event:"):
                name = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                data.append(line.split(":", 1)[1].lstrip())
        events.append((name, json.loads("\n".join(data))))
    return events


def test_holdings_projection_and_startup_index_names(database, make_client, monkeypatch):
    _insert_holding(database, "alice", "005827")
    _insert_holding(database, "alice", "110006")
    _insert_holding(database, "alice", "not-a-code")
    _insert_holding(database, "bob", "110037")

    guest = make_client()
    assert guest.get("/api/holdings").json() == {
        "authenticated": False,
        "items": [],
    }

    alice = make_client(CurrentUser("alice", "user", account_id="ACCT-INTERNAL"))
    response = alice.get("/api/holdings")
    assert response.status_code == 200
    assert response.json() == {
        "authenticated": True,
        "items": [
            {
                "fund_code": "005827",
                "product_name": "易方达蓝筹精选混合型证券投资基金",
                "short_name": "易方达蓝筹精选混合A",
                "share_class": "A",
            },
            {
                "fund_code": "110006",
                "product_name": "易方达货币市场基金",
                "short_name": "易方达货币A",
                "share_class": "A",
            },
        ],
    }
    assert "ACCT-INTERNAL" not in response.text
    assert "username" not in response.text
    me = alice.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["user"] == {"username": "alice", "role": "user"}
    assert "account_id" not in me.text

    from web.query_server import main

    class Admin:
        @staticmethod
        def command(_name):
            return {"ok": 1}

    class Client:
        admin = Admin()

    monkeypatch.setattr(main.mongo_utils, "get_mongo_client", lambda: Client())
    main._initialize_mongo()
    holding_indexes = database.get_collection("holdings").indexes
    ticket_indexes = database.get_collection("handoff_tickets").indexes
    assert any(
        item["name"] == "uniq_holding_user_fund" and item["unique"] is True
        for item in holding_indexes
    )
    assert {
        item["name"] for item in ticket_indexes
    } == {
        "uniq_handoff_ticket_no",
        "idx_handoff_conversation_created",
        "idx_handoff_account_created",
    }
    assert next(
        item for item in ticket_indexes if item["name"] == "uniq_handoff_ticket_no"
    )["unique"] is True


def test_guest_conversation_crud_is_isolated_from_other_guests_and_login(
    database, make_client, alice
):
    guest_one = make_client()
    guest_two = make_client()
    guest_one_id = _guest_id(guest_one)
    guest_two_id = _guest_id(guest_two)
    assert guest_one_id != guest_two_id

    created = guest_one.post("/api/conversations")
    assert created.status_code == 201
    conversation_id = created.json()["id"]
    stored = database.get_collection("conversations").find_one(
        {"_id": conversation_id}
    )
    assert stored["user_id"] == f"guest:{guest_one_id}"
    assert "dialogue_state" in stored
    assert "dialogue_state" not in created.json()

    assert [item["id"] for item in guest_one.get("/api/conversations").json()["items"]] == [
        conversation_id
    ]
    assert guest_two.get("/api/conversations").json() == {"items": []}
    assert guest_two.get(f"/api/conversations/{conversation_id}/messages").status_code == 404
    assert guest_two.delete(f"/api/conversations/{conversation_id}").status_code == 404

    alice_client = make_client(alice)
    assert alice_client.get("/api/conversations").json() == {"items": []}
    assert alice_client.get(f"/api/conversations/{conversation_id}/messages").status_code == 404
    assert alice_client.delete(f"/api/conversations/{conversation_id}").status_code == 404

    assert guest_one.delete(f"/api/conversations/{conversation_id}").json() == {"ok": True}
    assert database.get_collection("conversations").find_one({"_id": conversation_id}) is None


def test_selected_products_and_dialogue_state_are_passed_and_persisted(
    database, make_client, alice, monkeypatch
):
    _insert_holding(database, "alice", "110006")
    _insert_conversation(database, "legacy-no-state", "alice")
    captured: dict = {}
    returned_state = {
        "version": 1,
        "last_intent": "product_qa",
        "slots": {"fund_code": "110006", "city": None, "ignored": "x"},
        "pending_clarification": None,
        "last_products": [],
        "last_selected_products": ["bad-state-value"],
        "last_question": "wrong",
        "updated_at": "2026-12-22T01:02:03.000Z",
    }

    def fake_answer(question, **kwargs):
        captured.update(question=question, **kwargs)
        return _result(dialogue_state=returned_state)

    monkeypatch.setattr(workflow_adapter, "answer_question", fake_answer)
    client = make_client(alice)
    response = client.post(
        "/api/chat",
        json={
            "conversation_id": "legacy-no-state",
            "question": "它的费率是什么",
            "selected_products": ["110006", "005827", "110006", "unknown"],
        },
    )
    assert response.status_code == 200
    assert captured["selected_products"] == ["110006"]
    assert captured["dialogue_state"] == {
        "version": 1,
        "last_intent": None,
        "slots": {},
        "pending_clarification": None,
        "last_products": [],
        "last_selected_products": [],
        "last_question": "",
        "updated_at": captured["dialogue_state"]["updated_at"],
    }
    stored = database.get_collection("conversations").find_one(
        {"_id": "legacy-no-state"}
    )
    assert stored["dialogue_state"]["slots"] == {"fund_code": "110006"}
    assert stored["dialogue_state"]["last_selected_products"] == ["110006"]
    assert stored["dialogue_state"]["last_question"] == "它的费率是什么"
    assert stored["dialogue_state"]["last_intent"] == "product_qa"
    assert "ignored" not in stored["dialogue_state"]["slots"]
    assert "dialogue_state" not in response.json()["assistant_message"]
    assert "last_selected_products" not in response.text

    guest = make_client()
    guest_id = _guest_id(guest)
    guest_conversation = guest.post("/api/conversations").json()["id"]
    guest_capture: dict = {}

    def fake_guest_answer(question, **kwargs):
        guest_capture.update(kwargs)
        return _result()

    monkeypatch.setattr(workflow_adapter, "answer_question", fake_guest_answer)
    guest_response = guest.post(
        "/api/chat",
        json={
            "conversation_id": guest_conversation,
            "question": "问题",
            "selected_products": ["110006"],
        },
    )
    assert guest_response.status_code == 200
    assert guest_capture["selected_products"] == []
    guest_doc = database.get_collection("conversations").find_one(
        {"_id": guest_conversation}
    )
    assert guest_doc["user_id"] == f"guest:{guest_id}"
    assert guest_doc["dialogue_state"]["last_selected_products"] == []


def test_guest_hint_is_appended_once_to_persisted_final_answer(
    database, make_client, monkeypatch
):
    hint = "温馨提示：登录后可查询您已购买的基金产品与最新信息。"
    monkeypatch.setattr(
        workflow_adapter,
        "answer_question",
        lambda *_args, **_kwargs: _result(answer=f"普通回答\n\n{hint}"),
    )
    client = make_client()
    _guest_id(client)
    conversation_id = client.post("/api/conversations").json()["id"]
    response = client.post(
        "/api/chat",
        json={"conversation_id": conversation_id, "question": "问题"},
    )
    assistant = response.json()["assistant_message"]
    assert assistant["content"] == f"普通回答\n\n{hint}"
    assert assistant["content"].count(hint) == 1
    stored = database.get_collection("messages").documents[-1]
    assert stored["content"] == assistant["content"]
    history = client.get(f"/api/conversations/{conversation_id}/messages").json()
    assert history["items"][-1]["content"] == assistant["content"]

    refusal = _result(
        answer="抱歉，当前知识库中未找到可靠依据。",
        refused=True,
    )
    monkeypatch.setattr(
        workflow_adapter,
        "answer_question",
        lambda *_args, **_kwargs: refusal,
    )
    refused_response = client.post(
        "/api/chat",
        json={"conversation_id": conversation_id, "question": "拒答问题"},
    )
    assert refused_response.json()["assistant_message"]["refused"] is True
    assert refused_response.json()["assistant_message"]["content"].endswith(hint)

    manual = client.post(
        "/api/handoff",
        json={"conversation_id": conversation_id},
    )
    assert manual.status_code == 200
    assert manual.json()["assistant_message"]["content"].endswith(hint)
    assert manual.json()["assistant_message"]["handoff"]["simulated"] is True

    def broken_stream(*_args, **_kwargs):
        raise RuntimeError("workflow unavailable")

    monkeypatch.setattr(workflow_adapter, "stream_answer", broken_stream)
    error_response = client.post(
        "/api/chat/stream",
        json={"conversation_id": conversation_id, "question": "错误问题"},
    )
    error_events = _parse_sse(error_response.text)
    assert error_events[-1][0] == "error"
    assert hint not in error_events[-1][1]["assistant_message"]["content"]


def test_fund_links_use_catalog_and_holdings_and_suggestion_does_not_create_ticket(
    database, make_client, alice, monkeypatch
):
    _insert_holding(database, "alice", "110006")
    monkeypatch.setattr(
        workflow_adapter,
        "answer_question",
        lambda *_args, **_kwargs: _result(
            queried_funds=[
                {"fund_code": "110006", "product_name": "held"},
                {"fund_code": "005827", "product_name": "fake name"},
                {"fund_code": "005827", "product_name": "duplicate"},
                {"fund_code": "999999", "product_name": "unknown"},
            ],
            handoff_suggested=True,
        ),
    )
    client = make_client(alice)
    conversation_id = client.post("/api/conversations").json()["id"]
    response = client.post(
        "/api/chat",
        json={"conversation_id": conversation_id, "question": "蓝筹精选"},
    )
    assert response.status_code == 200
    assistant = response.json()["assistant_message"]
    assert assistant["handoff_suggested"] is True
    assert assistant["handoff"] is None
    assert assistant["fund_links"] == [
        {
            "fund_code": "005827",
            "fund_name": "易方达蓝筹精选混合型证券投资基金",
            "short_name": "易方达蓝筹精选混合A",
            "url": "/mock/fund/005827",
            "label": "查看 易方达蓝筹精选混合A 模拟基金页",
        }
    ]
    assert database.get_collection("handoff_tickets").documents == []
    stored = database.get_collection("messages").documents[-1]
    assert stored["fund_links"] == assistant["fund_links"]
    assert "handoff_requested" not in assistant
    history = client.get(f"/api/conversations/{conversation_id}/messages").json()
    assert history["items"][-1]["fund_links"] == assistant["fund_links"]


def test_message_v2_fallbacks_and_internal_fields_are_not_serialized():
    created_at = datetime(2026, 12, 22, tzinfo=timezone.utc)
    legacy = {
        "_id": "legacy",
        "role": "assistant",
        "content": "旧回答",
        "citations": [],
        "refused": False,
        "refusal_type": None,
        "intent": "product_qa",
        "trace_id": None,
        "latency_ms": 1,
        "feedback": None,
        "created_at": created_at,
    }
    view = serialize_message(legacy, "user")
    assert view["handoff_suggested"] is False
    assert view["handoff"] is None
    assert view["fund_links"] == []

    internal = {
        **legacy,
        "handoff_requested": True,
        "dialogue_state": {"last_intent": "handoff"},
        "account_id": "ACCT-INTERNAL",
        "handoff": {
            "ticket_no": "HD-20261222-0001",
            "agent_badge_no": "WRONG",
            "agent_name": "wrong",
            "simulated": False,
            "account_id": "ACCT-INTERNAL",
        },
    }
    hidden = serialize_message(internal, "admin")
    assert hidden["handoff"] == {
        "ticket_no": "HD-20261222-0001",
        "agent_badge_no": "CS-1024",
        "agent_name": "人工客服（模拟）",
        "simulated": True,
    }
    assert "handoff_requested" not in hidden
    assert "dialogue_state" not in hidden
    assert "account_id" not in hidden
    assert "account_id" not in json.dumps(hidden, ensure_ascii=False)


def test_keyword_handoff_sync_creates_ticket_context_and_fixed_message(
    database, make_client, monkeypatch
):
    _insert_holding(database, "alice", "110006")
    now = datetime(2026, 12, 22, 2, tzinfo=timezone.utc)
    _insert_conversation(database, "handoff-conv", "alice")
    messages = database.get_collection("messages")
    for index in range(14):
        messages.insert_one(
            {
                "_id": f"history-{index:02d}",
                "conversation_id": "handoff-conv",
                "user_id": "alice",
                "role": "user" if index % 2 == 0 else "assistant",
                "content": (
                    "password: secret-value token=abc123"
                    if index == 12
                    else f"历史-{index}"
                ),
                "trace_id": "trace-history" if index == 13 else None,
                "created_at": now + timedelta(seconds=index),
            }
        )
    state = {
        "version": 1,
        "last_intent": "product_qa",
        "slots": {"fund_code": "110006", "city": None},
        "pending_clarification": None,
        "last_products": [],
        "last_selected_products": [],
        "last_question": "旧问题",
        "updated_at": "2026-12-22T02:00:00.000Z",
    }
    captured_metadata = {}
    monkeypatch.setattr(
        observation_service,
        "update_trace_metadata",
        lambda trace_id, **metadata: captured_metadata.update(
            trace_id=trace_id, **metadata
        )
        or True,
    )
    result = _result(
        answer="正在为您转接人工客服（模拟）…",
        intent="handoff",
        dialogue_state=state,
        trace_id="trace-handoff",
        handoff_requested=True,
        answer_source="handoff",
    )
    monkeypatch.setattr(
        workflow_adapter,
        "answer_question",
        lambda *_args, **_kwargs: result,
    )
    client = make_client(
        CurrentUser("alice", "user", account_id="ACCT-INTERNAL-0001")
    )
    response = client.post(
        "/api/chat",
        json={
            "conversation_id": "handoff-conv",
            "question": "请转人工",
            "selected_products": ["110006", "005827"],
        },
    )
    assert response.status_code == 200
    payload = response.json()
    assistant = payload["assistant_message"]
    ticket = database.get_collection("handoff_tickets").documents[0]
    expected_ticket_no = "HD-20261222-0001"
    assert ticket["ticket_no"] == expected_ticket_no
    assert ticket["trigger"] == "keyword"
    assert ticket["account_id"] == "ACCT-INTERNAL-0001"
    assert ticket["user_id"] == "alice"
    assert ticket["agent_badge_no"] == "CS-1024"
    assert ticket["agent_name"] == "人工客服（模拟）"
    assert ticket["simulated"] is True
    assert ticket["status"] == "open_simulated"
    context = ticket["context"]
    assert set(context) == {
        "recent_turns",
        "last_intent",
        "slots",
        "selected_products",
        "last_question",
        "trace_id",
    }
    assert len(context["recent_turns"]) == 12
    assert context["recent_turns"][-1] == {"role": "user", "content": "请转人工"}
    assert "secret-value" not in json.dumps(context, ensure_ascii=False)
    assert "abc123" not in json.dumps(context, ensure_ascii=False)
    assert context["last_intent"] == "handoff"
    assert context["slots"] == {"fund_code": "110006"}
    assert context["selected_products"] == ["110006"]
    assert context["last_question"] == "请转人工"
    assert context["trace_id"] == "trace-handoff"
    assert captured_metadata == {
        "trace_id": "trace-handoff",
        "ticket_no": expected_ticket_no,
    }
    assert assistant["content"] == (
        f"您好，您已进入人工客服演示。工单号：{expected_ticket_no}，"
        "人工客服工牌号：CS-1024。当前为模拟服务，不会接入真实坐席。"
        "请保留工单号以便后续演示。"
    )
    assert assistant["intent"] == "handoff"
    assert assistant["answer_source"] == "handoff"
    assert assistant["refused"] is False
    assert assistant["citations"] == []
    assert assistant["handoff"] == {
        "ticket_no": expected_ticket_no,
        "agent_badge_no": "CS-1024",
        "agent_name": "人工客服（模拟）",
        "simulated": True,
    }
    assert "ACCT-INTERNAL-0001" not in response.text
    assert "context" not in json.dumps(assistant, ensure_ascii=False)
    assert stored_handoff_matches(database, assistant)


def stored_handoff_matches(database, assistant: dict) -> bool:
    stored = database.get_collection("messages").find_one({"id": assistant["id"]})
    if stored is None:
        stored = database.get_collection("messages").find_one({"_id": assistant["id"]})
    return (
        stored is not None
        and stored["content"] == assistant["content"]
        and stored["handoff"] == assistant["handoff"]
    )


def test_keyword_handoff_stream_has_normal_done_guest_hint_and_no_error(
    database, make_client, monkeypatch
):
    guest = make_client()
    guest_id = _guest_id(guest)
    conversation_id = guest.post("/api/conversations").json()["id"]
    result = _result(
        answer="正在转接",
        intent="handoff",
        trace_id=None,
        handoff_requested=True,
        answer_source="handoff",
    )

    def stream(*_args, **_kwargs):
        return iter(
            [
                {"type": "meta", "intent": "handoff", "rewritten_query": "", "refused": False},
                {
                    "type": "stage",
                    "stage": "handoff",
                    "message": "正在转接人工客服（模拟）…",
                },
                {"type": "done", "result": result},
            ]
        )

    monkeypatch.setattr(workflow_adapter, "stream_answer", stream)
    response = guest.post(
        "/api/chat/stream",
        json={"conversation_id": conversation_id, "question": "转人工"},
    )
    assert response.status_code == 200
    events = _parse_sse(response.text)
    assert [name for name, _data in events] == ["meta", "stage", "done"]
    assistant = events[-1][1]["assistant_message"]
    assert assistant["intent"] == "handoff"
    assert assistant["answer_source"] == "handoff"
    assert assistant["content"].endswith(
        "温馨提示：登录后可查询您已购买的基金产品与最新信息。"
    )
    assert assistant["content"].count("温馨提示：登录后可查询") == 1
    ticket = database.get_collection("handoff_tickets").documents[0]
    assert ticket["user_id"] == f"guest:{guest_id}"
    assert ticket["account_id"] == f"guest:{guest_id}"
    assert ticket["context"]["recent_turns"] == [
        {"role": "user", "content": "转人工"}
    ]
    assert "error" not in response.text
    assert "account_id" not in response.text


def test_manual_handoff_checks_owner_uses_last_trace_and_increments_ticket_no(
    database, make_client, monkeypatch
):
    _insert_conversation(database, "manual-conv", "alice")
    now = datetime(2026, 12, 22, 3, tzinfo=timezone.utc)
    messages = database.get_collection("messages")
    messages.insert_one(
        {
            "_id": "u1",
            "conversation_id": "manual-conv",
            "user_id": "alice",
            "role": "user",
            "content": "蓝筹精选怎么样",
            "created_at": now,
        }
    )
    messages.insert_one(
        {
            "_id": "a1",
            "conversation_id": "manual-conv",
            "user_id": "alice",
            "role": "assistant",
            "content": "客观说明",
            "trace_id": "trace-last",
            "created_at": now + timedelta(seconds=1),
        }
    )
    database.get_collection("conversations").find_one_and_update(
        {"_id": "manual-conv"},
        {"$set": {"message_count": 2, "updated_at": now + timedelta(seconds=1)}},
    )
    metadata = {}
    monkeypatch.setattr(
        observation_service,
        "update_trace_metadata",
        lambda trace_id, **value: metadata.update(trace_id=trace_id, **value) or True,
    )
    client = make_client(
        CurrentUser("alice", "user", account_id="ACCT-INTERNAL-0002")
    )
    assert make_client(CurrentUser("bob", "user")).post(
        "/api/handoff", json={"conversation_id": "manual-conv"}
    ).status_code == 404

    first = client.post("/api/handoff", json={"conversation_id": "manual-conv"})
    assert first.status_code == 200
    assert set(first.json()) == {
        "ticket_no",
        "agent_badge_no",
        "agent_name",
        "simulated",
        "assistant_message",
    }
    assert first.json()["ticket_no"] == "HD-20261222-0001"
    assert first.json()["assistant_message"]["handoff"]["ticket_no"] == "HD-20261222-0001"
    ticket = database.get_collection("handoff_tickets").documents[0]
    assert ticket["trigger"] == "user_action"
    assert ticket["user_id"] == "alice"
    assert ticket["account_id"] == "ACCT-INTERNAL-0002"
    assert ticket["context"]["recent_turns"] == [
        {"role": "user", "content": "蓝筹精选怎么样"},
        {"role": "assistant", "content": "客观说明"},
    ]
    assert ticket["context"]["trace_id"] == "trace-last"
    assert metadata == {
        "trace_id": "trace-last",
        "ticket_no": "HD-20261222-0001",
    }
    conversation = database.get_collection("conversations").find_one(
        {"_id": "manual-conv"}
    )
    assert conversation["message_count"] == 3
    assert "ACCT-INTERNAL-0002" not in first.text
    assert "user_id" not in first.text

    second = client.post("/api/handoff", json={"conversation_id": "manual-conv"})
    assert second.json()["ticket_no"] == "HD-20261222-0002"


def test_ticket_numbers_retry_unique_conflicts_and_reset_on_next_day(
    database, monkeypatch
):
    tickets = database.get_collection("handoff_tickets")
    original_insert = tickets.insert_one
    inserted_conflict = False

    def conflicting_insert(document):
        nonlocal inserted_conflict
        if not inserted_conflict:
            inserted_conflict = True
            original_insert(
                {
                    **copy.deepcopy(document),
                    "_id": "concurrent-winner",
                    "ticket_no": "HD-20261222-0001",
                }
            )
            raise DuplicateKeyError("duplicate ticket_no")
        return original_insert(document)

    monkeypatch.setattr(tickets, "insert_one", conflicting_insert)
    context = {
        "recent_turns": [],
        "last_intent": None,
        "slots": {},
        "selected_products": [],
        "last_question": "",
        "trace_id": None,
    }
    ticket = handoffs.create_ticket(
        conversation_id="c",
        user_id="alice",
        account_id="ACCT-INTERNAL",
        trigger="user_action",
        context=context,
        created_at=datetime(2026, 12, 22, 1, tzinfo=timezone.utc),
    )
    assert ticket["ticket_no"] == "HD-20261222-0002"

    tickets.documents.clear()
    monkeypatch.setattr(tickets, "insert_one", original_insert)
    day_one = handoffs.create_ticket(
        conversation_id="c",
        user_id="alice",
        account_id="ACCT-INTERNAL",
        trigger="keyword",
        context=context,
        created_at=datetime(2026, 12, 22, 23, 59, tzinfo=timezone.utc),
    )
    day_two = handoffs.create_ticket(
        conversation_id="c",
        user_id="alice",
        account_id="ACCT-INTERNAL",
        trigger="keyword",
        context=context,
        created_at=datetime(2026, 12, 23, 0, 1, tzinfo=timezone.utc),
    )
    assert day_one["ticket_no"] == "HD-20261222-0001"
    assert day_two["ticket_no"] == "HD-20261223-0001"


def test_mock_fund_pages_are_public_safe_and_limited_to_catalog(make_client):
    client = make_client()
    for product in FUND_CATALOG:
        response = client.get(f"/mock/fund/{product.fund_code}")
        assert response.status_code == 200
        assert product.product_name in response.text
        assert product.fund_code in response.text
        assert "本页面仅用于产品演示，不代表真实交易、净值或申购入口。" in response.text
        assert "<script" not in response.text.lower()
        assert "href=" not in response.text.lower()
        assert response.headers["x-content-type-options"] == "nosniff"
        assert "default-src 'none'" in response.headers["content-security-policy"]
    missing = client.get("/mock/fund/999999")
    assert missing.status_code == 404
    assert "未找到该模拟基金页" in missing.text


def test_feedback_calls_langfuse_helper_for_guest_and_failure_is_best_effort(
    database, make_client, monkeypatch
):
    from processor.query_processor import observability as processor_observability

    captured = {}

    def record(trace_id, value, *, user_id):
        captured.update(trace_id=trace_id, value=value, user_id=user_id)
        return True

    monkeypatch.setattr(
        processor_observability,
        "record_user_feedback",
        record,
        raising=False,
    )
    guest = make_client()
    guest_id = _guest_id(guest)
    database.get_collection("messages").insert_one(
        {
            "_id": "feedback-message",
            "conversation_id": "c",
            "user_id": f"guest:{guest_id}",
            "role": "assistant",
            "content": "answer",
            "trace_id": "trace-feedback",
            "feedback": None,
            "created_at": datetime(2026, 12, 22, tzinfo=timezone.utc),
        }
    )
    response = guest.post(
        "/api/messages/feedback-message/feedback",
        json={"value": "down"},
    )
    assert response.status_code == 200
    assert captured == {
        "trace_id": "trace-feedback",
        "value": "down",
        "user_id": f"guest:{guest_id}",
    }

    def broken(*_args, **_kwargs):
        raise RuntimeError("langfuse unavailable")

    monkeypatch.setattr(
        processor_observability,
        "record_user_feedback",
        broken,
        raising=False,
    )
    fallback = guest.post(
        "/api/messages/feedback-message/feedback",
        json={"value": "up"},
    )
    assert fallback.status_code == 200
    assert fallback.json() == {"ok": True, "feedback": "up"}
    assert database.get_collection("messages").find_one(
        {"_id": "feedback-message"}
    )["feedback"] == "up"


def test_observability_wrapper_returns_false_when_helper_is_unavailable(
    monkeypatch,
):
    from processor.query_processor import observability as processor_observability

    monkeypatch.delattr(
        processor_observability,
        "record_user_feedback",
        raising=False,
    )
    assert (
        observation_service.record_user_feedback(
            "trace",
            "up",
            user_id="guest:00000000-0000-4000-8000-000000000000",
        )
        is False
    )
