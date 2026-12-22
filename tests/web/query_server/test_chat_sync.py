from __future__ import annotations

from datetime import datetime, timedelta, timezone

from web.query_server.services import workflow_adapter
from web.query_server.services.conversations import serialize_message
from web.query_server.services.workflow_adapter import AnswerResultView, CitationView


def _result(answer: str = "回答正文", refused: bool = False) -> AnswerResultView:
    return AnswerResultView(
        answer=answer,
        refused=refused,
        refusal_type="no_evidence" if refused else None,
        citations=[] if refused else [
            CitationView(
                index=1,
                source="kb",
                chunk_id="doc:0000",
                doc_id="doc",
                filename="产品概要.pdf",
                title="产品概要",
                product_name="测试产品",
                product_type="固收类",
                risk_level="R2",
                section_path="产品概况 > 费率",
                snippet="费率信息",
                score=0.91,
            )
        ],
        rewritten_query="rewritten",
        intent="product_qa",
        trace_id="trace-1",
        latency_ms=321,
        model="fake-model",
        answer_source="kb",
    )


def test_sync_chat_persists_complete_pair_and_auto_titles(database, make_client, alice, monkeypatch):
    captured = {}

    def fake_answer(question, **kwargs):
        captured.update(question=question, **kwargs)
        return _result()

    monkeypatch.setattr(workflow_adapter, "answer_question", fake_answer)
    client = make_client(alice)
    conversation = client.post("/api/conversations").json()
    question = "  甲乙丙丁戊己庚辛壬癸甲乙丙丁戊己庚辛壬癸甲乙丙丁戊己庚  "

    response = client.post(
        "/api/chat",
        json={"conversation_id": conversation["id"], "question": question},
    )
    assert response.status_code == 200
    payload = response.json()
    assert captured["question"] == question.strip()
    assert captured["web_search"] is False
    assert payload["conversation_id"] == conversation["id"]
    assert payload["updated_title"] == question.strip()[:24] + "…"

    user = payload["user_message"]
    assistant = payload["assistant_message"]
    assert user["role"] == "user"
    assert user["content"] == question.strip()
    assert user["citations"] == []
    assert user["latency_ms"] is None
    assert assistant["role"] == "assistant"
    assert assistant["content"] == "回答正文"
    assert assistant["citations"][0]["chunk_id"] == "doc:0000"
    assert assistant["citations"][0]["source"] == "kb"
    assert assistant["refused"] is False
    assert assistant["intent"] == "product_qa"
    assert assistant["answer_source"] == "kb"
    assert assistant["trace_id"] == "trace-1"
    assert assistant["trace_url"] is None
    assert assistant["latency_ms"] == 321
    assert assistant["created_at"] > user["created_at"]

    stored_messages = list(database.get_collection("messages").find())
    assert len(stored_messages) == 2
    assert stored_messages[0]["role"] == "user"
    assert stored_messages[1]["role"] == "assistant"
    assert stored_messages[1]["answer_source"] == "kb"
    conversation_doc = database.get_collection("conversations").find_one(
        {"_id": conversation["id"]}
    )
    assert conversation_doc["message_count"] == 2
    assert conversation_doc["title"] == payload["updated_title"]


def test_sync_chat_sends_normalized_recent_history_and_filters(
    database, make_client, alice, monkeypatch
):
    now = datetime(2026, 12, 21, 8, tzinfo=timezone.utc)
    database.get_collection("conversations").insert_one(
        {
            "_id": "c1",
            "user_id": "alice",
            "title": "已有标题",
            "message_count": 14,
            "created_at": now,
            "updated_at": now,
        }
    )
    messages = database.get_collection("messages")
    for index in range(14):
        messages.insert_one(
            {
                "_id": f"m{index:02d}",
                "conversation_id": "c1",
                "user_id": "alice",
                "role": "user" if index % 2 == 0 else "assistant",
                "content": f"历史-{index}",
                "created_at": now + timedelta(seconds=index),
            }
        )
    captured = {}

    def fake_answer(question, **kwargs):
        captured.update(question=question, **kwargs)
        return _result()

    monkeypatch.setattr(workflow_adapter, "answer_question", fake_answer)
    client = make_client(alice)
    response = client.post(
        "/api/chat",
        json={
            "conversation_id": "c1",
            "question": "  当前问题  ",
            "filters": {
                "product_type": "固收类",
                "risk_level": None,
                "ignored": "value",
            },
            "web_search": True,
        },
    )
    assert response.status_code == 200
    assert captured["question"] == "当前问题"
    assert captured["filters"] == {"product_type": "固收类"}
    assert captured["web_search"] is True
    assert captured["history"] == [
        {
            "role": "user" if index % 2 == 0 else "assistant",
            "content": f"历史-{index}",
        }
        for index in range(2, 14)
    ]
    assert all(set(item) == {"role", "content"} for item in captured["history"])
    assert response.json()["updated_title"] == "已有标题"
    stored = database.get_collection("conversations").find_one({"_id": "c1"})
    assert stored["message_count"] == 16


