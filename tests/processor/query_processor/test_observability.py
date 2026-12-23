"""Offline tests for observability.py (Langfuse wrapper) using a fake SDK client."""

from __future__ import annotations

import pytest

from config.settings import settings
from processor.query_processor import observability
from processor.query_processor.service import stream_answer

QUESTION = "天弘余额宝货币市场基金的管理费是多少？"


class FakeObservation:
    def __init__(self, name: str, trace_id: str = "trace-abc123"):
        self.name = name
        self.trace_id = trace_id
        self.id = "span-id"
        self.init_kwargs: dict = {}
        self.updates: list[dict] = []
        self.children: list["FakeObservation"] = []
        self.child_init_kwargs: list[dict] = []
        self.ended = False

    def update(self, **kwargs):
        self.updates.append(kwargs)

    def end(self, **kwargs):
        self.ended = True

    def start_observation(self, **kwargs):
        child = FakeObservation(kwargs.get("name") or "", self.trace_id)
        child.init_kwargs = kwargs
        self.children.append(child)
        return child

    # helpers
    @property
    def metadata(self) -> dict:
        merged: dict = {}
        for update in self.updates:
            if isinstance(update.get("metadata"), dict):
                merged.update(update["metadata"])
        return merged

    @property
    def output(self):
        out = None
        for update in self.updates:
            if "output" in update:
                out = update["output"]
        return out

    @property
    def levels(self) -> list:
        return [u.get("level") for u in self.updates if u.get("level") is not None]

    def child_names(self) -> list[str]:
        return [c.name for c in self.children]


class FakeClient:
    def __init__(self, fail_start: bool = False, fail_new: bool = False, fail_flush: bool = False):
        self.roots: list[FakeObservation] = []
        self.flush_count = 0
        self.fail_start = fail_start
        self.fail_new = fail_new
        self.fail_flush = fail_flush

    def start_observation(self, **kwargs):
        if self.fail_start:
            raise RuntimeError("langfuse unreachable")
        root = FakeObservation(kwargs.get("name") or "")
        root.init_kwargs = kwargs
        if self.fail_new:
            root.start_observation = self._raise  # type: ignore[method-assign]
        self.roots.append(root)
        return root

    @staticmethod
    def _raise(**kwargs):
        raise RuntimeError("span failed")

    def flush(self):
        self.flush_count += 1
        if self.fail_flush:
            raise RuntimeError("flush failed")


def _enable_langfuse(monkeypatch):
    monkeypatch.setattr(settings, "LANGFUSE_HOST", "http://127.0.0.1:3000")
    monkeypatch.setattr(settings, "LANGFUSE_PUBLIC_KEY", "pk-lf-test")
    monkeypatch.setattr(settings, "LANGFUSE_SECRET_KEY", "sk-lf-test")
    observability.reset_observability()


def test_disabled_when_keys_missing():
    trace = observability.start_trace(question="q")
    assert trace.trace_id is None
    assert trace.enabled is False
    span = trace.span("intent", input={"q": 1})
    assert span.active is False
    span.update(output={"x": 1})
    span.end(output={"x": 2})
    trace.set_metadata(intent="product_qa")
    trace.finish(output={"answer": "a"})
    assert trace.trace_id is None


