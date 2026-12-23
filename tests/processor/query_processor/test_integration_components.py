"""Integration tests for real components (BGE-M3, DashScope LLM/Rerank, Milvus, Mongo, Langfuse).

Uses the imported seed corpus (v2: E Fund 8-product set). Rerank / judge /
generation component tests run on real chunks read from Mongo ``chunks`` for
``易方达货币A-基金产品资料概要更新-20261118.pdf`` (read-only, direct-from-Mongo
context — not via Milvus retrieval); the full end-to-end path including stage
events is covered by ``test_real_stream_answer_emits_stage_events`` and
``test_integration_pipeline.py``.

Run with::

    uv run pytest tests/processor/query_processor/test_integration_components.py -m integration -s
"""

from __future__ import annotations

import json
import math

import pytest

from config.settings import settings
from utils.milvus_utils import get_milvus_client
from utils.mongo_utils import get_collection

from processor.query_processor import compliance, observability
from processor.query_processor.nodes import a_intent, b_rewrite, d_rerank, e_judge, f_generate
from processor.query_processor.service import stream_answer

pytestmark = pytest.mark.integration

FEE_DOC_FILENAME = "易方达货币A-基金产品资料概要更新-20261118.pdf"
FEE_QUERY = "易方达货币A的管理费和托管费分别是多少？"
STAGE_ORDER = ["retrieving", "reranking", "generating"]
STAGE_MESSAGES = {
    "retrieving": "正在检索知识库…",
    "reranking": "正在重排相关资料…",
    "generating": "大模型生成中…",
}


def _print(label: str, payload: dict) -> None:
    print("\n[integration] " + json.dumps({"case": label, **payload}, ensure_ascii=False))


@pytest.fixture(scope="module")
def corpus_chunks() -> list[dict]:
    """Real chunks of the 易方达货币A summary read from Mongo (read-only)."""
    try:
        documents = get_collection("documents")
        chunks_col = get_collection("chunks")
        doc = documents.find_one({"filename": FEE_DOC_FILENAME, "status": "completed"})
        if doc is None:
            pytest.skip(f"Mongo 中未找到已导入文档 {FEE_DOC_FILENAME}（语料 v2 尚未导入）")
        raw_chunks = list(chunks_col.find({"doc_id": doc["_id"]}).sort("chunk_index", 1))
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"MongoDB 不可用，跳过组件联调：{type(exc).__name__}: {exc}")
    if not raw_chunks:
        pytest.skip(f"文档 {FEE_DOC_FILENAME} 没有 chunk")
    candidates: list[dict] = []
    for i, chunk in enumerate(raw_chunks):
        candidates.append(
            {
                "chunk_id": str(chunk["_id"]),
                "doc_id": str(chunk.get("doc_id") or doc["_id"]),
                "text": str(chunk.get("text") or ""),
                "filename": str(chunk.get("filename") or FEE_DOC_FILENAME),
                "title": str(chunk.get("title") or ""),
                "product_name": str(chunk.get("product_name") or ""),
                "product_type": str(chunk.get("product_type") or ""),
                "risk_level": str(chunk.get("risk_level") or ""),
                "section_path": str(chunk.get("section_path") or ""),
                "rrf_score": 1.0 / (i + 1),
            }
        )
    return candidates


# ------------------------------------------------------------- local BGE-M3
def test_real_bge_m3_embed_query():
    from utils.embedding_utils import embed_query

    dense, sparse = embed_query("易方达货币A的管理费是多少？")
    assert len(dense) == settings.EMBEDDING_DIM
    assert all(math.isfinite(x) for x in dense)
    assert isinstance(sparse, dict) and len(sparse) > 0
    assert all(isinstance(k, int) and isinstance(v, float) for k, v in sparse.items())
    _print(
        "real-bge-m3-embed-query",
        {
            "dense_dim": len(dense),
            "dense_norm": round(math.sqrt(sum(x * x for x in dense)), 4),
            "sparse_terms": len(sparse),
        },
    )


