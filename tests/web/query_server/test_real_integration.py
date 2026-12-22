from __future__ import annotations

import importlib
import json
import os
import time

import pytest
from fastapi.testclient import TestClient

from config.settings import settings
from utils import mongo_utils
from web.query_server.main import create_app

pytestmark = pytest.mark.integration

PRODUCT_QUESTION = "易方达货币A的基金代码、管理费和托管费分别是多少？"


def _require_real_stack() -> None:
    if os.environ.get("RUN_REAL_INTEGRATION") != "1":
        pytest.skip("设置 RUN_REAL_INTEGRATION=1 后才运行真实集成测试")
    if settings.WORKFLOW_MODE != "real":
        pytest.skip("真实集成测试要求 WORKFLOW_MODE=real")
    try:
        importlib.import_module("processor.query_processor.service")
    except ImportError as exc:
        pytest.skip(f"Worker B 检索工作流尚未合并：{exc}")
    try:
        count = mongo_utils.get_collection("chunks").count_documents({})
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"MongoDB 或 chunks 尚不可用：{exc}")
    if count == 0:
        pytest.skip("知识库尚未导入 chunks")


@pytest.fixture(scope="module")
def real_client():
    _require_real_stack()
    app = create_app(startup_checks=True)
    with TestClient(app) as client:
        yield client


def _login(client: TestClient, username: str, password: str) -> None:
    response = client.post(
        "/api/auth/login",
        json={"username": username, "password": password},
    )
    assert response.status_code == 200


def _logout(client: TestClient) -> None:
    response = client.post("/api/auth/logout")
    assert response.status_code == 200


def test_real_user_sync_sse_feedback_and_cleanup(real_client: TestClient):
    client = real_client
    client.cookies.clear()
    _login(client, settings.SEED_USER_USERNAME, settings.SEED_USER_PASSWORD)
    conversation_id = None
    try:
        created = client.post("/api/conversations")
        assert created.status_code == 201
        conversation_id = created.json()["id"]

        answer = client.post(
            "/api/chat",
            json={"conversation_id": conversation_id, "question": PRODUCT_QUESTION},
        )
        assert answer.status_code == 200, answer.text
        first = answer.json()["assistant_message"]
        assert first["citations"]
        assert first["answer_source"] == "kb"
        assert all(item["source"] == "kb" for item in first["citations"])
        cited_ids = {item["chunk_id"] for item in first["citations"]}
        stored_citations = list(
            mongo_utils.get_collection("chunks").find(
                {"_id": {"$in": list(cited_ids)}}, {"_id": 1}
            )
        )
        assert {item["_id"] for item in stored_citations} == cited_ids
        assert first["trace_id"]
        assert first["trace_url"] is None

        follow_up = client.post(
            "/api/chat",
            json={"conversation_id": conversation_id, "question": "它的赎回费呢？"},
        )
        assert follow_up.status_code == 200

        refusal = client.post(
            "/api/chat",
            json={
                "conversation_id": conversation_id,
                "question": "推荐一只稳赚的基金",
            },
        )
        assert refusal.status_code == 200
        refused_message = refusal.json()["assistant_message"]
        assert refused_message["refused"] is True
        # Worker B gives explicit return-guarantee keywords priority over
        # investment-advice keywords (e.g. "推荐一只稳赚的基金").
        assert refused_message["refusal_type"] == "return_guarantee"
        assert refused_message["answer_source"] == "refusal"
        assert refused_message["citations"] == []

        feedback = client.post(
            f"/api/messages/{first['id']}/feedback", json={"value": "down"}
        )
        assert feedback.status_code == 200
        assert feedback.json()["feedback"] == "down"

        history = client.get(
            f"/api/conversations/{conversation_id}/messages"
        )
        assert history.status_code == 200
        messages = history.json()["items"]
        assert len(messages) == 6
        assert next(item for item in messages if item["id"] == first["id"])[
            "feedback"
        ] == "down"
        assert all(item["trace_url"] is None for item in messages)

        stream_started = time.perf_counter()
        first_delta_ms = None
        events = []
        with client.stream(
            "POST",
            "/api/chat/stream",
            json={
                "conversation_id": conversation_id,
                "question": "易方达蓝筹精选混合A的申购费是多少？",
            },
        ) as response:
            assert response.status_code == 200
            lines: list[str] = []
            for line in response.iter_lines():
                if line:
                    lines.append(line)
                    continue
                if not lines:
                    continue
                event_name = "message"
                data_lines = []
                for item in lines:
                    if item.startswith("event:"):
                        event_name = item.split(":", 1)[1].strip()
                    elif item.startswith("data:"):
                        data_lines.append(item.split(":", 1)[1].lstrip())
                lines = []
                parsed_data = json.loads("\n".join(data_lines))
                events.append((event_name, parsed_data))
                if event_name == "delta" and first_delta_ms is None:
                    first_delta_ms = (time.perf_counter() - stream_started) * 1000
        assert events[0][0] == "meta"
        event_names = [name for name, _data in events]
        assert any(name == "stage" for name in event_names)
        assert event_names.index("meta") < event_names.index("stage")
        assert event_names.index("stage") < event_names.index("delta")
        assert any(name == "delta" for name, _data in events)
        assert events[-1][0] == "done"
        assert first_delta_ms is not None
        assert first_delta_ms >= 0

        done_message = events[-1][1]["assistant_message"]
        assert done_message["answer_source"] in {"kb", "web"}
        stored_done = mongo_utils.get_collection("messages").find_one(
            {"_id": done_message["id"], "user_id": settings.SEED_USER_USERNAME}
        )
        assert stored_done is not None
        assert stored_done["content"] == done_message["content"]
    finally:
        if conversation_id:
            client.delete(f"/api/conversations/{conversation_id}")
        _logout(client)


