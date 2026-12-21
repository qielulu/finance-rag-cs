"""Integration tests for real components (BGE-M3, DashScope LLM/Rerank, Milvus, Langfuse).

These do NOT require the seed corpus to be imported into Milvus/Mongo:
- real local BGE-M3 ``embed_query``;
- real ``qwen3.8-flash`` intent / rewrite / judge / streaming generation;
- real ``qwen3.7-text-rerank`` on paragraphs read directly from a seed document
  (``data/seed/天弘余额宝...产品资料概要...md``) — clearly marked as direct-from-disk
  context, not retrieved from Milvus;
- real Milvus connectivity + collection state;
- real Langfuse trace when configured (otherwise records the blocker).

Run with::

    uv run pytest tests/processor/query_processor/test_integration_components.py -m integration -s
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from config.settings import REPO_ROOT, settings
from utils.milvus_utils import get_milvus_client
from utils.mongo_utils import get_collection

from processor.query_processor import compliance, observability
from processor.query_processor.nodes import a_intent, b_rewrite, d_rerank, e_judge, f_generate
from processor.query_processor.service import stream_answer

pytestmark = pytest.mark.integration

SEED_MD = (
    REPO_ROOT
    / "data"
    / "seed"
    / "天弘余额宝货币市场基金-基金产品资料概要(更新)-20260626.md"
)


def _print(label: str, payload: dict) -> None:
    print("\n[integration] " + json.dumps({"case": label, **payload}, ensure_ascii=False))


@pytest.fixture(scope="module")
def seed_chunks() -> list[dict]:
    """Paragraph chunks read directly from the seed Markdown (real corpus text)."""
    if not SEED_MD.exists():
        pytest.skip(f"种子文件不存在: {SEED_MD}")
    text = SEED_MD.read_text(encoding="utf-8")
    paragraphs = [p.strip() for p in text.split("\n\n") if len(p.strip()) >= 40]
    # Group small paragraphs into ~500-char blocks to mimic chunking.
    blocks: list[str] = []
    current = ""
    for para in paragraphs:
        if current and len(current) + len(para) > 500:
            blocks.append(current)
            current = para
        else:
            current = f"{current}\n{para}".strip()
    if current:
        blocks.append(current)
    chunks: list[dict] = []
    for i, block in enumerate(blocks[:12]):
        chunks.append(
            {
                "chunk_id": f"seed-md:{i:04d}",
                "doc_id": "seed-md",
                "text": block,
                "filename": SEED_MD.name,
                "title": "天弘余额宝货币市场基金基金产品资料概要（更新）",
                "product_name": "天弘余额宝货币市场基金",
                "product_type": "现金管理类",
                "risk_level": "R1",
                "section_path": "产品资料概要（原文直供，未经 Milvus）",
                "rrf_score": 1.0 / (i + 1),
            }
        )
    return chunks


# ------------------------------------------------------------- local BGE-M3
def test_real_bge_m3_embed_query():
    from utils.embedding_utils import embed_query

    dense, sparse = embed_query("天弘余额宝货币市场基金的管理费是多少？")
    assert len(dense) == settings.EMBEDDING_DIM
    assert all(math.isfinite(x) for x in dense)
    assert isinstance(sparse, dict) and len(sparse) > 0
    assert all(isinstance(k, int) and isinstance(v, float) for k, v in sparse.items())
    _print(
        "real-bge-m3-embed-query",
        {"dense_dim": len(dense), "dense_norm": round(math.sqrt(sum(x * x for x in dense)), 4), "sparse_terms": len(sparse)},
    )


# ------------------------------------------------------ real DashScope LLM
def test_real_intent_classification():
    intent, source = a_intent.classify_intent("天弘余额宝货币市场基金的管理费是多少？")
    _print("real-intent-product", {"intent": intent, "source": source})
    assert intent == "product_qa" and source == "llm"

    intent, source = a_intent.classify_intent("今天北京的天气怎么样？")
    _print("real-intent-out-of-scope", {"intent": intent, "source": source})
    assert intent == "out_of_scope"

    # keyword pre-check bypasses the LLM
    intent, source = a_intent.classify_intent("推荐一只稳赚的基金")
    assert (intent, source) == ("return_guarantee", "keyword")


def test_real_rewrite_with_history():
    history = [
        {"role": "user", "content": "天弘余额宝货币市场基金的管理费和托管费是多少？"},
        {"role": "assistant", "content": "天弘余额宝货币市场基金的管理费为0.30%，托管费为0.07%[1]。"},
    ]
    rewritten, fell_back = b_rewrite.rewrite_question("它的赎回费呢？", history)
    _print("real-rewrite", {"rewritten_query": rewritten, "fell_back": fell_back})
    assert fell_back is False
    assert "天弘余额宝" in rewritten


def test_real_rerank_on_seed_text(seed_chunks):
    query = "天弘余额宝货币市场基金的管理费和托管费是多少？"
    top, degraded = d_rerank.rerank_candidates(query, seed_chunks)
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


def test_real_judge_true_and_false(seed_chunks):
    top, degraded = d_rerank.rerank_candidates(
        "天弘余额宝货币市场基金的管理费和托管费是多少？", seed_chunks
    )
    assert degraded is False
    sufficient, reason, fail_open = e_judge.judge_evidence(
        "天弘余额宝货币市场基金的管理费和托管费是多少？", top
    )
    _print("real-judge-sufficient", {"sufficient": sufficient, "fail_open": fail_open, "reason": reason})
    assert fail_open is False
    assert sufficient is True

    sufficient, reason, fail_open = e_judge.judge_evidence(
        "天弘余额宝货币市场基金基金经理2026年的年薪是多少？", top
    )
    _print("real-judge-insufficient", {"sufficient": sufficient, "fail_open": fail_open, "reason": reason})
    assert fail_open is False
    assert sufficient is False


def test_real_stream_generation_with_seed_context(seed_chunks, monkeypatch):
    query = "天弘余额宝货币市场基金的管理费和托管费是多少？"
    top, degraded = d_rerank.rerank_candidates(query, seed_chunks)
    assert degraded is False
    deltas: list[str] = []
    monkeypatch.setattr(f_generate, "emit_delta", lambda text: deltas.append(text) or True)
    update = f_generate.run({"rewritten_query": query, "top_chunks": top, "warnings": []})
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
    events = list(stream_answer("天弘余额宝货币市场基金的管理费是多少？"))
    result = events[-1]["result"]
    _print(
        "real-pipeline-no-corpus",
        {
            "event_types": [e["type"] for e in events],
            "intent": result.intent,
            "refused": result.refused,
            "refusal_type": result.refusal_type,
            "latency_ms": result.latency_ms,
            "trace_id": result.trace_id,
            "answer": result.answer,
        },
    )
    assert events[0]["type"] == "meta" and events[0]["intent"] == "product_qa"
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
                "host_reachable": None,
                "note": "LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY / LANGFUSE_TRACE_URL_TEMPLATE 仍为占位符，跳过真实 trace",
            },
        )
        pytest.skip("Langfuse 未配置（keys 为占位符），无法产出真实 trace_id（阻塞验收 C7）")
    trace = observability.start_trace(question="langfuse probe", user_id="worker-b", conversation_id="it")
    assert trace.trace_id, "Langfuse 已配置但未拿到 trace_id"
    span = trace.span("probe", input={"hello": "world"})
    span.end(output={"ok": True})
    trace.finish(output={"answer": "probe", "refused": False, "refusal_type": None})
    url = settings.LANGFUSE_TRACE_URL_TEMPLATE.replace("{trace_id}", trace.trace_id)
    _print("real-langfuse", {"configured": True, "trace_id": trace.trace_id, "url": url})
    assert trace.trace_id
