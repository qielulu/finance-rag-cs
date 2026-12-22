from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone

from web.query_server.services import workflow_adapter
from web.query_server.services.workflow_adapter import AnswerResultView, CitationView


def collection_documents(database, name: str):
    return database.get_collection(name).documents


def parse_sse(body: str):
    events = []
    for block in re.split(r"\r?\n\r?\n", body.strip()):
        if not block.strip():
            continue
        event_name = "message"
        data_lines = []
        for line in block.splitlines():
            if line.startswith("event:"):
                event_name = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                data_lines.append(line.split(":", 1)[1].lstrip())
        events.append((event_name, json.loads("\n".join(data_lines))))
    return events


def _result(
    content: str,
    *,
    trace_id: str | None = "trace-stream",
    answer_source: str = "kb",
) -> AnswerResultView:
    return AnswerResultView(
        answer=content,
        refused=False,
        refusal_type=None,
        citations=[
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
                section_path="产品概况",
                snippet="片段",
                score=0.9,
            )
        ],
        rewritten_query="改写问题",
        intent="product_qa",
        trace_id=trace_id,
        latency_ms=456,
        model="fake",
        answer_source=answer_source,
    )


def _fake_stream(answer: str, captured: dict | None = None):
    def stream(question, **kwargs):
        if captured is not None:
            captured.update(question=question, **kwargs)
        return iter(
            [
                {"type": "meta", "intent": "product_qa", "rewritten_query": "x", "refused": False},
                {"type": "delta", "text": "草稿"},
                {"type": "delta", "text": "文本"},
                {"type": "done", "result": _result(answer)},
            ]
        )

    return stream


def test_sse_order_headers_and_final_answer_persistence(
    database, make_client, alice, monkeypatch
):
    captured = {}
    monkeypatch.setattr(workflow_adapter, "stream_answer", _fake_stream("最终完整回答", captured))
    client = make_client(alice)
    cid = client.post("/api/conversations").json()["id"]
    response = client.post(
        "/api/chat/stream",
        json={"conversation_id": cid, "question": "  问题  "},
    )
    assert response.status_code == 200
    assert response.headers["content-type"] == "text/event-stream; charset=utf-8"
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["x-accel-buffering"] == "no"
    events = parse_sse(response.text)
    assert [name for name, _data in events] == ["meta", "delta", "delta", "done"]
    assert events[0][1]["conversation_id"] == cid
    assert events[0][1]["user_message_id"]
    assert events[0][1]["assistant_message_id"]
    assert [data["text"] for name, data in events if name == "delta"] == ["草稿", "文本"]
    assert events[-1][1]["assistant_message"]["content"] == "最终完整回答"
    assert events[-1][1]["conversation"]["message_count"] == 2
    assert captured["question"] == "问题"
    assert captured["history"] == []
    assert captured["web_search"] is False

    messages = collection_documents(database, "messages")
    assert [item["role"] for item in messages] == ["user", "assistant"]
    assert messages[0]["content"] == "问题"
    assert messages[1]["content"] == "最终完整回答"
    assert messages[1]["_id"] == events[0][1]["assistant_message_id"]
    assert messages[1]["citations"][0]["chunk_id"] == "doc:0000"
    assert messages[1]["citations"][0]["source"] == "kb"
    assert messages[1]["answer_source"] == "kb"
    assert messages[1]["latency_ms"] == 456
    conversation = database.get_collection("conversations").find_one({"_id": cid})
    assert conversation["message_count"] == 2
    assert conversation["title"] == "问题"


def test_stream_history_is_taken_before_new_user_message(
    database, make_client, alice, monkeypatch
):
    now = datetime(2026, 12, 21, 8, tzinfo=timezone.utc)
    database.get_collection("conversations").insert_one(
        {
            "_id": "c1",
            "user_id": "alice",
            "title": "旧标题",
            "message_count": 1,
            "created_at": now,
            "updated_at": now,
        }
    )
    database.get_collection("messages").insert_one(
        {
            "_id": "old",
            "conversation_id": "c1",
            "user_id": "alice",
            "role": "user",
            "content": "旧消息",
            "created_at": now,
        }
    )
    captured = {}
    monkeypatch.setattr(workflow_adapter, "stream_answer", _fake_stream("回答", captured))
    client = make_client(alice)
    response = client.post(
        "/api/chat/stream",
        json={"conversation_id": "c1", "question": "新问题"},
    )
    assert response.status_code == 200
    assert captured["history"] == [{"role": "user", "content": "旧消息"}]
    assert collection_documents(database, "messages")[-2]["content"] == "新问题"
    assert collection_documents(database, "messages")[-1]["content"] == "回答"