def test_enabled_trace_and_spans_end_and_flush(monkeypatch):
    _enable_langfuse(monkeypatch)
    fake_client = FakeClient()
    monkeypatch.setattr(observability, "_get_client", lambda: fake_client)

    trace = observability.start_trace(
        question="q1",
        filters={"product_type": "固收类"},
        history_turns=2,
        user_id="admin",
        conversation_id="conv1",
    )
    assert trace.trace_id == "trace-abc123"
    assert trace.enabled is True
    assert len(fake_client.roots) == 1
    root = fake_client.roots[0]
    assert root.name == "chat-answer"
    assert root.init_kwargs["input"] == {
        "question": "q1",
        "filters": {"product_type": "固收类"},
        "history_turns": 2,
        "web_search": False,
    }

    span = trace.span("milvus_search", input={"filter_expr": None}, metadata={"k": 1})
    assert span.active is True
    span.update(output={"recall_count": 3})
    span.end(output={"recall_count": 3}, level="WARNING")
    assert root.children[0].name == "milvus_search"
    assert root.children[0].ended is True
    assert root.children[0].output == {"recall_count": 3}
    assert root.children[0].levels == ["WARNING"]
    # second end is a no-op
    span.end(output={"ignored": True})
    assert root.children[0].output == {"recall_count": 3}

    trace.set_metadata(intent="product_qa", refused=False)
    trace.finish(
        output={"answer": "ans", "refused": False, "refusal_type": None},
        metadata={"citations_count": 2, "chunk_ids": ["a", "b"], "rerank_scores": [0.9, 0.8]},
    )
    assert root.ended is True
    assert fake_client.flush_count == 1
    assert root.output == {"answer": "ans", "refused": False, "refusal_type": None}
    meta = root.metadata
    assert meta["user_id"] == "admin"
    assert meta["conversation_id"] == "conv1"
    assert meta["intent"] == "product_qa"
    assert meta["refused"] is False
    assert meta["citations_count"] == 2
    assert meta["chunk_ids"] == ["a", "b"]
    assert meta["rerank_scores"] == [0.9, 0.8]


def test_start_trace_uses_native_user_and_session_propagation(monkeypatch):
    _enable_langfuse(monkeypatch)
    fake_client = FakeClient()
    monkeypatch.setattr(observability, "_get_client", lambda: fake_client)
    captured: dict = {}

    class NativeContext:
        def __enter__(self):
            captured["entered"] = True
            return self

        def __exit__(self, *_args):
            captured["exited"] = True
            return False

    def native_context(**kwargs):
        captured.update(kwargs)
        return NativeContext()

    monkeypatch.setattr(observability, "_native_trace_context", native_context)
    trace = observability.start_trace(
        question="q",
        user_id="guest:00000000-0000-4000-8000-000000000001",
        conversation_id="conversation-1",
    )
    assert trace.enabled is True
    assert captured == {
        "user_id": "guest:00000000-0000-4000-8000-000000000001",
        "session_id": "conversation-1",
        "entered": True,
        "exited": True,
    }
    root = fake_client.roots[0]
    # Existing metadata remains for v2/v2.1 compatibility.
    assert root.init_kwargs["metadata"]["user_id"] == captured["user_id"]
    assert root.init_kwargs["metadata"]["conversation_id"] == "conversation-1"


def test_native_trace_propagation_failure_keeps_trace_metadata(monkeypatch):
    _enable_langfuse(monkeypatch)
    fake_client = FakeClient()
    monkeypatch.setattr(observability, "_get_client", lambda: fake_client)

    def unavailable(**_kwargs):
        raise RuntimeError("old langfuse sdk")

    monkeypatch.setattr(observability, "_native_trace_context", unavailable)
    trace = observability.start_trace(
        question="q", user_id="user", conversation_id="conv"
    )
    assert trace.enabled is True
    assert fake_client.roots[0].init_kwargs["metadata"]["user_id"] == "user"
    assert fake_client.roots[0].init_kwargs["metadata"]["conversation_id"] == "conv"


def test_start_observation_failure_returns_disabled(monkeypatch):
    _enable_langfuse(monkeypatch)
    monkeypatch.setattr(observability, "_get_client", lambda: FakeClient(fail_start=True))
    trace = observability.start_trace(question="q")
    assert trace.trace_id is None
    assert trace.enabled is False


def test_span_creation_failure_is_ignored(monkeypatch):
    _enable_langfuse(monkeypatch)
    client = FakeClient(fail_new=True)
    monkeypatch.setattr(observability, "_get_client", lambda: client)
    trace = observability.start_trace(question="q")
    assert trace.trace_id == "trace-abc123"
    span = trace.span("intent")
    assert span.active is False
    span.update(output={"x": 1})
    span.end(output={"x": 1})
    trace.finish(output={"answer": "ok"})
    assert client.flush_count == 1