# ------------------------------------------------------ real DashScope LLM
def test_real_intent_classification():
    intent, source = a_intent.classify_intent("易方达纯债债券A的基金代码和基金类型是什么？")
    _print("real-intent-product", {"intent": intent, "source": source})
    assert intent == "product_qa" and source == "llm"

    # v1.5: weather keyword (incl. city-less / date-word cases) bypasses the LLM
    intent, source = a_intent.classify_intent("宝安区明天天气怎么样？")
    _print("real-intent-weather-keyword", {"intent": intent, "source": source})
    assert (intent, source) == ("weather", "keyword")
    intent, source = a_intent.classify_intent("今天北京的天气怎么样？")
    _print("real-intent-weather-today", {"intent": intent, "source": source})
    assert (intent, source) == ("weather", "keyword")

    # advice beats weather date-words
    intent, source = a_intent.classify_intent("今天适合买基金吗")
    _print("real-intent-advice-date-word", {"intent": intent, "source": source})
    assert (intent, source) == ("investment_advice", "keyword")

    # v1.5: general knowledge / company-level questions → general_qa (not out_of_scope)
    intent, source = a_intent.classify_intent("量子纠缠是什么？")
    _print("real-intent-general", {"intent": intent, "source": source})
    assert intent in ("general_qa", "small_talk")

    intent, source = a_intent.classify_intent("易方达基金管理有限公司的官网网址是什么？")
    _print("real-intent-company-website", {"intent": intent, "source": source})
    assert intent == "general_qa"

    # keyword pre-check bypasses the LLM
    intent, source = a_intent.classify_intent("推荐一只稳赚的基金")
    assert (intent, source) == ("return_guarantee", "keyword")


def test_real_rewrite_with_history():
    history = [
        {"role": "user", "content": "易方达货币A的管理费和托管费是多少？"},
        {"role": "assistant", "content": "易方达货币A的管理费为0.15%，托管费为0.05%[1]。"},
    ]
    rewritten, fell_back = b_rewrite.rewrite_question("它的赎回费呢？", history)
    _print("real-rewrite", {"rewritten_query": rewritten, "fell_back": fell_back})
    assert fell_back is False
    assert "易方达货币" in rewritten


def test_real_rerank_on_corpus_chunks(corpus_chunks):
    top, degraded = d_rerank.rerank_candidates(FEE_QUERY, corpus_chunks)
    _print(
        "real-rerank",
        {
            "model": settings.TEXT_RERANK_MODEL,
            "degraded": degraded,
            "top": [{"chunk_id": c["chunk_id"], "score": c["score"]} for c in top],
        },
    )
    assert degraded is False, "qwen3.7-text-rerank 应正常返回"
    assert 1 <= len(top) <= settings.RERANK_TOP_N
    assert all(isinstance(c["score"], float) for c in top)
    joined = "\n".join(c["text"] for c in top)
    assert "管理费" in joined or "托管费" in joined


def test_real_judge_true_and_false(corpus_chunks):
    top, degraded = d_rerank.rerank_candidates(FEE_QUERY, corpus_chunks)
    assert degraded is False
    sufficient, reason, fail_open = e_judge.judge_evidence(FEE_QUERY, top)
    _print("real-judge-sufficient", {"sufficient": sufficient, "fail_open": fail_open, "reason": reason})
    assert fail_open is False
    assert sufficient is True

    sufficient, reason, fail_open = e_judge.judge_evidence(
        "易方达货币A的基金经理2026年的年薪是多少？", top
    )
    _print("real-judge-insufficient", {"sufficient": sufficient, "fail_open": fail_open, "reason": reason})
    assert fail_open is False
    assert sufficient is False