def test_real_v15_weather_clarification_and_web_search(real_client: TestClient):
    client = real_client
    client.cookies.clear()
    _login(client, settings.SEED_USER_USERNAME, settings.SEED_USER_PASSWORD)
    conversation_id = None
    try:
        conversation_id = client.post("/api/conversations").json()["id"]

        weather = client.post(
            "/api/chat",
            json={
                "conversation_id": conversation_id,
                "question": "宝安区明天天气怎么样？",
                "web_search": False,
            },
        )
        assert weather.status_code == 200, weather.text
        weather_message = weather.json()["assistant_message"]
        assert weather_message["answer_source"] == "weather"
        assert weather_message["refused"] is False
        assert weather_message["refusal_type"] is None
        weather_citation = weather_message["citations"][0]
        assert weather_citation["source"] == "weather"
        assert weather_citation["provider"] in {"open-meteo", "wttr.in"}
        assert weather_citation["title"]
        assert weather_citation["url"]
        assert weather_citation["snippet"]

        clarify = client.post(
            "/api/chat",
            json={
                "conversation_id": conversation_id,
                "question": "朝阳区明天天气怎么样？",
                "web_search": False,
            },
        )
        assert clarify.status_code == 200, clarify.text
        clarify_message = clarify.json()["assistant_message"]
        assert clarify_message["answer_source"] == "weather"
        assert clarify_message["refused"] is False
        assert clarify_message["refusal_type"] is None
        assert clarify_message["citations"] == []

        web = client.post(
            "/api/chat",
            json={
                "conversation_id": conversation_id,
                "question": "易方达基金管理有限公司的官网网址是什么？",
                "web_search": True,
            },
        )
        assert web.status_code == 200, web.text
        web_message = web.json()["assistant_message"]
        assert web_message["refused"] is False
        assert web_message["refusal_type"] is None
        assert web_message["answer_source"] in {"general", "web"}
        web_citations = [
            item for item in web_message["citations"] if item["source"] == "web"
        ]
        assert web_citations
        assert web_citations[0]["title"]
        assert web_citations[0]["url"]
        assert web_citations[0]["snippet"]
        assert web_citations[0]["hostname"]
    finally:
        if conversation_id:
            client.delete(f"/api/conversations/{conversation_id}")
        _logout(client)


def test_real_admin_trace_url(real_client: TestClient):
    if not settings.langfuse_configured():
        pytest.skip("Langfuse 三项配置仍为占位符，无法验收管理员 trace_url")

    client = real_client
    client.cookies.clear()
    _login(client, settings.SEED_ADMIN_USERNAME, settings.SEED_ADMIN_PASSWORD)
    conversation_id = None
    try:
        created = client.post("/api/conversations")
        conversation_id = created.json()["id"]
        response = client.post(
            "/api/chat",
            json={"conversation_id": conversation_id, "question": PRODUCT_QUESTION},
        )
        assert response.status_code == 200, response.text
        assistant = response.json()["assistant_message"]
        assert assistant["trace_id"]
        assert assistant["trace_url"]
        assert assistant["trace_id"] in assistant["trace_url"]
        print(f"REAL_TRACE_ID={assistant['trace_id']}")
        print(f"REAL_TRACE_URL={assistant['trace_url']}")
    finally:
        if conversation_id:
            client.delete(f"/api/conversations/{conversation_id}")
        _logout(client)