def test_flush_failure_is_swallowed(monkeypatch):
    _enable_langfuse(monkeypatch)
    client = FakeClient(fail_flush=True)
    monkeypatch.setattr(observability, "_get_client", lambda: client)
    trace = observability.start_trace(question="q")
    trace.finish(output={"answer": "ok"})  # must not raise
    assert client.flush_count == 1


def test_client_init_failure_is_swallowed(monkeypatch):
    _enable_langfuse(monkeypatch)

    def boom():
        raise RuntimeError("bad host")

    monkeypatch.setattr(observability, "_get_client", boom)
    trace = observability.start_trace(question="q")
    assert trace.trace_id is None


def test_full_normal_pipeline_emits_expected_spans_and_metadata(env, monkeypatch):
    _enable_langfuse(monkeypatch)
    client = FakeClient()
    monkeypatch.setattr(observability, "_get_client", lambda: client)

    events = list(
        stream_answer(
            QUESTION,
            filters={"risk_level": "R1"},
            user_id="admin",
            conversation_id="conv-1",
        )
    )
    result = events[-1]["result"]
    assert result.trace_id == "trace-abc123"

    root = client.roots[0]
    assert root.name == "chat-answer"
    assert root.init_kwargs["input"] == {
        "question": QUESTION,
        "filters": {"risk_level": "R1"},
        "history_turns": 0,
        "web_search": False,
    }
    assert root.ended is True
    assert client.flush_count == 1

    names = root.child_names()
    for expected in (
        "intent",
        "rewrite",
        "embedding",
        "milvus_search",
        "fetch_chunks",
        "rerank",
        "evidence_judge",
        "generation",
    ):
        assert expected in names, f"missing span {expected}"
    assert all(child.ended for child in root.children)

    by_name = {c.name: c for c in root.children}
    assert by_name["milvus_search"].output["recall_count"] == 2
    assert by_name["milvus_search"].output["chunk_ids"] == ["d1:0000", "d1:0001"]
    assert by_name["rerank"].output["degraded"] is False
    assert by_name["rerank"].output["returned"] == 2
    assert by_name["evidence_judge"].output["sufficient"] is True
    assert by_name["generation"].init_kwargs.get("model") == "qwen3.8-flash"
    assert by_name["embedding"].output["dense_dim"] == 3

    meta = root.metadata
    assert meta["user_id"] == "admin"
    assert meta["conversation_id"] == "conv-1"
    assert meta["rewritten_query"] == QUESTION
    assert meta["raw_question"] == QUESTION
    assert meta["normalized_question"] == QUESTION
    assert meta["rewrite_reason"] == "single_turn"
    assert meta["rewrite_skipped"] is False
    assert meta["intent"] == "product_qa"
    assert meta["refused"] is False
    assert meta["refusal_type"] is None
    assert meta["answer_source"] == "kb"
    assert meta["citations_count"] == 2
    # chunk_ids / rerank_scores follow the reranked top-chunk order (d1:0001 scored 0.93 first)
    assert meta["chunk_ids"] == ["d1:0001", "d1:0000"]
    assert meta["rerank_scores"] == [0.93, 0.88]
    assert meta["web_search"] is False
    assert meta["web_results_count"] == 0
    assert meta["web_citations_count"] == 0

    output = root.output
    assert output["refused"] is False
    assert output["refusal_type"] is None
    assert output["answer_source"] == "kb"
    assert output["answer"] == result.answer[:2000]


def test_early_exit_pipeline_trace(monkeypatch):
    _enable_langfuse(monkeypatch)
    client = FakeClient()
    monkeypatch.setattr(observability, "_get_client", lambda: client)

    events = list(stream_answer("推荐一只基金", user_id="user", conversation_id="conv-2"))
    result = events[-1]["result"]
    assert result.trace_id == "trace-abc123"
    root = client.roots[0]
    assert root.child_names() == ["intent"]
    assert root.metadata["intent"] == "investment_advice"
    assert root.metadata["rewritten_query"] == "推荐一只基金"
    assert root.metadata["refused"] is True
    assert root.metadata["refusal_type"] == "investment_advice"
    assert root.metadata["citations_count"] == 0
    assert root.output == {
        "answer": result.answer[:2000],
        "refused": True,
        "refusal_type": "investment_advice",
        "answer_source": "refusal",
    }
    assert root.metadata["answer_source"] == "refusal"
    assert client.flush_count == 1