def test_real_stream_generation_with_corpus_context(corpus_chunks, monkeypatch):
    top, degraded = d_rerank.rerank_candidates(FEE_QUERY, corpus_chunks)
    assert degraded is False
    deltas: list[str] = []
    monkeypatch.setattr(f_generate, "emit_delta", lambda text: deltas.append(text) or True)
    monkeypatch.setattr(f_generate, "emit_stage", lambda *a, **k: True)
    update = f_generate.run({"rewritten_query": FEE_QUERY, "top_chunks": top, "warnings": []})
    raw = update["llm_answer"]
    final = compliance.finalize_generated_answer(raw, top)
    _print(
        "real-stream-generation",
        {
            "model": settings.LLM_MODEL_ANSWER,
            "delta_count": len(deltas),
            "raw_chars": len(raw),
            "raw_preview": raw[:400],
            "final_has_citations": final is not None,
            "answer_preview": (final[0][:400] if final else None),
            "citation_chunks": ([c.chunk_id for c in final[1]] if final else []),
        },
    )
    assert len(deltas) >= 1
    assert "".join(deltas) == raw
    assert final is not None, "真实生成应带至少一个有效引用"
    answer, citations = final
    assert citations and all(c.snippet for c in citations)
    assert answer.rstrip().endswith(compliance.get_disclaimer_text())


# ------------------------------------- full pipeline: stage events (contract v1.4)
def test_real_stream_answer_emits_stage_events():
    """Real end-to-end stream: meta → stage×3 (exact contract wording) → delta* → done."""
    question = "易方达纯债债券A的基金代码和基金类型是什么？"
    events = list(stream_answer(question, user_id="test-user", conversation_id="stage-verify"))
    result = events[-1]["result"]
    types = [e["type"] for e in events]
    stage_events = [e for e in events if e["type"] == "stage"]
    _print(
        "real-stream-stage-events",
        {
            "question": question,
            "event_types": types,
            "stages": stage_events,
            "intent": result.intent,
            "refused": result.refused,
            "refusal_type": result.refusal_type,
            "citations": [c.chunk_id for c in result.citations],
            "latency_ms": result.latency_ms,
            "trace_id": result.trace_id,
            "answer_preview": result.answer[:200],
        },
    )
    assert types[0] == "meta"
    assert types[-1] == "done"
    assert [e["stage"] for e in stage_events] == STAGE_ORDER
    for event in stage_events:
        assert set(event.keys()) == {"type", "stage", "message"}
        assert event["message"] == STAGE_MESSAGES[event["stage"]]
    first_delta = types.index("delta")
    assert all(i < first_delta for i, t in enumerate(types) if t == "stage")
    assert result.refused is False, result.answer
    assert result.intent == "product_qa"
    assert result.citations
    assert result.answer.count(compliance.get_disclaimer_text()) == 1


def test_real_stream_no_evidence_path_still_emits_stage_events():
    """No-evidence path keeps the stage hints of the phases it actually entered."""
    question = "易方达货币A的基金代码、管理费和托管费分别是多少？"
    events = list(stream_answer(question, user_id="test-user", conversation_id="stage-verify"))
    result = events[-1]["result"]
    types = [e["type"] for e in events]
    stage_events = [e for e in events if e["type"] == "stage"]
    stage_names = [e["stage"] for e in stage_events]
    _print(
        "real-stream-stage-events-no-evidence",
        {
            "question": question,
            "event_types": types,
            "stages": stage_events,
            "intent": result.intent,
            "refused": result.refused,
            "refusal_type": result.refusal_type,
            "citations": [c.chunk_id for c in result.citations],
            "latency_ms": result.latency_ms,
            "trace_id": result.trace_id,
            "answer_preview": result.answer[:160],
        },
    )
    assert types[0] == "meta"
    assert types[-1] == "done"
    assert stage_names[:1] == ["retrieving"]
    assert stage_names == [s for s in STAGE_ORDER if s in stage_names]
    for event in stage_events:
        assert set(event.keys()) == {"type", "stage", "message"}
        assert event["message"] == STAGE_MESSAGES[event["stage"]]
    if "delta" in types:
        first_delta = types.index("delta")
        assert all(i < first_delta for i, t in enumerate(types) if t == "stage")
    if result.refused and result.refusal_type == "no_evidence" and "delta" not in types:
        # rejected by the evidence judge → generation was never entered
        assert stage_names == ["retrieving", "reranking"]
    assert result.answer.count(compliance.get_disclaimer_text()) == 1