def test_stream_error_persists_error_message_and_emits_error(
    database, make_client, alice, monkeypatch
):
    def broken_stream(*_args, **_kwargs):
        yield {"type": "meta", "intent": "product_qa", "rewritten_query": "", "refused": False}
        yield {"type": "delta", "text": "半截"}
        raise RuntimeError("workflow broke")

    monkeypatch.setattr(workflow_adapter, "stream_answer", broken_stream)
    client = make_client(alice)
    cid = client.post("/api/conversations").json()["id"]
    response = client.post(
        "/api/chat/stream",
        json={"conversation_id": cid, "question": "问题"},
    )
    assert response.status_code == 200
    events = parse_sse(response.text)
    assert [name for name, _data in events] == ["meta", "delta", "error"]
    error = events[-1][1]
    assert error["detail"] == "服务暂时不可用，请稍后重试。"
    stored_error = error["assistant_message"]
    assert stored_error["content"] == "抱歉，服务暂时不可用，请稍后重试。"
    assert stored_error["citations"] == []
    assert stored_error["refused"] is True
    assert stored_error["refusal_type"] is None
    assert stored_error["intent"] is None
    assert stored_error["answer_source"] == "refusal"
    assert stored_error["trace_id"] is None
    assert stored_error["trace_url"] is None
    assert stored_error["feedback"] is None
    assert stored_error["latency_ms"] >= 0

    messages = collection_documents(database, "messages")
    assert [item["role"] for item in messages] == ["user", "assistant"]
    assert messages[1]["content"] == stored_error["content"]
    assert messages[1]["refused"] is True
    assert messages[1]["answer_source"] == "refusal"
    assert messages[1]["created_at"] > messages[0]["created_at"]
    conversation = database.get_collection("conversations").find_one({"_id": cid})
    assert conversation["message_count"] == 2


def test_stream_without_done_is_an_error_path(database, make_client, alice, monkeypatch):
    monkeypatch.setattr(
        workflow_adapter,
        "stream_answer",
        lambda *_args, **_kwargs: iter([{"type": "delta", "text": "only draft"}]),
    )
    client = make_client(alice)
    cid = client.post("/api/conversations").json()["id"]
    events = parse_sse(
        client.post(
            "/api/chat/stream",
            json={"conversation_id": cid, "question": "问题"},
        ).text
    )
    assert [name for name, _ in events] == ["meta", "delta", "error"]
    assert collection_documents(database, "messages")[-1]["refused"] is True


def test_sse_validation_errors_are_json_before_stream(
    database, make_client, alice
):
    client = make_client(alice)
    cid = client.post("/api/conversations").json()["id"]
    for body, status, detail in [
        ({"conversation_id": cid, "question": " "}, 400, "问题不能为空"),
        (
            {"conversation_id": cid, "question": "问题", "filters": {"risk_level": "RX"}},
            400,
            "筛选条件不合法",
        ),
        ({"conversation_id": "missing", "question": "问题"}, 404, "会话不存在"),
    ]:
        response = client.post("/api/chat/stream", json=body)
        assert response.status_code == status
        assert response.headers["content-type"].startswith("application/json")
        assert response.json() == {"detail": detail}
    invalid_web_search = client.post(
        "/api/chat/stream",
        json={"conversation_id": cid, "question": "问题", "web_search": "true"},
    )
    assert invalid_web_search.status_code == 422
    assert invalid_web_search.headers["content-type"].startswith("application/json")
    assert collection_documents(database, "messages") == []