def test_no_evidence_pipeline_trace(env, monkeypatch):
    _enable_langfuse(monkeypatch)
    client = FakeClient()
    monkeypatch.setattr(observability, "_get_client", lambda: client)
    env.judge_response = {"sufficient": False, "reason": "不足"}

    events = list(stream_answer(QUESTION))
    root = client.roots[0]
    assert events[-1]["result"].trace_id == "trace-abc123"
    assert root.metadata["refused"] is True
    assert root.metadata["refusal_type"] == "no_evidence"
    assert root.metadata["citations_count"] == 0
    assert root.output["refusal_type"] == "no_evidence"


def test_error_path_finishes_trace_with_error(env, monkeypatch):
    _enable_langfuse(monkeypatch)
    client = FakeClient()
    monkeypatch.setattr(observability, "_get_client", lambda: client)
    env.embed_exc = RuntimeError("CUDA OOM")

    from processor.query_processor.errors import RetrievalPipelineError

    with pytest.raises(RetrievalPipelineError):
        list(stream_answer(QUESTION))
    root = client.roots[0]
    assert root.ended is True
    assert root.output["error"]["code"] == "EMBEDDING_UNAVAILABLE"
    assert "ERROR" in root.levels
    assert client.flush_count == 1


def test_stage_failure_does_not_change_trace(env, monkeypatch):
    """Best-effort stage events: failure must not alter spans, metadata or trace_id."""
    from processor.query_processor.nodes import c_retrieve, d_rerank, f_generate

    _enable_langfuse(monkeypatch)
    client = FakeClient()
    monkeypatch.setattr(observability, "_get_client", lambda: client)
    baseline_events = list(stream_answer(QUESTION))
    baseline_result = baseline_events[-1]["result"]
    baseline_root = client.roots[0]
    baseline_names = baseline_root.child_names()
    baseline_meta = dict(baseline_root.metadata)

    def boom(*args, **kwargs):
        raise RuntimeError("stage boom")

    monkeypatch.setattr(c_retrieve, "emit_stage", boom)
    monkeypatch.setattr(d_rerank, "emit_stage", boom)
    monkeypatch.setattr(f_generate, "emit_stage", boom)

    events = list(stream_answer(QUESTION))
    result = events[-1]["result"]
    assert all(e["type"] != "stage" for e in events)
    assert result.trace_id == baseline_result.trace_id == "trace-abc123"
    assert result.answer == baseline_result.answer
    assert result.citations == baseline_result.citations
    assert result.refused == baseline_result.refused is False

    root = client.roots[1]
    assert root.child_names() == baseline_names
    for expected in ("intent", "rewrite", "embedding", "milvus_search", "fetch_chunks", "rerank", "evidence_judge", "generation"):
        assert expected in root.child_names()
    assert root.metadata["citations_count"] == baseline_meta["citations_count"] == 2
    assert root.metadata["chunk_ids"] == baseline_meta["chunk_ids"]
    assert root.metadata["rerank_scores"] == baseline_meta["rerank_scores"]
    assert root.output == baseline_root.output
    assert root.ended is True


# --------------------------------------------------- v1.5 tools in traces
def _tomorrow_cn() -> str:
    """Next day in Asia/Shanghai (RW-004: date-independent assertions)."""
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo

    return (datetime.now(ZoneInfo("Asia/Shanghai")).date() + timedelta(days=1)).isoformat()