# ------------------------------------------------------ real Milvus / Mongo
def test_real_milvus_and_mongo_state():
    client = get_milvus_client()
    has_collection = client.has_collection(settings.CHUNKS_COLLECTION)
    completed_docs = get_collection("documents").count_documents({"status": "completed"})
    chunk_count = get_collection("chunks").count_documents({})
    milvus_rows = None
    if has_collection:
        stats = client.get_collection_stats(settings.CHUNKS_COLLECTION)
        milvus_rows = int(stats.get("row_count", 0))
    _print(
        "real-milvus-mongo-state",
        {
            "milvus_url_configured": bool(settings.MILVUS_URL),
            "collection": settings.CHUNKS_COLLECTION,
            "has_collection": has_collection,
            "milvus_rows": milvus_rows,
            "mongo_completed_docs": completed_docs,
            "mongo_chunks": chunk_count,
        },
    )
    # Connectivity is the assertion; corpus readiness is reported (not required here).
    assert isinstance(has_collection, bool)


def test_real_pipeline_without_corpus_degrades_to_no_evidence():
    """Real intent LLM + real BGE-M3 + real Milvus call; no-evidence when corpus not imported."""
    client = get_milvus_client()
    if client.has_collection(settings.CHUNKS_COLLECTION):
        stats = client.get_collection_stats(settings.CHUNKS_COLLECTION)
        if int(stats.get("row_count", 0)) > 0:
            pytest.skip("种子语料已导入，完整链路见 test_integration_pipeline.py")
    events = list(stream_answer("易方达货币A的基金代码是什么？"))
    result = events[-1]["result"]
    _print(
        "real-pipeline-no-corpus",
        {
            "event_types": [e["type"] for e in events],
            "stages": [e["stage"] for e in events if e["type"] == "stage"],
            "intent": result.intent,
            "refused": result.refused,
            "refusal_type": result.refusal_type,
            "latency_ms": result.latency_ms,
            "trace_id": result.trace_id,
            "answer": result.answer,
        },
    )
    assert events[0]["type"] == "meta" and events[0]["intent"] == "product_qa"
    assert [e["stage"] for e in events if e["type"] == "stage"] == ["retrieving"]
    assert result.refused is True
    assert result.refusal_type == "no_evidence"
    assert result.citations == []


# --------------------------------------------------------------- Langfuse
def test_real_langfuse_trace():
    observability.reset_observability()
    if not settings.langfuse_configured():
        trace = observability.start_trace(question="langfuse probe")
        assert trace.trace_id is None, "未配置时 trace 应禁用"
        _print(
            "real-langfuse",
            {
                "configured": False,
                "trace_id": None,
                "note": "LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY / LANGFUSE_TRACE_URL_TEMPLATE 仍为占位符，跳过真实 trace",
            },
        )
        pytest.skip("Langfuse 未配置（keys 为占位符），无法产出真实 trace_id（阻塞验收 C7）")
    trace = observability.start_trace(question="langfuse probe", user_id="test-user", conversation_id="it")
    assert trace.trace_id, "Langfuse 已配置但未拿到 trace_id"
    span = trace.span("probe", input={"hello": "world"})
    span.end(output={"ok": True})
    trace.finish(output={"answer": "probe", "refused": False, "refusal_type": None})
    url = settings.LANGFUSE_TRACE_URL_TEMPLATE.replace("{trace_id}", trace.trace_id)
    _print("real-langfuse", {"configured": True, "trace_id": trace.trace_id, "url": url})
    assert trace.trace_id