def test_sync_failure_returns_503_and_writes_nothing(database, make_client, alice, monkeypatch):
    def fail(*_args, **_kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(workflow_adapter, "answer_question", fail)
    client = make_client(alice)
    created = client.post("/api/conversations").json()
    response = client.post(
        "/api/chat",
        json={"conversation_id": created["id"], "question": "问题"},
    )
    assert response.status_code == 503
    assert response.json() == {"detail": "服务暂时不可用，请稍后重试。"}
    assert list(database.get_collection("messages").find()) == []
    conversation = database.get_collection("conversations").find_one({"_id": created["id"]})
    assert conversation["message_count"] == 0
    assert conversation["title"] == "新对话"


def test_chat_validates_question_filters_and_ownership(database, make_client, alice):
    client = make_client(alice)
    created = client.post("/api/conversations").json()
    cid = created["id"]
    cases = [
        ({"conversation_id": cid, "question": "   "}, "问题不能为空"),
        ({"conversation_id": cid, "question": "甲" * 1001}, "问题过长（最多 1000 字）"),
        (
            {
                "conversation_id": cid,
                "question": "问题",
                "filters": {"product_type": "非法"},
            },
            "筛选条件不合法",
        ),
        (
            {
                "conversation_id": cid,
                "question": "问题",
                "filters": {"risk_level": 3},
            },
            "筛选条件不合法",
        ),
    ]
    for body, detail in cases:
        response = client.post("/api/chat", json=body)
        assert response.status_code == 400
        assert response.json() == {"detail": detail}

    for invalid_web_search in (1, "true", [], {}):
        response = client.post(
            "/api/chat",
            json={
                "conversation_id": cid,
                "question": "问题",
                "web_search": invalid_web_search,
            },
        )
        assert response.status_code == 422

    database.get_collection("conversations").insert_one(
        {
            "_id": "bob-conv",
            "user_id": "bob",
            "title": "bob",
            "message_count": 0,
            "created_at": datetime.now(timezone.utc),
            "updated_at": datetime.now(timezone.utc),
        }
    )
    missing_owner = client.post(
        "/api/chat", json={"conversation_id": "bob-conv", "question": "问题"}
    )
    assert missing_owner.status_code == 404
    assert missing_owner.json() == {"detail": "会话不存在"}
    assert list(database.get_collection("messages").find()) == []


def test_admin_sync_response_contains_trace_url(database, make_client, admin, monkeypatch):
    monkeypatch.setattr(
        workflow_adapter,
        "answer_question",
        lambda *_args, **_kwargs: _result(),
    )
    monkeypatch.setattr(
        workflow_adapter.settings,
        "LANGFUSE_TRACE_URL_TEMPLATE",
        "http://lf.local/project/p/traces/{trace_id}",
    )
    client = make_client(admin)
    cid = client.post("/api/conversations").json()["id"]
    response = client.post(
        "/api/chat",
        json={"conversation_id": cid, "question": "问题"},
    )
    assert response.status_code == 200
    message = response.json()["assistant_message"]
    assert message["trace_id"] == "trace-1"
    assert message["trace_url"] == "http://lf.local/project/p/traces/trace-1"
    history = client.get(f"/api/conversations/{cid}/messages").json()["items"]
    assert serialize_message(database.get_collection("messages").documents[1], "user")["trace_url"] is None
    assert history[1]["trace_url"] == message["trace_url"]


def test_title_exactly_24_characters_has_no_ellipsis(database, make_client, alice, monkeypatch):
    monkeypatch.setattr(
        workflow_adapter,
        "answer_question",
        lambda *_args, **_kwargs: _result(),
    )
    client = make_client(alice)
    cid = client.post("/api/conversations").json()["id"]
    question = "甲" * 24
    response = client.post(
        "/api/chat", json={"conversation_id": cid, "question": question}
    )
    assert response.json()["updated_title"] == question


def test_sync_weather_persists_v15_source_fields_without_none_conversion(
    database, make_client, alice, monkeypatch
):
    weather_result = AnswerResultView(
        answer="深圳明天晴。",
        refused=False,
        refusal_type=None,
        citations=[
            CitationView(
                index=1,
                source="weather",
                title="深圳市天气预报",
                url="https://open-meteo.com/",
                provider="open-meteo",
                snippet="晴，18～25℃",
                score=None,
            )
        ],
        rewritten_query="深圳明天天气",
        intent="weather",
        trace_id=None,
        latency_ms=123,
        model="rule",
        answer_source="weather",
    )
    monkeypatch.setattr(
        workflow_adapter,
        "answer_question",
        lambda *_args, **_kwargs: weather_result,
    )
    client = make_client(alice)
    cid = client.post("/api/conversations").json()["id"]
    response = client.post(
        "/api/chat",
        json={"conversation_id": cid, "question": "深圳明天天气"},
    )
    assert response.status_code == 200
    assistant = response.json()["assistant_message"]
    assert assistant["answer_source"] == "weather"
    citation = assistant["citations"][0]
    assert citation["source"] == "weather"
    assert citation["provider"] == "open-meteo"
    assert citation["url"] == "https://open-meteo.com/"
    assert citation["chunk_id"] is None
    assert citation["doc_id"] is None
    assert citation["score"] is None

    stored = database.get_collection("messages").find_one(
        {"_id": assistant["id"]}
    )
    assert stored["answer_source"] == "weather"
    assert stored["citations"][0]["provider"] == "open-meteo"
    assert stored["citations"][0]["score"] is None
    history = client.get(f"/api/conversations/{cid}/messages").json()["items"]
    assert history[-1]["answer_source"] == "weather"
    assert history[-1]["citations"][0]["url"] == "https://open-meteo.com/"