def test_weather_tool_trace_span_and_metadata(env, monkeypatch):
    _enable_langfuse(monkeypatch)
    client = FakeClient()
    monkeypatch.setattr(observability, "_get_client", lambda: client)

    # Offline + date-independent: build the mocked weather payload with "tomorrow"
    # computed dynamically in Asia/Shanghai (never a hard-coded calendar date).
    tomorrow = _tomorrow_cn()
    payload = dict(env.weather_result)
    payload["answer"] = (
        f"深圳市宝安区 {tomorrow}（周二）：阴，气温 10～19℃，降水概率 4%。\n"
        "注：区级以所在城市预报为参考（当前展示深圳市预报）。\n数据来源：Open-Meteo\n\n"
        "天气信息仅供参考，请以当地气象部门最新发布为准。"
    )
    payload["days"] = [{"date": tomorrow, "weekday": "周二", "offset": 1, "description": "阴"}]
    payload["citations"] = [
        dict(
            env.weather_result["citations"][0],
            title=f"深圳市 {tomorrow} 天气预报",
            snippet=f"{tomorrow}（周二）阴，10～19℃，降水概率 4%",
        )
    ]
    env.weather_result = payload

    events = list(stream_answer("宝安区明天天气怎么样？", user_id="test-user"))
    result = events[-1]["result"]
    assert result.trace_id == "trace-abc123"
    root = client.roots[0]
    assert root.child_names() == ["intent", "rewrite", "weather_tool"]
    weather_span = root.children[root.child_names().index("weather_tool")]
    assert weather_span.ended is True
    assert weather_span.output["status"] == "ok"
    assert weather_span.output["provider"] == "open-meteo"
    assert weather_span.output["citations"] == 1
    assert weather_span.output["days"] == 1
    assert isinstance(weather_span.output["elapsed_ms"], int)
    wm = weather_span.metadata
    assert wm["status"] == "ok"
    assert wm["city"] == "深圳市"
    assert wm["district"] == "宝安区"
    assert wm["dates"] == [tomorrow]
    assert wm["provider"] == "open-meteo"
    assert "elapsed_ms" in wm

    meta = root.metadata
    assert meta["intent"] == "weather"
    assert meta["answer_source"] == "weather"
    assert meta["weather_status"] == "ok"
    assert meta["weather_provider"] == "open-meteo"
    assert meta["weather_city"] == "深圳市"
    assert meta["refused"] is False
    assert meta["citations_count"] == 1
    assert root.output["answer_source"] == "weather"


def test_web_search_trace_flags_counts_and_degradation(env, monkeypatch):
    _enable_langfuse(monkeypatch)
    client = FakeClient()
    monkeypatch.setattr(observability, "_get_client", lambda: client)

    # product_qa + web_search=true: web_search span + metadata flags/counts
    env.rerank_response = [
        {"index": 2, "relevance_score": 0.95},
        {"index": 0, "relevance_score": 0.90},
    ]
    env.stream_pieces = ["答案[1][2]。"]

    events = list(stream_answer(QUESTION, web_search=True))
    result = events[-1]["result"]
    root = client.roots[0]
    assert root.init_kwargs["input"]["web_search"] is True
    assert "web_search" in root.child_names()
    ws_span = root.children[root.child_names().index("web_search")]
    assert ws_span.output["count"] == 2
    assert ws_span.output["degraded"] is False
    assert ws_span.metadata["purpose"] == "product_qa"
    meta = root.metadata
    assert meta["web_search"] is True
    assert meta["web_results_count"] == 2
    assert meta["web_citations_count"] == 1
    assert meta["web_search_degraded"] is False
    assert meta["answer_source"] == result.answer_source == "kb"
    assert meta["warnings"] == []

    # degraded web search (failure) → flag + degraded recorded, KB-only answer
    env.web_search_exc = RuntimeError("mcp timeout")
    env.rerank_response = [{"index": 1, "relevance_score": 0.93}, {"index": 0, "relevance_score": 0.88}]
    env.stream_pieces = ["本基金的管理费为0.30%[2]", "，托管费为0.07%[1]。"]
    events = list(stream_answer(QUESTION, web_search=True))
    root2 = client.roots[1]
    ws_span2 = root2.children[root2.child_names().index("web_search")]
    assert ws_span2.output["degraded"] is True
    assert ws_span2.output["count"] == 0
    assert ws_span2.levels == ["WARNING"]
    meta2 = root2.metadata
    assert meta2["web_search"] is True
    assert meta2["web_results_count"] == 0
    assert meta2["web_search_degraded"] is True
    assert "web_search_failed" in meta2["warnings"]
    assert meta2["answer_source"] == "kb"


