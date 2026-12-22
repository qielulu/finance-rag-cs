from __future__ import annotations

from datetime import datetime, timedelta, timezone

from config.settings import settings
from web.common.auth import CurrentUser
from web.query_server.services.conversations import (
    make_assistant_message,
    make_error_assistant_message,
    serialize_message,
)

def _insert_conversation(database, conversation_id: str, username: str, updated: datetime, count: int = 0):
    document = {
        "_id": conversation_id,
        "user_id": username,
        "title": conversation_id,
        "message_count": count,
        "created_at": updated - timedelta(hours=1),
        "updated_at": updated,
    }
    database.get_collection("conversations").insert_one(document)
    return document


def test_conversation_crud_sorting_and_ownership(database, make_client, alice):
    old = datetime(2026, 12, 20, 8, tzinfo=timezone.utc)
    new = datetime(2026, 12, 21, 8, tzinfo=timezone.utc)
    _insert_conversation(database, "older", "alice", old)
    _insert_conversation(database, "newer", "alice", new)
    _insert_conversation(database, "other", "bob", new)

    client = make_client(alice)
    listed = client.get("/api/conversations")
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()["items"]] == ["newer", "older"]
    assert all("created_at" in item and "updated_at" in item for item in listed.json()["items"])

    created = client.post("/api/conversations")
    assert created.status_code == 201
    assert created.json()["title"] == "新对话"
    assert created.json()["message_count"] == 0
    created_id = created.json()["id"]

    other_read = client.get("/api/conversations/other/messages")
    assert other_read.status_code == 404
    assert other_read.json() == {"detail": "会话不存在"}
    other_delete = client.delete("/api/conversations/other")
    assert other_delete.status_code == 404
    assert database.get_collection("conversations").find_one({"_id": "other"}) is not None

    deleted = client.delete(f"/api/conversations/{created_id}")
    assert deleted.status_code == 200
    assert deleted.json() == {"ok": True}


def test_message_history_is_sorted_and_delete_is_cascading(database, make_client, alice):
    now = datetime(2026, 12, 21, 8, tzinfo=timezone.utc)
    _insert_conversation(database, "alice-conv", "alice", now, 2)
    _insert_conversation(database, "bob-conv", "bob", now, 1)
    messages = database.get_collection("messages")

    def message(message_id, conversation_id, user_id, created):
        return {
            "_id": message_id,
            "conversation_id": conversation_id,
            "user_id": user_id,
            "role": "user",
            "content": message_id,
            "citations": [],
            "refused": False,
            "refusal_type": None,
            "intent": None,
            "rewritten_query": None,
            "trace_id": None,
            "latency_ms": None,
            "feedback": None,
            "created_at": created,
        }

    messages.insert_one(message("second", "alice-conv", "alice", now + timedelta(seconds=2)))
    messages.insert_one(message("first", "alice-conv", "alice", now))
    messages.insert_one(message("foreign", "bob-conv", "bob", now))

    client = make_client(alice)
    response = client.get("/api/conversations/alice-conv/messages")
    assert response.status_code == 200
    assert response.json()["conversation"] == {"id": "alice-conv", "title": "alice-conv"}
    assert [item["id"] for item in response.json()["items"]] == ["first", "second"]

    deleted = client.delete("/api/conversations/alice-conv")
    assert deleted.status_code == 200
    assert messages.find({"conversation_id": "alice-conv"}) ._ordered() == []
    assert messages.find_one({"_id": "foreign"}) is not None


def test_message_serialization_keeps_trace_id_and_role_scopes_trace_url(monkeypatch):
    monkeypatch.setattr(
        settings,
        "LANGFUSE_TRACE_URL_TEMPLATE",
        "http://langfuse.local/project/p1/traces/{trace_id}",
    )
    document = {
        "_id": "m1",
        "role": "assistant",
        "content": "answer",
        "citations": [
            {
                "index": 1,
                "chunk_id": "d:0000",
                "doc_id": "d",
                "filename": "f.pdf",
                "title": "t",
                "product_name": "p",
                "product_type": "固收类",
                "risk_level": "R2",
                "section_path": "section",
                "snippet": "snippet",
                "score": 0.87,
            }
        ],
        "refused": False,
        "refusal_type": None,
        "intent": "product_qa",
        "trace_id": "trace-123",
        "latency_ms": 1234,
        "feedback": "up",
        "created_at": datetime(2026, 12, 21, 7, 30, tzinfo=timezone.utc),
    }

    user_view = serialize_message(document, "user")
    admin_view = serialize_message(document, "admin")
    assert user_view["trace_id"] == "trace-123"
    assert user_view["trace_url"] is None
    assert admin_view["trace_url"] == (
        "http://langfuse.local/project/p1/traces/trace-123"
    )
    assert admin_view["created_at"] == "2026-12-21T07:30:00.000Z"
    assert admin_view["citations"][0] == {
        **document["citations"][0],
        "source": "kb",
        "url": None,
        "hostname": None,
        "provider": None,
    }
    assert admin_view["answer_source"] == "kb"
    assert "rewritten_query" not in admin_view

    monkeypatch.setattr(settings, "LANGFUSE_TRACE_URL_TEMPLATE", "")
    assert serialize_message(document, "admin")["trace_url"] is None
    document["trace_id"] = None
    monkeypatch.setattr(settings, "LANGFUSE_TRACE_URL_TEMPLATE", "http://lf/{trace_id}")
    assert serialize_message(document, "admin")["trace_url"] is None


