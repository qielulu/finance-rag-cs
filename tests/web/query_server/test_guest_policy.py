from __future__ import annotations

import json
import re
from datetime import datetime, timezone

import pytest

from web.common.auth import CurrentUser
from web.query_server.services import mock_adapter, workflow_adapter
from web.query_server.services.workflow_adapter import AnswerResultView


LOGIN_HINT = "温馨提示：登录后可查询您已购买的基金产品与最新信息。"
LOGIN_TEXT = "登录后可使用天气查询、通用问答与闲聊等更多功能。请点击“去登录”继续。"


def _result(*, login_required: bool = False) -> AnswerResultView:
    return AnswerResultView(
        answer=LOGIN_TEXT if login_required else "普通回答",
        refused=False,
        refusal_type=None,
        citations=[],
        rewritten_query="深圳天气",
        intent="weather" if login_required else "product_qa",
        trace_id=None,
        latency_ms=1,
        model="rule" if login_required else "mock",
        answer_source="login_required" if login_required else "kb",
        login_required=login_required,
    )


def _parse_sse(body: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for block in re.split(r"\r?\n\r?\n", body.strip()):
        if not block.strip():
            continue
        name = "message"
        data_lines: list[str] = []
        for line in block.splitlines():
            if line.startswith("event:"):
                name = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                data_lines.append(line.split(":", 1)[1].lstrip())
        events.append((name, json.loads("\n".join(data_lines))))
    return events


@pytest.mark.parametrize(
    "user,authenticated",
    [
        (None, False),
        (CurrentUser("user", "user"), True),
        (CurrentUser("user2", "user"), True),
        (CurrentUser("admin", "admin"), True),
    ],
)
def test_sync_and_stream_pass_identity_authentication(
    make_client, monkeypatch, user, authenticated
):
    captured: list[dict] = []

    def fake_answer(question, **kwargs):
        captured.append({"endpoint": "sync", "question": question, **kwargs})
        return _result()

    def fake_stream(question, **kwargs):
        captured.append({"endpoint": "stream", "question": question, **kwargs})
        return iter(
            [
                {
                    "type": "meta",
                    "intent": "product_qa",
                    "rewritten_query": question,
                    "refused": False,
                },
                {"type": "delta", "text": "普通回答"},
                {"type": "done", "result": _result()},
            ]
        )

    monkeypatch.setattr(workflow_adapter, "answer_question", fake_answer)
    monkeypatch.setattr(workflow_adapter, "stream_answer", fake_stream)
    client = make_client(user)
    conversation_id = client.post("/api/conversations").json()["id"]

    sync = client.post(
        "/api/chat",
        json={
            "conversation_id": conversation_id,
            "question": "管理费",
            # Extra body fields must never override RequestIdentity.
            "is_authenticated": not authenticated,
        },
    )
    stream = client.post(
        "/api/chat/stream",
        json={
            "conversation_id": conversation_id,
            "question": "管理费",
            "is_authenticated": not authenticated,
        },
    )

    assert sync.status_code == 200
    assert stream.status_code == 200
    assert [item["endpoint"] for item in captured] == ["sync", "stream"]
    assert all(item["is_authenticated"] is authenticated for item in captured)
    if not authenticated:
        assert all(item["user_id"].startswith("guest:") for item in captured)


def test_guest_login_required_sync_persists_without_hint_or_controls(
    database, make_client, monkeypatch
):
    captured: dict = {}

    def fake_answer(question, **kwargs):
        captured.update(question=question, **kwargs)
        result = _result(login_required=True)
        result.queried_funds = [
            {"fund_code": "110011", "product_name": "不应展示", "short_name": "不应展示"}
        ]
        result.handoff_suggested = True
        return result

    monkeypatch.setattr(workflow_adapter, "answer_question", fake_answer)
    client = make_client()
    conversation_id = client.post("/api/conversations").json()["id"]

    response = client.post(
        "/api/chat",
        json={"conversation_id": conversation_id, "question": "深圳天气"},
    )

    assert response.status_code == 200
    assert captured["is_authenticated"] is False
    payload = response.json()
    user_message = payload["user_message"]
    assistant = payload["assistant_message"]
    assert user_message["login_required"] is False
    assert assistant["login_required"] is True
    assert assistant["answer_source"] == "login_required"
    assert assistant["content"] == LOGIN_TEXT
    assert LOGIN_HINT not in assistant["content"]
    assert assistant["refused"] is False
    assert assistant["refusal_type"] is None
    assert assistant["citations"] == []
    assert assistant["handoff"] is None
    assert assistant["handoff_suggested"] is False
    assert assistant["fund_links"] == []

    stored = database.get_collection("messages").documents[-1]
    assert stored["login_required"] is True
    assert stored["answer_source"] == "login_required"
    history = client.get(
        f"/api/conversations/{conversation_id}/messages"
    ).json()["items"]
    assert [item["login_required"] for item in history] == [False, True]


def test_guest_login_required_sse_keeps_done_protocol_and_roundtrip(
    make_client, monkeypatch
):
    def fake_stream(question, **kwargs):
        assert kwargs["is_authenticated"] is False
        return iter(
            [
                {
                    "type": "meta",
                    "intent": "weather",
                    "rewritten_query": question,
                    "refused": False,
                },
                {"type": "delta", "text": LOGIN_TEXT},
                {"type": "done", "result": _result(login_required=True)},
            ]
        )

    monkeypatch.setattr(workflow_adapter, "stream_answer", fake_stream)
    client = make_client()
    conversation_id = client.post("/api/conversations").json()["id"]

    response = client.post(
        "/api/chat/stream",
        json={"conversation_id": conversation_id, "question": "深圳天气"},
    )
    events = _parse_sse(response.text)

    assert response.status_code == 200
    assert [name for name, _data in events] == ["meta", "delta", "done"]
    assert events[1][1] == {"text": LOGIN_TEXT}
    assistant = events[-1][1]["assistant_message"]
    assert assistant["login_required"] is True
    assert assistant["answer_source"] == "login_required"
    assert assistant["content"] == LOGIN_TEXT
    assert assistant["citations"] == []
    assert assistant["refused"] is False
    assert assistant["handoff"] is None
    assert assistant["fund_links"] == []
    history = client.get(
        f"/api/conversations/{conversation_id}/messages"
    ).json()["items"]
    assert history[-1]["login_required"] is True
    assert history[-1]["content"] == LOGIN_TEXT


def test_old_messages_missing_login_required_fall_back_false(
    database, make_client
):
    now = datetime(2026, 12, 22, 8, tzinfo=timezone.utc)
    database.get_collection("conversations").insert_one(
        {
            "_id": "old-conversation",
            "user_id": "alice",
            "title": "旧会话",
            "message_count": 2,
            "created_at": now,
            "updated_at": now,
        }
    )
    for index, role in enumerate(("user", "assistant")):
        database.get_collection("messages").insert_one(
            {
                "_id": f"old-{index}",
                "conversation_id": "old-conversation",
                "user_id": "alice",
                "role": role,
                "content": "旧消息",
                "citations": [],
                "refused": False,
                "refusal_type": None,
                "answer_source": "kb",
                "created_at": now,
            }
        )

    client = make_client(CurrentUser("alice", "user"))
    items = client.get("/api/conversations/old-conversation/messages").json()["items"]
    assert [item["login_required"] for item in items] == [False, False]


def test_mock_adapter_guest_gate_and_authenticated_direct_paths(monkeypatch):
    monkeypatch.setattr(mock_adapter.time, "sleep", lambda _seconds: None)

    for question, intent in (
        ("深圳天气怎么样", "weather"),
        ("量子纠缠是什么", "general_qa"),
        ("你好，你是谁", "small_talk"),
    ):
        guest = mock_adapter.answer_question(question, is_authenticated=False)
        assert guest.login_required is True
        assert guest.answer_source == "login_required"
        assert guest.intent == intent
        assert guest.answer == LOGIN_TEXT
        assert guest.refused is False
        assert guest.citations == []
        assert guest.model == "rule"

        user = mock_adapter.answer_question(question, is_authenticated=True)
        assert user.login_required is False
        assert user.intent == intent
        assert user.answer_source == ("weather" if intent == "weather" else "general")
        assert LOGIN_TEXT not in user.answer

    events = list(mock_adapter.stream_answer("深圳天气", is_authenticated=False))
    assert [event["type"] for event in events] == ["meta", "delta", "done"]
    assert events[1]["text"] == LOGIN_TEXT


def test_workflow_adapter_real_sync_and_stream_forward_auth(monkeypatch):
    captured: list[dict] = []

    def real_answer(question, *, is_authenticated=True, **kwargs):
        captured.append(
            {
                "endpoint": "sync",
                "question": question,
                "is_authenticated": is_authenticated,
                **kwargs,
            }
        )
        return _result(login_required=True)

    def real_stream(question, *, is_authenticated=True, **kwargs):
        captured.append(
            {
                "endpoint": "stream",
                "question": question,
                "is_authenticated": is_authenticated,
                **kwargs,
            }
        )
        return iter(
            [
                {
                    "type": "meta",
                    "intent": "weather",
                    "rewritten_query": question,
                    "refused": False,
                },
                {"type": "delta", "text": LOGIN_TEXT},
                {"type": "done", "result": _result(login_required=True)},
            ]
        )

    monkeypatch.setattr(
        workflow_adapter,
        "_load_real_service",
        lambda: (real_answer, real_stream),
    )
    monkeypatch.setattr(workflow_adapter.settings, "WORKFLOW_MODE", "real")

    converted = workflow_adapter.answer_question(
        "深圳天气",
        is_authenticated=False,
    )
    events = list(
        workflow_adapter.stream_answer(
            "深圳天气",
            is_authenticated=False,
        )
    )

    assert converted.login_required is True
    assert converted.answer_source == "login_required"
    assert events[-1]["result"].login_required is True
    assert [item["endpoint"] for item in captured] == ["sync", "stream"]
    assert all(item["is_authenticated"] is False for item in captured)


def test_answer_result_view_login_required_defaults_false():
    result = AnswerResultView(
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
    assert result.login_required is False
