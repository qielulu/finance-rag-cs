"""Fixtures for the retrieval-workflow tests (offline by default).

The autouse fixture pins deterministic, non-placeholder settings and disables
Langfuse so that offline tests never read real keys or emit traces.
"""

from __future__ import annotations

import pytest

from config.settings import settings
from processor.query_processor import observability
from processor.query_processor.nodes import (
    a_intent,
    b_rewrite,
    c_retrieve,
    d_rerank,
    e_judge,
    f_generate,
    h_weather,
    i_general,
    j_web_search,
)

from .helpers import (
    DENSE,
    SPARSE,
    DISCLAIMER,
    GENERAL_REMINDER,
    WEATHER_DISCLAIMER,
    FakeChunks,
    FakeDocuments,
    FakeMilvus,
    doc_from_chunk,
    hit,
)

_SETTING_DEFAULTS = {
    "OPENAI_API_KEY": "unit-test-openai-key",
    "MILVUS_URL": "http://127.0.0.1:19530",
    "MONGO_URL": "mongodb://127.0.0.1:27017",
    "BGE_M3_PATH": "D:/nonexistent/bge-m3",
    "LANGFUSE_HOST": "",
    "LANGFUSE_PUBLIC_KEY": "",
    "LANGFUSE_SECRET_KEY": "",
    "LANGFUSE_TRACE_URL_TEMPLATE": "",
    "CHUNKS_COLLECTION": "fin_chunks_v1",
    "MILVUS_METRIC_TYPE": "COSINE",
    "LLM_MODEL_ANSWER": "qwen3.8-flash",
    "LLM_MODEL_LIGHT": "qwen3.8-flash",
    "LLM_TEMPERATURE": 0.1,
    "TEXT_RERANK_MODEL": "qwen3.7-text-rerank",
    "TEXT_RERANK_INSTRUCT": "针对给定的查询，检索能够解答该查询的相关段落",
    "RERANK_TOP_N": 5,
    "RECALL_TOP_K": 30,
    "RRF_K": 60,
    "HISTORY_MAX_TURNS": 6,
    "DISCLAIMER_TEXT": DISCLAIMER,
    "REFUSAL_ADVICE_TEXT": "",
    "REFUSAL_GUARANTEE_TEXT": "",
    "REFUSAL_NO_EVIDENCE_TEXT": "",
    "OUT_OF_SCOPE_TEXT": "",
    "SMALL_TALK_TEXT": "",
    # v1.5
    "GENERAL_REMINDER_TEXT": GENERAL_REMINDER,
    "MCP_DASHSCOPE_BASE_URL": "",
    "WEB_SEARCH_TIMEOUT_SECONDS": 8,
    "WEB_SEARCH_TOP_N": 5,
    "WEB_SEARCH_CATEGORY": "",
    "WEATHER_TIMEOUT_SECONDS": 6,
    "WEATHER_USER_AGENT": "finance-rag-cs-weather/1.0",
    "QWEN_API_KEY": "",
    "HANDOFF_KEYWORD": "转人工",
}


@pytest.fixture(autouse=True)
def offline_settings(request, monkeypatch):
    """Deterministic settings + tracing disabled for offline tests in this subtree.

    Tests marked ``integration`` keep the real ``.env`` settings untouched.
    """
    if request.node.get_closest_marker("integration") is not None:
        yield
        return
    for key, value in _SETTING_DEFAULTS.items():
        monkeypatch.setattr(settings, key, value)
    observability.reset_observability()
    yield
    observability.reset_observability()


@pytest.fixture
def make_chunk():
    def _make(
        chunk_id: str = "d1:0000",
        *,
        text: str = "本基金的管理费按前一日基金资产净值的0.30%年费率计提。",
        doc_id: str = "d1",
        filename: str = "天弘余额宝货币市场基金-基金产品资料概要.pdf",
        title: str = "天弘余额宝货币市场基金基金产品资料概要",
        product_name: str = "天弘余额宝货币市场基金",
        product_type: str = "现金管理类",
        risk_level: str = "R1",
        section_path: str = "基金费用 > 管理费",
        rrf_score: float = 0.03,
        score: float | None = None,
    ) -> dict:
        chunk = {
            "chunk_id": chunk_id,
            "doc_id": doc_id,
            "text": text,
            "filename": filename,
            "title": title,
            "product_name": product_name,
            "product_type": product_type,
            "risk_level": risk_level,
            "section_path": section_path,
            "rrf_score": rrf_score,
        }
        if score is not None:
            chunk["score"] = score
        return chunk

    return _make