def test_message_serialization_preserves_v15_fields_and_old_fallbacks():
    created_at = datetime(2026, 12, 21, 7, 30, tzinfo=timezone.utc)
    base = {
        "_id": "m-v15",
        "conversation_id": "c",
        "user_id": "alice",
        "role": "assistant",
        "content": "answer",
        "citations": [
            {
                "index": 1,
                "source": "web",
                "title": "易方达官网",
                "url": "https://www.efunds.com.cn/",
                "hostname": "搜狐基金",
                "snippet": "网页摘要",
                "chunk_id": None,
                "doc_id": None,
                "score": None,
            },
            {
                "index": 2,
                "source": "weather",
                "provider": "open-meteo",
                "title": "深圳天气",
                "url": "https://open-meteo.com/",
                "snippet": "晴",
                "chunk_id": None,
                "doc_id": None,
                "score": None,
            },
        ],
        "refused": False,
        "refusal_type": None,
        "intent": "weather",
        "answer_source": "weather",
        "trace_id": None,
        "latency_ms": 10,
        "feedback": None,
        "created_at": created_at,
    }
    serialized = serialize_message(base, "user")
    assert serialized["answer_source"] == "weather"
    web, weather = serialized["citations"]
    assert web["source"] == "web"
    assert web["url"] == "https://www.efunds.com.cn/"
    assert web["hostname"] == "搜狐基金"
    assert web["title"] == "易方达官网"
    assert web["snippet"] == "网页摘要"
    assert web["chunk_id"] is None and web["doc_id"] is None
    assert web["score"] is None
    assert weather["source"] == "weather"
    assert weather["provider"] == "open-meteo"
    assert weather["url"] == "https://open-meteo.com/"
    assert weather["score"] is None

    legacy_nonrefusal = {
        **base,
        "_id": "legacy-ok",
        "answer_source": None,
        "citations": [
            {
                "index": 1,
                "chunk_id": "doc:0000",
                "doc_id": "doc",
                "filename": "产品概要.pdf",
                "snippet": "旧引用",
                "score": 0.8,
            }
        ],
    }
    legacy_ok = serialize_message(legacy_nonrefusal, "user")
    assert legacy_ok["answer_source"] == "kb"
    assert legacy_ok["citations"][0]["source"] == "kb"
    assert legacy_ok["citations"][0]["score"] == 0.8

    legacy_refusal = {
        **base,
        "_id": "legacy-refusal",
        "refused": True,
        "refusal_type": "no_evidence",
        "citations": [],
        "answer_source": None,
    }
    assert serialize_message(legacy_refusal, "user")["answer_source"] == "refusal"


def test_new_messages_fall_back_answer_source_and_errors_use_refusal():
    created_at = datetime(2026, 12, 21, 7, 30, tzinfo=timezone.utc)

    class OldResult:
        answer = "old"
        refused = True
        refusal_type = "no_evidence"
        citations = []
        rewritten_query = ""
        intent = "product_qa"
        trace_id = None
        latency_ms = 10
        model = "rule"

    refused = make_assistant_message(
        "refused", "c", "alice", OldResult(), created_at
    )
    assert refused["answer_source"] == "refusal"

    OldResult.refused = False
    OldResult.refusal_type = None
    nonrefused = make_assistant_message(
        "nonrefused", "c", "alice", OldResult(), created_at
    )
    assert nonrefused["answer_source"] == "kb"

    error = make_error_assistant_message(
        "error", "c", "alice", 5, created_at
    )
    assert error["answer_source"] == "refusal"


def test_admin_can_only_see_own_conversation(database, make_client, admin):
    now = datetime(2026, 12, 21, 8, tzinfo=timezone.utc)
    _insert_conversation(database, "alice-only", "alice", now)
    _insert_conversation(database, "admin-own", "admin", now)
    client = make_client(admin)
    assert [item["id"] for item in client.get("/api/conversations").json()["items"]] == [
        "admin-own"
    ]
    assert client.get("/api/conversations/alice-only/messages").status_code == 404


def test_conversation_collection_contains_no_stale_fields_after_create(database, make_client, alice):
    client = make_client(alice)
    created = client.post("/api/conversations").json()
    stored = database.get_collection("conversations").documents
    assert len(stored) == 1
    assert stored[0]["_id"] == created["id"]
    assert set(stored[0]) == {
        "_id",
        "user_id",
        "title",
        "message_count",
        "dialogue_state",
        "created_at",
        "updated_at",
    }
    assert stored[0]["dialogue_state"]["version"] == 1
    assert stored[0]["dialogue_state"]["slots"] == {}
    assert stored[0]["dialogue_state"]["last_selected_products"] == []
    assert "dialogue_state" not in created
