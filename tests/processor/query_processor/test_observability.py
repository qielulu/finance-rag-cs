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
    assert meta["intent"] == "product_qa"
    assert meta["refused"] is False
    assert meta["refusal_type"] is None
    assert meta["citations_count"] == 2
    # chunk_ids / rerank_scores follow the reranked top-chunk order (d1:0001 scored 0.93 first)
    assert meta["chunk_ids"] == ["d1:0001", "d1:0000"]
    assert meta["rerank_scores"] == [0.93, 0.88]

    output = root.output
    assert output["refused"] is False
    assert output["refusal_type"] is None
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
    }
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
