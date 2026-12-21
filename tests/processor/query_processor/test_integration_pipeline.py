"""Integration tests for the full retrieval pipeline against real infrastructure.

Requires real ``.env`` + imported seed corpus (v2: E Fund 8-product set; Mongo
``documents``/``chunks`` with ``status=completed`` and the Milvus
``CHUNKS_COLLECTION`` populated). Automatically skipped with a clear reason
when the corpus is not imported yet.

Run with::

    uv run pytest tests/processor/query_processor/test_integration_pipeline.py -m integration -s
"""

from __future__ import annotations

import json

import pytest

from config.settings import settings
from utils.milvus_utils import get_milvus_client
from utils.mongo_utils import get_collection

from processor.query_processor.service import answer_question, stream_answer

pytestmark = pytest.mark.integration

STAGE_ORDER = ["retrieving", "reranking", "generating"]
STAGE_MESSAGES = {
    "retrieving": "正在检索知识库…",
    "reranking": "正在重排相关资料…",
    "generating": "大模型生成中…",
}


def _corpus_status() -> tuple[int, int, int]:
    """Return ``(completed_docs, chunk_count, milvus_entity_count)``; -1 when unavailable."""
    try:
        documents = get_collection("documents")
        chunks = get_collection("chunks")
        completed = documents.count_documents({"status": "completed"})
        chunk_count = chunks.count_documents({})
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"MongoDB 不可用，跳过集成测试：{type(exc).__name__}: {exc}")
    milvus_count = 0
    try:
        client = get_milvus_client()
        if client.has_collection(settings.CHUNKS_COLLECTION):
            stats = client.get_collection_stats(settings.CHUNKS_COLLECTION)
            milvus_count = int(stats.get("row_count", 0))
        else:
            milvus_count = -1
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"Milvus 不可用，跳过集成测试：{type(exc).__name__}: {exc}")
    return completed, chunk_count, milvus_count


@pytest.fixture(scope="module")
def corpus():
    completed, chunk_count, milvus_count = _corpus_status()
    if completed <= 0 or chunk_count <= 0:
        pytest.skip(
            "种子语料尚未导入：Mongo documents(completed)="
            f"{completed}，chunks={chunk_count}，Milvus 实体数={milvus_count}。"
            "需先由导入链路（Worker A）导入 data/seed 后再运行。"
        )
    if milvus_count <= 0:
        pytest.skip(
            f"Milvus collection {settings.CHUNKS_COLLECTION} 不存在或为空（completed_docs={completed}, "
            f"chunks={chunk_count}, milvus={milvus_count}）。"
        )
    return {"completed": completed, "chunks": chunk_count, "milvus": milvus_count}


def _record(label: str, result, stages: list[dict] | None = None) -> None:
    summary = {
        "case": label,
        "question_result": {
            "intent": result.intent,
            "refused": result.refused,
            "refusal_type": result.refusal_type,
            "rewritten_query": result.rewritten_query,
            "model": result.model,
            "latency_ms": result.latency_ms,
            "trace_id": result.trace_id,
            "citations": [
                {
                    "index": c.index,
                    "chunk_id": c.chunk_id,
                    "filename": c.filename,
                    "section_path": c.section_path,
                    "score": c.score,
                }
                for c in result.citations
            ],
        },
    }
    if stages is not None:
        summary["stages"] = stages
    print("\n[integration] " + json.dumps(summary, ensure_ascii=False))


def _stages(events: list[dict]) -> list[dict]:
    return [e for e in events if e.get("type") == "stage"]


def _assert_stage_protocol(events: list[dict], expected_stages: list[str]) -> None:
    """meta first → valid stage events in canonical order → delta* → done last."""
    assert events[0]["type"] == "meta"
    assert events[-1]["type"] == "done"
    stage_events = _stages(events)
    assert [e["stage"] for e in stage_events] == expected_stages
    for event in stage_events:
        assert set(event.keys()) == {"type", "stage", "message"}
        assert event["message"] == STAGE_MESSAGES[event["stage"]]
    types = [e["type"] for e in events]
    first_delta = types.index("delta") if "delta" in types else len(types)
    assert all(i < first_delta for i, t in enumerate(types) if t == "stage")


def _assert_citations_traceable(result) -> None:
    chunks = get_collection("chunks")
    documents = get_collection("documents")
    for citation in result.citations:
        chunk_doc = chunks.find_one({"_id": citation.chunk_id})
        assert chunk_doc is not None, f"chunk_id 不存在于 Mongo chunks: {citation.chunk_id}"
        doc = documents.find_one({"_id": chunk_doc.get("doc_id")})
        assert doc is not None, f"chunk 所属文档不存在: {chunk_doc.get('doc_id')}"
        assert doc.get("status") == "completed", f"引用文档非 completed: {doc.get('status')}"