@pytest.fixture
def sample_chunks(make_chunk):
    return [
        make_chunk("d1:0000", text="本基金的管理费按前一日基金资产净值的0.30%年费率计提。"),
        make_chunk(
            "d1:0001",
            text="本基金的托管费按前一日基金资产净值的0.07%年费率计提。",
            section_path="基金费用 > 托管费",
            rrf_score=0.028,
        ),
        make_chunk(
            "d1:0002",
            text="本基金的投资范围包括现金、通知存款、短期融资券等货币市场工具。",
            section_path="投资范围",
            rrf_score=0.021,
        ),
    ]


class MockEnv:
    """Configurable fake external boundaries for full-pipeline offline tests."""

    def __init__(self, sample_chunks):
        # None lets the fake derive the old keyword intent; tests can still set
        # a fixed response for LLM-only routes.
        self.intent_response = None
        self.intent_exc = None
        self.intent_calls: list[dict] = []
        # None echoes the normalized question, simulating a successful no-op
        # rewrite. Tests can set a fixed string/empty value for custom paths.
        self.rewrite_response = None
        self.rewrite_exc = None
        self.rewrite_calls: list[dict] = []
        self.embed_response = (DENSE, SPARSE)
        self.embed_exc = None
        self.embed_calls: list[str] = []
        self.milvus = FakeMilvus(
            hits=[
                [
                    hit(sample_chunks[0]["chunk_id"], 0.031),
                    hit(sample_chunks[1]["chunk_id"], 0.029),
                ]
            ]
        )
        self.documents = FakeDocuments(
            docs=[
                {
                    "_id": "d1",
                    "product_name": "天弘余额宝货币市场基金",
                    "filename": "天弘余额宝货币市场基金-基金产品资料概要.pdf",
                },
                {
                    "_id": "d2",
                    "product_name": "易方达纯债债券型证券投资基金",
                    "filename": "易方达纯债债券A-基金产品资料概要更新.pdf",
                },
            ]
        )
        self.chunks = FakeChunks([doc_from_chunk(c) for c in sample_chunks])
        self.rerank_response = [
            {"index": 1, "relevance_score": 0.93},
            {"index": 0, "relevance_score": 0.88},
        ]
        self.rerank_exc = None
        self.rerank_calls: list[dict] = []
        self.judge_response = {"sufficient": True, "reason": "包含管理费与托管费"}
        self.judge_exc = None
        self.judge_calls: list[dict] = []
        self.stream_pieces = ["本基金的管理费为0.30%[2]", "，托管费为0.07%[1]。"]
        self.stream_exc = None
        self.stream_fail_at = None
        self.stream_calls: list[dict] = []
        # v1.5: weather tool + web search fakes
        self.weather_result = {
            "status": "ok",
            "answer": (
                "深圳市宝安区 2026-12-22（周二）：阴，气温 10～19℃，降水概率 4%。\n"
                "注：区级以所在城市预报为参考（当前展示深圳市预报）。\n数据来源：Open-Meteo\n\n"
                f"{WEATHER_DISCLAIMER}"
            ),
            "location": {
                "status": "ok",
                "city": "深圳市",
                "district": "宝安区",
                "province": "广东省",
                "district_level": True,
            },
            "days": [{"date": "2026-12-22", "weekday": "周二", "offset": 1, "description": "阴"}],
            "provider": "open-meteo",
            "citations": [
                {
                    "index": 1,
                    "source": "weather",
                    "provider": "open-meteo",
                    "title": "深圳市 2026-12-22 天气预报",
                    "url": "https://open-meteo.com/",
                    "snippet": "2026-12-22（周二）阴，10～19℃，降水概率 4%",
                }
            ],
            "answer_source": "weather",
            "refused": False,
            "refusal_type": None,
            "error": None,
        }
        self.weather_exc = None
        self.weather_calls: list[str] = []
        self.web_results = [
            {
                "index": 1,
                "source": "web",
                "title": "易方达基金管理有限公司",
                "url": "https://www.efunds.com.cn/",
                "snippet": "易方达基金管理有限公司官方网站，提供基金产品信息。",
                "hostname": "www.efunds.com.cn",
            },
            {
                "index": 2,
                "source": "web",
                "title": "易方达基金 - 联系我们",
                "url": "https://www.efunds.com.cn/contact/",
                "snippet": "客服电话 400-881-8088。",
                "hostname": "www.efunds.com.cn",
            },
        ]
        self.web_search_exc = None
        self.web_search_calls: list[dict] = []

    def intent_json(self, **kwargs):
        self.intent_calls.append(kwargs)
        if self.intent_exc is not None:
            raise self.intent_exc
        if self.intent_response is not None:
            return self.intent_response
        question = str(kwargs.get("user") or "")
        from processor.query_processor.compliance import precheck_intent

        derived = precheck_intent(question)
        intent = derived if derived in ("weather",) else "product_qa"
        return {
            "intent": intent,
            "normalized_question": question,
            "slots": {},
            "emotion": "neutral",
            "confidence": 0.8,
            "normalization_reason": "none",
            "reason": "fake-keyword-intent",
        }

    def rewrite_chat(self, messages, **kwargs):
        self.rewrite_calls.append({"messages": messages, **kwargs})
        if self.rewrite_exc is not None:
            raise self.rewrite_exc
        if self.rewrite_response is None:
            user = str(messages[1]["content"])
            marker = "【规范化后的最新问题】\n"
            return user.split(marker, 1)[1].split("\n\n请只输出", 1)[0]
        return self.rewrite_response

    def embed(self, query):
        self.embed_calls.append(query)
        if self.embed_exc is not None:
            raise self.embed_exc
        return self.embed_response

    def rerank(self, **kwargs):
        self.rerank_calls.append(kwargs)
        if self.rerank_exc is not None:
            raise self.rerank_exc
        return self.rerank_response

    def judge_json(self, **kwargs):
        self.judge_calls.append(kwargs)
        if self.judge_exc is not None:
            raise self.judge_exc
        return self.judge_response

    def stream_chat(self, messages, **kwargs):
        self.stream_calls.append({"messages": messages, **kwargs})

        def _gen():
            for i, piece in enumerate(self.stream_pieces):
                if self.stream_fail_at is not None and i >= self.stream_fail_at:
                    raise self.stream_exc or RuntimeError("stream reset")
                yield piece
            if self.stream_fail_at is not None and self.stream_fail_at >= len(self.stream_pieces):
                raise self.stream_exc or RuntimeError("stream reset")
            if self.stream_exc is not None and self.stream_fail_at is None:
                raise self.stream_exc

        return _gen()

    def weather_fn(self, text):
        self.weather_calls.append(text)
        if self.weather_exc is not None:
            raise self.weather_exc
        return self.weather_result

    def web_search_fn(self, query, top_n=None, category=None, timeout=None):
        self.web_search_calls.append(
            {"query": query, "top_n": top_n, "category": category, "timeout": timeout}
        )
        if self.web_search_exc is not None:
            raise self.web_search_exc
        return [dict(r) for r in self.web_results]


@pytest.fixture
def env(monkeypatch, sample_chunks):
    """Patch every external boundary used by the real LangGraph pipeline."""
    e = MockEnv(sample_chunks)
    monkeypatch.setattr(a_intent, "chat_json", e.intent_json)
    monkeypatch.setattr(b_rewrite, "chat", e.rewrite_chat)
    monkeypatch.setattr(c_retrieve, "embed_query", e.embed)
    monkeypatch.setattr(c_retrieve, "get_milvus_client", lambda: e.milvus)
    monkeypatch.setattr(
        c_retrieve,
        "get_collection",
        lambda name: e.documents if name == "documents" else e.chunks,
    )
    monkeypatch.setattr(d_rerank, "rerank", e.rerank)
    monkeypatch.setattr(e_judge, "chat_json", e.judge_json)
    monkeypatch.setattr(f_generate, "stream_chat", e.stream_chat)
    # v1.5 nodes
    monkeypatch.setattr(h_weather, "get_weather_answer", e.weather_fn)
    monkeypatch.setattr(i_general, "stream_chat", e.stream_chat)
    monkeypatch.setattr(i_general, "web_search", e.web_search_fn)
    monkeypatch.setattr(j_web_search, "web_search", e.web_search_fn)
    return e