def test_general_path_trace(env, monkeypatch):
    _enable_langfuse(monkeypatch)
    client = FakeClient()
    monkeypatch.setattr(observability, "_get_client", lambda: client)
    env.intent_response = {"intent": "general_qa", "reason": "算术"}
    env.stream_pieces = ["1+1", "等于2。"]

    events = list(stream_answer("1+1等于几？"))
    result = events[-1]["result"]
    assert result.trace_id == "trace-abc123"
    root = client.roots[0]
    assert root.child_names() == ["intent", "rewrite", "generation"]
    meta = root.metadata
    assert meta["intent"] == "general_qa"
    assert meta["answer_source"] == "general"
    assert meta["refused"] is False
    assert meta["refusal_type"] is None
    assert meta["citations_count"] == 0
    assert meta["web_search"] is False
    assert meta["web_results_count"] == 0
    assert root.output["answer_source"] == "general"


def test_product_filter_soft_merge_trace_metadata(env, monkeypatch):
    """RW-005: alias-derived product filter + soft-filter merge are recorded in trace metadata/spans."""
    _enable_langfuse(monkeypatch)
    client = FakeClient()
    monkeypatch.setattr(observability, "_get_client", lambda: client)

    from .helpers import FakeChunks, FakeDocuments, FakeMilvus, doc_from_chunk, hit

    matched_full = "易方达纯债债券型证券投资基金"
    env.documents = FakeDocuments(
        docs=[
            {"_id": "d1", "product_name": "天弘余额宝货币市场基金", "filename": "天弘余额宝货币市场基金-基金产品资料概要.pdf"},
            {"_id": "d2", "product_name": matched_full, "filename": "易方达纯债债券A-基金产品资料概要更新.pdf"},
        ]
    )
    extra_doc = doc_from_chunk(
        {
            "chunk_id": "d2:0000",
            "doc_id": "d2",
            "text": "易方达纯债债券A 管理费 年费率 0.30%",
            "filename": "易方达纯债债券A-基金产品资料概要更新.pdf",
            "title": "易方达纯债债券A-基金产品资料概要更新.pdf",
            "product_name": matched_full,
            "product_type": "固收类",
            "risk_level": "R2",
            "section_path": "基金运作相关费用",
        }
    )
    env.chunks = FakeChunks(list(env.chunks.docs) + [extra_doc])
    filtered = [[hit("d1:0000", 0.031), hit("d1:0001", 0.029)]]
    unfiltered = [[hit("d2:0000", 0.02, product_name=matched_full)]]
    env.milvus = FakeMilvus(hit_sequence=[filtered, filtered, unfiltered])

    events = list(stream_answer("易方达纯债债券A的管理费是多少？", user_id="test-user"))
    result = events[-1]["result"]
    assert result.refused is False
    root = client.roots[0]
    meta = root.metadata
    assert meta["matched_products"] == [matched_full]
    assert meta["product_filter_alias_used"] is True
    assert meta["soft_filter_merged"] is True
    assert meta["recall_expanded"] is True
    assert "soft_filter_merged_unfiltered" in meta["warnings"]

    names = root.child_names()
    ms_span = root.children[names.index("milvus_search")]
    assert ms_span.output["alias_used"] is True
    assert ms_span.output["soft_filter_merged"] is True
    assert ms_span.output["matched_products"] == [matched_full]
    assert ms_span.output["expansion_phrases"] == 1
    assert ms_span.metadata["soft_filter_merged"] is True
    assert ms_span.metadata["alias_used"] is True