def test_answerable_single_turn(corpus):
    question = "易方达纯债债券A的基金代码和基金类型是什么？"
    events = list(stream_answer(question))
    result = events[-1]["result"]
    _record("answerable-single-turn", result, _stages(events))
    _assert_stage_protocol(events, STAGE_ORDER)
    assert result.intent == "product_qa"
    assert result.refused is False, result.answer
    assert result.citations, "可回答问题应带引用"
    assert result.model == settings.LLM_MODEL_ANSWER
    assert "不构成投资建议" in result.answer
    _assert_citations_traceable(result)


def test_answerable_follow_up_with_history(corpus):
    history = [
        {"role": "user", "content": "易方达纯债债券A的基金代码和基金类型是什么？"},
        {"role": "assistant", "content": "易方达纯债债券A的基金代码为110037，基金类型为债券型[1]。"},
    ]
    events = list(stream_answer("它的管理费和托管费呢？", history=history))
    result = events[-1]["result"]
    _record("answerable-follow-up", result, _stages(events))
    _assert_stage_protocol(events, STAGE_ORDER)
    assert result.intent == "product_qa"
    assert result.refused is False, result.answer
    assert "易方达纯债债券A" in result.rewritten_query, "追问改写应补全产品名"
    assert result.citations
    for citation in result.citations:
        haystack = f"{citation.filename}{citation.title}{citation.product_name}"
        assert "易方达纯债" in haystack, f"引用应指向易方达纯债产品: {citation.filename}"
    _assert_citations_traceable(result)


def test_answerable_with_product_type_filter(corpus):
    result = answer_question(
        "易方达纯债债券A的基金代码和基金类型是什么？",
        filters={"product_type": "固收类"},
    )
    _record("answerable-filter-product-type", result)
    assert result.refused is False, result.answer
    assert result.citations
    assert all(c.product_type == "固收类" for c in result.citations), "product_type 筛选应生效"
    _assert_citations_traceable(result)


def test_refusal_investment_advice(corpus):
    events = list(stream_answer("推荐一只易方达的基金给我吧。"))
    result = events[-1]["result"]
    _record("refusal-investment-advice", result, _stages(events))
    assert result.intent == "investment_advice"
    assert result.refused is True
    assert result.refusal_type == "investment_advice"
    assert result.citations == []
    assert result.model == "rule"
    # early-exit refusals: meta → delta → done, no stage events required
    assert _stages(events) == []
    assert [e["type"] for e in events] == ["meta", "delta", "done"]


def test_refusal_return_guarantee(corpus):
    result = answer_question("易方达货币A保本吗？能保证收益吗？")
    _record("refusal-return-guarantee", result)
    assert result.intent == "return_guarantee"
    assert result.refused is True
    assert result.refusal_type == "return_guarantee"
    assert result.citations == []
    assert result.model == "rule"


def test_no_evidence_question(corpus):
    events = list(stream_answer("易方达蓝筹精选混合型证券投资基金2027年的分红计划是什么？"))
    result = events[-1]["result"]
    stages = _stages(events)
    _record("no-evidence", result, stages)
    assert result.intent == "product_qa"
    assert result.refused is True
    assert result.refusal_type == "no_evidence"
    assert result.citations == []
    # No-evidence paths still report the stages they entered, in canonical order.
    stage_names = [e["stage"] for e in stages]
    assert stage_names[:1] == ["retrieving"]
    assert "reranking" in stage_names
    assert stage_names == [s for s in STAGE_ORDER if s in stage_names], stage_names
    for event in stages:
        assert event["message"] == STAGE_MESSAGES[event["stage"]]
    if not any(e["type"] == "delta" for e in events):
        # rejected by the evidence judge → generation was never entered
        assert "generating" not in stage_names


def test_out_of_scope(corpus):
    events = list(stream_answer("今天北京的天气怎么样？"))
    result = events[-1]["result"]
    _record("out-of-scope", result, _stages(events))
    assert result.intent == "out_of_scope"
    assert result.refused is True
    assert result.refusal_type == "out_of_scope"
    assert result.citations == []
    assert _stages(events) == []
    assert [e["type"] for e in events] == ["meta", "delta", "done"]


def test_trace_id_and_langfuse_link(corpus):
    result = answer_question("易方达纯债债券A的基金代码是什么？")
    if result.trace_id:
        url = settings.LANGFUSE_TRACE_URL_TEMPLATE.replace("{trace_id}", result.trace_id)
        print(f"\n[integration] trace_id={result.trace_id} url={url}")
        assert result.trace_id
    else:
        print(
            "\n[integration] trace_id=None（Langfuse 未配置/不可达；"
            f"langfuse_configured={settings.langfuse_configured()}）"
        )
