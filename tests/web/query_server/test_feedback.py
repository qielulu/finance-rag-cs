from __future__ import annotations

from datetime import datetime, timezone


def _insert_message(database, message_id: str, user_id: str, role: str):
    database.get_collection("messages").insert_one(
        {
            "_id": message_id,
            "conversation_id": "c",
            "user_id": user_id,
            "role": role,
            "content": "x",
            "citations": [],
            "refused": False,
            "refusal_type": None,
            "intent": None,
            "trace_id": None,
            "latency_ms": None,
            "feedback": None,
            "created_at": datetime(2026, 12, 21, tzinfo=timezone.utc),
        }
    )


def test_feedback_updates_only_owned_assistant_and_allows_toggle(
    database, make_client, alice
):
    _insert_message(database, "assistant", "alice", "assistant")
    _insert_message(database, "user-role", "alice", "user")
    _insert_message(database, "foreign", "bob", "assistant")
    client = make_client(alice)

    first = client.post("/api/messages/assistant/feedback", json={"value": "up"})
    assert first.status_code == 200
    assert first.json() == {"ok": True, "feedback": "up"}
    second = client.post("/api/messages/assistant/feedback", json={"value": "down"})
    assert second.json() == {"ok": True, "feedback": "down"}
    repeat = client.post("/api/messages/assistant/feedback", json={"value": "down"})
    assert repeat.json() == {"ok": True, "feedback": "down"}
    stored = database.get_collection("messages").find_one({"_id": "assistant"})
    assert stored["feedback"] == "down"

    for message_id in ("user-role", "foreign", "missing"):
        response = client.post(
            f"/api/messages/{message_id}/feedback", json={"value": "up"}
        )
        assert response.status_code == 404
        assert response.json() == {"detail": "消息不存在"}


def test_feedback_rejects_invalid_value(database, make_client, alice):
    _insert_message(database, "assistant", "alice", "assistant")
    client = make_client(alice)
    response = client.post(
        "/api/messages/assistant/feedback", json={"value": "meh"}
    )
    assert response.status_code == 400
    assert response.json() == {"detail": "反馈值不合法"}
    stored = database.get_collection("messages").find_one({"_id": "assistant"})
    assert stored["feedback"] is None


def test_feedback_guest_owns_only_its_message(database):
    from fastapi.testclient import TestClient

    from web.query_server.main import create_app

    client = TestClient(create_app(startup_checks=False))
    guest_id = client.get("/api/conversations").cookies.get("finrag_guest")
    assert guest_id
    _insert_message(database, "guest-message", f"guest:{guest_id}", "assistant")
    response = client.post(
        "/api/messages/guest-message/feedback", json={"value": "up"}
    )
    assert response.status_code == 200
    assert response.json() == {"ok": True, "feedback": "up"}
    missing = client.post(
        "/api/messages/anything/feedback", json={"value": "up"}
    )
    assert missing.status_code == 404
    client.close()