def test_stream_forwards_known_stages_in_order_and_ignores_unknown(
    database, make_client, alice, monkeypatch
):
    captured = {}
    web_result = AnswerResultView(
        answer="最终正文",
        refused=False,
        refusal_type=None,
        citations=[
            CitationView(
                index=1,
                source="web",
                title="易方达官网",
                url="https://www.efunds.com.cn/",
                hostname="搜狐基金",
                snippet="网页摘要",
                score=None,
            )
        ],
        rewritten_query="易方达官网",
        intent="general_qa",
        trace_id=None,
        latency_ms=50,
        model="fake",
        answer_source="web",
    )

    def staged_stream(question, **kwargs):
        captured.update(question=question, **kwargs)
        return iter(
            [
                {"type": "meta", "intent": "product_qa", "rewritten_query": "x", "refused": False},
                {
                    "type": "stage",
                    "stage": "retrieving",
                    "message": "正在检索知识库…",
                },
                {
                    "type": "stage",
                    "stage": "web_search",
                    "message": "正在联网搜索…",
                },
                {
                    "type": "stage",
                    "stage": "unknown",
                    "message": "必须忽略",
                },
                {"type": "delta", "text": "正文"},
                {
                    "type": "stage",
                    "stage": "generating",
                    "message": "大模型生成中…",
                },
                {"type": "done", "result": web_result},
            ]
        )

    monkeypatch.setattr(workflow_adapter, "stream_answer", staged_stream)
    client = make_client(alice)
    cid = client.post("/api/conversations").json()["id"]
    response = client.post(
        "/api/chat/stream",
        json={
            "conversation_id": cid,
            "question": "官网是什么",
            "web_search": True,
        },
    )
    assert response.status_code == 200
    events = parse_sse(response.text)
    assert [name for name, _data in events] == [
        "meta",
        "stage",
        "stage",
        "delta",
        "done",
    ]
    assert events[1][1] == {
        "stage": "retrieving",
        "message": "正在检索知识库…",
    }
    assert events[2][1] == {
        "stage": "web_search",
        "message": "正在联网搜索…",
    }
    assert captured["web_search"] is True
    assert events[-1][1]["assistant_message"]["content"] == "最终正文"
    assert events[-1][1]["assistant_message"]["answer_source"] == "web"
    sse_citation = events[-1][1]["assistant_message"]["citations"][0]
    assert sse_citation["source"] == "web"
    assert sse_citation["url"] == "https://www.efunds.com.cn/"
    assert sse_citation["hostname"] == "搜狐基金"
    assert sse_citation["score"] is None
    stored = collection_documents(database, "messages")[-1]
    assert stored["content"] == "最终正文"
    assert stored["answer_source"] == "web"
    assert stored["citations"][0]["url"] == "https://www.efunds.com.cn/"
    assert stored["citations"][0]["score"] is None
    assert "stage" not in stored


def test_stream_trace_url_is_added_only_for_admin(
    database, make_client, alice, admin, monkeypatch
):
    monkeypatch.setattr(
        workflow_adapter.settings,
        "LANGFUSE_TRACE_URL_TEMPLATE",
        "http://lf.local/project/p/traces/{trace_id}",
    )
    monkeypatch.setattr(workflow_adapter, "stream_answer", _fake_stream("回答"))

    user_client = make_client(alice)
    user_cid = user_client.post("/api/conversations").json()["id"]
    user_events = parse_sse(
        user_client.post(
            "/api/chat/stream",
            json={"conversation_id": user_cid, "question": "问题"},
        ).text
    )
    user_message = user_events[-1][1]["assistant_message"]
    assert user_message["trace_id"] == "trace-stream"
    assert user_message["trace_url"] is None

    admin_client = make_client(admin)
    admin_cid = admin_client.post("/api/conversations").json()["id"]
    admin_events = parse_sse(
        admin_client.post(
            "/api/chat/stream",
            json={"conversation_id": admin_cid, "question": "问题"},
        ).text
    )
    admin_message = admin_events[-1][1]["assistant_message"]
    assert admin_message["trace_url"] == (
        "http://lf.local/project/p/traces/trace-stream"
    )


def test_stream_without_conversation_is_json_404_for_guest(database):
    from fastapi.testclient import TestClient

    from web.query_server.main import create_app

    client = TestClient(create_app(startup_checks=False))
    response = client.post(
        "/api/chat/stream",
        json={"conversation_id": "x", "question": "问题"},
    )
    assert response.status_code == 404
    assert response.json() == {"detail": "会话不存在"}
    client.close()
