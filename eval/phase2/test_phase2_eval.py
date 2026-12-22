"""Offline tests for Phase 2 evaluation preparation.

These tests never import a live model client and never call MongoDB, Milvus,
Langfuse, or an OpenAI-compatible endpoint.
"""

from __future__ import annotations

import asyncio
import csv
import json
import sys
from collections import Counter
from pathlib import Path

import pytest


PHASE2_DIR = Path(__file__).resolve().parent
if str(PHASE2_DIR) not in sys.path:
    sys.path.insert(0, str(PHASE2_DIR))
RAGAS20_DIR = PHASE2_DIR / "ragas20"
if str(RAGAS20_DIR) not in sys.path:
    sys.path.insert(0, str(RAGAS20_DIR))

import build_context_v3  # noqa: E402
import build_score_rag20  # noqa: E402
import export_langfuse  # noqa: E402
import run_ragas  # noqa: E402
import validate_data  # noqa: E402
import validate_ragas20  # noqa: E402


def test_phase2_data_is_valid_and_has_locked_frozen_sources() -> None:
    result = validate_data.validate_all()
    assert result["ok"], result["errors"]
    assert result["counts"]["core"]["answerable"] == 27
    assert result["counts"]["core_splits"] == {"development": 25, "holdout": 15}
    assert result["counts"]["tool"] == {
        "weather": 9,
        "general": 4,
        "web_search": 5,
        "injection": 9,
        "multi_turn": 2,
        "identity_boundary": 4,
        "handoff": 2,
    }
    assert sum(result["counts"]["functional"].values()) == 36
    assert result["counts"]["included_corpus_documents"] == 19
    # Mutable smoke reports are acceptance outputs and deliberately excluded.
    assert result["counts"]["frozen_lock_files"] == 11


def test_new_core_ground_truth_uses_only_ingested_context_or_explicit_no_kb() -> None:
    core = validate_data.load_jsonl(PHASE2_DIR / "core_questions.jsonl")
    corpus = validate_data.load_json(Path(validate_data.REPO_ROOT) / "data/seed/manifest.json")
    excluded = {
        "易方达消费行业股票A-基金产品资料概要更新-20261130.pdf",
        "易方达沪深300ETF联接A-基金产品资料概要更新-20261130.pdf",
    }
    included = {item["file"] for item in corpus["items"]} - excluded

    for item in core:
        if item["category"] == "answerable":
            assert item["reference_context_status"] == "grounded_in_kb"
            assert item["reference_contexts"]
            assert {
                ref["source_document"] for ref in item["reference_contexts"]
            } <= included
        else:
            assert item["reference_contexts"] == []
            assert item["reference_context_status"].startswith("not_applicable_")

    holdout = [item for item in core if item["dataset_split"] == "holdout"]
    assert len(holdout) == 15
    assert all(item["source_frozen_id"] is None for item in holdout)


def test_ragas_dry_run_does_not_import_ragas_or_require_predictions(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert "ragas" not in sys.modules
    exit_code = run_ragas.main(["--dry-run"])
    assert exit_code == 0
    output = json.loads(capsys.readouterr().out)
    assert output["mode"] == "dry-run"
    assert output["executed"] is False
    assert output["external_calls_allowed"] is False
    assert "ragas" not in sys.modules


def test_ragas_prediction_precheck_classifies_missing_answer_and_context(
    tmp_path: Path,
) -> None:
    dataset = validate_data.load_jsonl(PHASE2_DIR / "core_questions.jsonl")
    predictions = tmp_path / "predictions.jsonl"
    rows = [
        {"id": "P2-Q001", "answer": "", "retrieved_contexts": ["context"]},
        {"id": "P2-Q002", "answer": "answer", "retrieved_contexts": []},
    ]
    predictions.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )
    samples, failures, summary = run_ragas.prepare_samples(dataset, predictions, limit=2)
    assert samples == []
    categories = Counter(
        category
        for failure in failures
        for category in failure.get("categories", [])
    )
    assert categories["empty_answer"] == 1
    assert categories["missing_contexts"] == 1
    assert summary["ready_rows"] == 0


def test_ragas_rejects_outputs_outside_phase2_reports(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="eval/phase2/reports/ragas"):
        run_ragas.resolve_output_dir(str(tmp_path / "outside"), "run-1")


def test_langfuse_fixture_is_synthetic_and_contains_no_cookie_or_real_identity() -> None:
    raw = (PHASE2_DIR / "fixtures" / "langfuse_export_fixture.json").read_text(
        encoding="utf-8"
    )
    fixture = json.loads(raw)
    assert fixture["synthetic_only"] is True
    lowered = raw.lower()
    assert "cookie" not in lowered
    assert "account_id" not in lowered
    assert "replace-with" not in lowered


def test_langfuse_sanitizer_redacts_io_comments_and_internal_identity() -> None:
    fixture_path = PHASE2_DIR / "fixtures" / "langfuse_export_fixture.json"
    records = export_langfuse.load_fixture(fixture_path, b"x" * 32)
    assert [record["status"] for record in records] == ["found", "found"]
    first = records[0]
    root = first["spans"][0]
    assert root["input"] == "[REDACTED]"
    assert root["output"] == "[REDACTED]"
    assert root["metadata"]["user_id"].startswith("hmac-sha256:")
    assert root["metadata"]["session_id"].startswith("hmac-sha256:")
    assert first["scores"][0]["comment"] == "[REDACTED]"
    assert first["usage"] == {
        "input": 200.0,
        "output": 50.0,
        "total": 250.0,
    }
    serialized = json.dumps(records, ensure_ascii=False)
    assert "synthetic input that must not be exported" not in serialized
    assert "fixture-user-001" not in serialized
    assert "fixture-session-001" not in serialized

    probe = {
        "intent": "product_qa",
        "user_id": "synthetic-user",
        "cookie": "synthetic-cookie-value",
        "authorization": "synthetic-header-value",
        "account_" + "id": "synthetic-internal-value",
    }
    cleaned, redacted = export_langfuse.sanitize_metadata(probe, b"y" * 32)
    assert cleaned["intent"] == "product_qa"
    assert cleaned["user_id"].startswith("hmac-sha256:")
    assert "cookie" not in cleaned
    assert "authorization" not in cleaned
    assert ("account_" + "id") not in cleaned
    assert {"authorization", "cookie", "account_" + "id"} <= set(redacted)

    location_cleaned, _ = export_langfuse.sanitize_metadata(
        {
            "weather_city": "synthetic-city",
            "slots": {"city": "synthetic-city", "fund_code": "110006"},
        },
        b"y" * 32,
    )
    assert location_cleaned["weather_city"].startswith("hmac-sha256:")
    assert location_cleaned["slots"]["city"].startswith("hmac-sha256:")
    assert location_cleaned["slots"]["fund_code"] == "110006"
    assert "synthetic-city" not in json.dumps(location_cleaned)


def test_langfuse_missing_trace_is_recorded_and_report_is_incomplete(
    tmp_path: Path,
) -> None:
    salt = b"z" * 32
    missing = export_langfuse.normalize_trace_record(
        "fixture-missing-trace", {"observations": [], "scores": []}, salt
    )
    report = export_langfuse.build_report([missing], "fixture")
    assert report["complete"] is False
    assert report["counts"]["missing"] == 1
    assert report["records"][0]["status"] == "missing"

    export_langfuse.write_outputs(tmp_path, report)
    markdown = (tmp_path / "langfuse_export_report.md").read_text(encoding="utf-8")
    assert "完整：`否`" in markdown
    assert "fixture-missing-trace" in markdown


def test_langfuse_pagination_reads_nested_meta_cursor() -> None:
    page, cursor = export_langfuse._page_items(
        {"data": [{"name": "span"}], "meta": {"cursor": "next-page-2"}}
    )
    assert page == [{"name": "span"}]
    assert cursor == "next-page-2"


def test_langfuse_network_read_requests_observation_metadata() -> None:
    calls: list[tuple[str, dict]] = []

    class Scores:
        @staticmethod
        def get_many(**kwargs):
            calls.append(("scores", kwargs))
            return {"data": []}

    class Observations:
        @staticmethod
        def get_many(**kwargs):
            calls.append(("observations", kwargs))
            return {"data": []}

    class API:
        scores = Scores()
        observations = Observations()

    class Client:
        api = API()

    export_langfuse.fetch_trace_with_client(Client(), "trace-online", b"a" * 32)
    observation_call = next(item for item in calls if item[0] == "observations")[1]
    score_call = next(item for item in calls if item[0] == "scores")[1]
    assert "metadata" in observation_call["fields"].split(",")
    assert "fields" not in score_call


def test_langfuse_default_dry_run_returns_zero_without_writing(
    capsys: pytest.CaptureFixture[str],
) -> None:
    exit_code = export_langfuse.main(["--dry-run"])
    assert exit_code == 0
    output = json.loads(capsys.readouterr().out)
    assert output["mode"] == "dry-run"
    assert output["executed"] is False
    assert output["external_calls_allowed"] is False


# ---------------------------------------------------------------------------
# Pure-RAG 20 exam validation (offline)
# ---------------------------------------------------------------------------


def test_ragas20_exam_validates_offline() -> None:
    result = validate_ragas20.validate_all()
    assert result["ok"], result["errors"]
    assert result["counts"]["records"] == 20
    assert result["counts"]["existing_rows"] == 14
    assert result["counts"]["new_rows"] == 6
    assert result["counts"]["holdout_ids_used"] == 0
    assert result["counts"]["allowlist_documents"] == 20


def test_ragas20_exam_explicit_boundaries() -> None:
    rows = validate_ragas20.load_jsonl(validate_ragas20.EXAM_JSONL)
    ids = {row["id"] for row in rows}
    assert ids == set(validate_ragas20.OLD_IDS + validate_ragas20.NEW_IDS)
    assert not ids & set(validate_ragas20.HOLDOUT_IDS)
    core = validate_ragas20.load_jsonl(validate_ragas20.CORE_QUESTIONS)
    holdout_questions = {
        row["question"] for row in core if row.get("dataset_split") == "holdout"
    }
    new_rows = [row for row in rows if row["id"] in validate_ragas20.NEW_IDS]
    assert all(row["question"] not in holdout_questions for row in new_rows)
    excluded = validate_ragas20.EXCLUDED_SUMMARY
    for row in rows:
        assert all(
            ctx["source_document"] != excluded for ctx in row["reference_contexts"]
        )
        assert row["ground_truth"] == row["reference_answer_qwen_plus"]
        assert row["ground_truth_curated"].strip()


# ---------------------------------------------------------------------------
# P0 judge integrity: hard timeout, finite retry, metric-level capture, no 0-fill
# ---------------------------------------------------------------------------


class _FakeResult:
    def __init__(self, value: float) -> None:
        self.value = value


def _no_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr(run_ragas, "_retry_backoff_sleep", _sleep)


def test_ragas_metric_retry_is_finite_and_records_attempt_types(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _no_sleep(monkeypatch)
    calls = {"n": 0}

    def factory():
        calls["n"] += 1

        async def _raise():
            raise ValueError("secret-like text must not leak")

        return _raise()

    value, info = asyncio.run(
        run_ragas._run_metric_with_retry(
            factory, max_attempts=3, timeout_seconds=1.0, backoff_seconds=0.0
        )
    )
    assert value is None
    assert calls["n"] == 3
    assert info["attempts"] == 3
    assert info["final_error_type"] == "ValueError"
    assert info["attempt_error_types"] == ["ValueError", "ValueError", "ValueError"]
    assert "secret-like" not in json.dumps(info)


def test_ragas_metric_retry_recovers_after_transient_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _no_sleep(monkeypatch)
    calls = {"n": 0}

    def factory():
        calls["n"] += 1

        async def _run():
            if calls["n"] == 1:
                raise RuntimeError("transient")
            return _FakeResult(0.75)

        return _run()

    value, info = asyncio.run(
        run_ragas._run_metric_with_retry(
            factory, max_attempts=3, timeout_seconds=1.0, backoff_seconds=0.0
        )
    )
    assert value == 0.75
    assert calls["n"] == 2
    assert info["attempts"] == 2
    assert info["attempt_error_types"] == ["RuntimeError"]
    assert info["final_error_type"] is None


def test_ragas_metric_hard_timeout_is_enforced(monkeypatch: pytest.MonkeyPatch) -> None:
    _no_sleep(monkeypatch)

    def factory():
        async def _slow():
            await asyncio.sleep(5.0)
            return _FakeResult(1.0)

        return _slow()

    value, info = asyncio.run(
        run_ragas._run_metric_with_retry(
            factory, max_attempts=2, timeout_seconds=0.01, backoff_seconds=0.0
        )
    )
    assert value is None
    assert info["attempts"] == 2
    assert info["final_error_type"] == "TimeoutError"
    assert info["attempt_error_types"] == ["TimeoutError", "TimeoutError"]


class _FakeMetric:
    def __init__(self, *, value: float | None = None, error: Exception | None = None) -> None:
        self.value = value
        self.error = error

    async def ascore(self, **kwargs):
        if self.error is not None:
            raise self.error
        return _FakeResult(self.value if self.value is not None else 0.0)


def test_ragas_score_one_isolates_metric_errors_and_never_zero_fills(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _no_sleep(monkeypatch)
    metrics = {
        "faithfulness": _FakeMetric(error=ValueError("bad output")),
        "answer_relevancy": _FakeMetric(value=0.9),
        "answer_correctness": _FakeMetric(value=0.6),
        "context_precision": _FakeMetric(value=0.5),
        "context_recall": _FakeMetric(value=0.4),
    }
    sample = {
        "id": "P2-Q001",
        "user_input": "q",
        "response": "a",
        "retrieved_contexts": ["ctx"],
        "reference": "ref",
        "reference_answer": "ref answer",
    }
    result = asyncio.run(
        run_ragas._score_one(
            sample,
            metrics,
            asyncio.Semaphore(1),
            max_attempts=2,
            timeout_seconds=1.0,
            backoff_seconds=0.0,
        )
    )
    assert result["id"] == "P2-Q001"
    assert result["faithfulness"] is None
    error = result["metric_errors"]["faithfulness"]
    assert error["error_type"] == "ValueError"
    assert error["attempts"] == 2
    assert error["attempt_error_types"] == ["ValueError", "ValueError"]
    assert "bad output" not in json.dumps(error)
    assert result["answer_relevancy"] == 0.9
    assert result["answer_correctness"] == 0.6
    assert result["context_precision"] == 0.5
    assert result["context_recall"] == 0.4
    assert result["metric_attempts"]["faithfulness"]["attempts"] == 2

    aggregate = run_ragas._aggregate([result])
    assert aggregate["faithfulness"]["observed"] == 0
    assert aggregate["faithfulness"]["missing"] == 1
    assert aggregate["faithfulness"]["mean"] is None
    classifications = run_ragas._classify_failures([result], [])
    assert classifications[0]["categories"][0] == "metric_error:faithfulness:ValueError"
    assert classifications[0]["metric_errors"]["faithfulness"]["attempts"] == 2


def test_ragas_cli_rejects_timeout_and_concurrency_limits() -> None:
    with pytest.raises(SystemExit):
        run_ragas.main(["--dry-run", "--judge-timeout-seconds", "121"])
    with pytest.raises(SystemExit):
        run_ragas.main(["--dry-run", "--judge-max-attempts", "4"])
    with pytest.raises(SystemExit):
        run_ragas.main(["--dry-run", "--max-concurrency", "3"])


def test_ragas_default_limits_are_p0_values() -> None:
    assert run_ragas.DEFAULT_JUDGE_TIMEOUT_SECONDS == 90.0
    assert 90.0 <= run_ragas.MAX_JUDGE_TIMEOUT_SECONDS <= 120.0
    assert run_ragas.DEFAULT_JUDGE_MAX_ATTEMPTS == 3
    assert run_ragas.MAX_CONCURRENCY_LIMIT == 2


def test_ragas_metric_request_semaphore_caps_inflight() -> None:
    state = {"active": 0, "max_active": 0}

    def factory():
        async def _run():
            state["active"] += 1
            state["max_active"] = max(state["max_active"], state["active"])
            await asyncio.sleep(0.01)
            state["active"] -= 1
            return _FakeResult(0.5)

        return _run()

    async def run_all():
        semaphore = asyncio.Semaphore(2)
        return await asyncio.gather(
            *[
                run_ragas._run_metric_with_retry(
                    factory,
                    max_attempts=1,
                    timeout_seconds=1.0,
                    backoff_seconds=0.0,
                    request_semaphore=semaphore,
                )
                for _ in range(6)
            ]
        )

    results = asyncio.run(run_all())
    assert all(value == 0.5 for value, _ in results)
    assert state["max_active"] <= 2


def test_score_rag20_keeps_missing_metrics_blank(tmp_path: Path) -> None:
    exam_rows = validate_ragas20.load_jsonl(validate_ragas20.EXAM_JSONL)
    predictions_path = tmp_path / "predictions.jsonl"
    with predictions_path.open("w", encoding="utf-8", newline="\n") as fh:
        for row in exam_rows:
            fh.write(
                json.dumps(
                    {
                        "id": row["id"],
                        "question": row["question"],
                        "category": "answerable",
                        "answer": f"answer {row['id']}",
                        "refused": False,
                        "refusal_type": None,
                        "intent": "product_qa",
                        "answer_source": "kb",
                        "trace_id": "trace-xxx",
                        "latency_ms": 1000,
                        "retrieved_contexts": ["ctx"],
                        "error": "",
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
    report_path = tmp_path / "ragas_report.json"
    report_path.write_text(
        json.dumps(
            {
                "run_id": "test-run",
                "sample_results": [
                    {
                        "id": "P2-Q001",
                        "faithfulness": 0.5,
                        "answer_relevancy": 0.6,
                        "answer_correctness": 0.7,
                        "context_precision": 0.8,
                        "context_recall": 0.9,
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    out_path = tmp_path / "score_rag20.csv"
    code = build_score_rag20.main(
        [
            "--run-id",
            "test-run",
            "--predictions",
            str(predictions_path),
            "--ragas-report",
            str(report_path),
            "--output",
            str(out_path),
        ]
    )
    assert code == 0
    with out_path.open("r", encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 20
    by_id = {row["id"]: row for row in rows}
    assert by_id["P2-Q001"]["faithfulness"] == "0.5"
    assert by_id["P2-Q002"]["faithfulness"] == ""
    assert by_id["P2-Q002"]["context_recall"] == ""
    assert by_id["P2-Q002"]["metric_errors"] == ""


# ---------------------------------------------------------------------------
# RAGAS20 v3 context scope (full cited chunks from Mongo chunks, offline mocks)
# ---------------------------------------------------------------------------


def _v3_source_row() -> dict:
    return {
        "id": "P2-Q001",
        "question": "q",
        "category": "answerable",
        "answer": "answer [1] [2]",
        "retrieved_contexts": ["snippet-one…", "snippet-two…"],
        "citations": [
            {
                "index": 1,
                "source": "kb",
                "chunk_id": "doc-a:0001",
                "doc_id": "doc-a",
                "filename": "a.pdf",
                "risk_level": "R2",
                "section_path": "s1",
                "snippet": "snippet-one…",
                "score": 0.9,
            },
            {
                "index": 2,
                "source": "kb",
                "chunk_id": "doc-b:0002",
                "doc_id": "doc-b",
                "filename": "b.pdf",
                "risk_level": "R3",
                "section_path": "s2",
                "snippet": "snippet-two…",
                "score": 0.8,
            },
        ],
        "refused": False,
        "refusal_type": None,
        "intent": "product_qa",
        "answer_source": "kb",
        "trace_id": "trace-abc",
        "latency_ms": 1234,
        "error": "",
    }


def _v3_chunk_docs() -> dict:
    full_one = "A" * 260 + " body-one"
    full_two = "B" * 420 + " body-two"
    return {
        "doc-a:0001": {
            "_id": "doc-a:0001",
            "doc_id": "doc-a",
            "text": full_one,
            "char_count": len(full_one),
            "section_path": "s1",
            "filename": "a.pdf",
            "risk_level": "R2",
            "chunk_index": 1,
        },
        "doc-b:0002": {
            "_id": "doc-b:0002",
            "doc_id": "doc-b",
            "text": full_two,
            "char_count": len(full_two),
            "section_path": "s2",
            "filename": "b.pdf",
            "risk_level": "R3",
            "chunk_index": 2,
        },
    }


def test_context_v3_uses_full_chunks_in_citation_order_and_keeps_snippets() -> None:
    row = _v3_source_row()
    docs = _v3_chunk_docs()
    built = build_context_v3.build_prediction_row(
        row, docs, source_label="mongo:test.chunks"
    )
    assert built["retrieved_context_scope"] == "cited_full_chunks_v3"
    # Full chunks replace the 200-char snippets, in citation order, same count.
    assert built["retrieved_contexts"] == [docs["doc-a:0001"]["text"], docs["doc-b:0002"]["text"]]
    assert len(built["retrieved_contexts"]) == len(row["citations"])
    assert all(len(ctx) > 200 for ctx in built["retrieved_contexts"])
    # Old snippet scope is preserved for comparison; answer/citations unchanged.
    assert built["retrieved_context_snippets"] == row["retrieved_contexts"]
    assert built["answer"] == row["answer"]
    assert built["citations"] == row["citations"]
    assert built["retrieved_context_meta"][0]["chunk_id"] == "doc-a:0001"
    assert built["retrieved_context_meta"][1]["chunk_id"] == "doc-b:0002"
    assert built["retrieved_context_meta"][0]["text_sha256"] == build_context_v3.sha256_text(
        docs["doc-a:0001"]["text"]
    )
    assert built["retrieved_context_meta"][0]["source"] == "mongo:test.chunks"
    # No metadata header is injected into context text (risk_level stays metadata only).
    assert not built["retrieved_contexts"][0].startswith(
        "[chunk metadata"
    )
    assert built["context_errors"] == []
    # Input row is not mutated.
    assert row["retrieved_contexts"] == ["snippet-one…", "snippet-two…"]


def test_context_v3_missing_chunk_is_recorded_and_never_snippet_fallback(
    tmp_path: Path,
) -> None:
    row = _v3_source_row()
    docs = _v3_chunk_docs()
    del docs["doc-b:0002"]
    built = build_context_v3.build_prediction_row(row, docs)
    assert built["retrieved_contexts"] == [docs["doc-a:0001"]["text"]]
    assert built["retrieved_context_snippets"] == row["retrieved_contexts"]
    assert len(built["context_errors"]) == 1
    error = built["context_errors"][0]
    assert error["chunk_id"] == "doc-b:0002"
    assert error["error"] == "chunk_not_found_in_mongo"
    # The snippet must not be silently promoted to a full-chunk context.
    assert "snippet-two…" not in built["retrieved_contexts"]

    # The CLI-level builder must refuse to write predictions on context errors.
    source_path = tmp_path / "v1" / "predictions.jsonl"
    source_path.parent.mkdir(parents=True)
    source_path.write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")
    before = source_path.read_bytes()
    out_dir = tmp_path / "v3"
    code, result = build_context_v3.run_build(
        source_path=source_path,
        output_dir=out_dir,
        chunk_loader=lambda ids: docs,
    )
    assert code == 2
    assert result["error"] == "context_errors"
    assert (out_dir / "context_errors.json").is_file()
    assert not (out_dir / "predictions.jsonl").exists()
    errors_payload = json.loads((out_dir / "context_errors.json").read_text(encoding="utf-8"))
    assert errors_payload["context_errors"][0]["chunk_id"] == "doc-b:0002"
    assert "snippet-two…" not in json.dumps(errors_payload, ensure_ascii=False)
    # v1 source predictions are untouched.
    assert source_path.read_bytes() == before


def test_context_v3_missing_chunk_id_is_error_not_fallback() -> None:
    row = _v3_source_row()
    del row["citations"][1]["chunk_id"]
    built = build_context_v3.build_prediction_row(row, _v3_chunk_docs())
    assert len(built["retrieved_contexts"]) == 1
    assert built["context_errors"] == [
        {
            "citation_position": 1,
            "citation_index": 2,
            "chunk_id": "",
            "error": "missing_chunk_id",
        }
    ]


def test_context_v3_run_build_writes_meta_and_does_not_modify_v1_source(
    tmp_path: Path,
) -> None:
    row = _v3_source_row()
    source_dir = tmp_path / "v1"
    source_dir.mkdir()
    source_path = source_dir / "predictions.jsonl"
    source_path.write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")
    (source_dir / "meta.json").write_text(
        json.dumps({"capture_commit": "abc123"}), encoding="utf-8"
    )
    before = source_path.read_bytes()
    out_dir = tmp_path / "v3"
    code, result = build_context_v3.run_build(
        source_path=source_path,
        output_dir=out_dir,
        chunk_loader=lambda ids: _v3_chunk_docs(),
        source_label="mongo:test.chunks",
        run_id="pure-rag20-v3",
        created_at="2026-12-22T00:00:00Z",
    )
    assert code == 0
    assert result["context_errors"] == 0
    assert source_path.read_bytes() == before
    meta = json.loads((out_dir / "meta.json").read_text(encoding="utf-8"))
    assert meta["context_scope"] == "cited_full_chunks_v3"
    assert meta["include_metadata_header"] is False
    assert meta["context_sources"]["type"] == "mongodb_read_only"
    assert meta["summary"]["contexts_total"] == 2
    assert meta["summary"]["snippet_lengths"]["max"] < meta["summary"]["full_chunk_lengths"]["max"]
    assert meta["summary"]["context_errors"] == 0
    assert meta["source_predictions"]["sha256"] == build_context_v3.sha256_canonical_lf(before)
    assert meta["capture_commit"] == "abc123"
    predictions = build_context_v3.load_jsonl(out_dir / "predictions.jsonl")
    assert len(predictions) == 1
    assert predictions[0]["retrieved_contexts"] == [
        _v3_chunk_docs()["doc-a:0001"]["text"],
        _v3_chunk_docs()["doc-b:0002"]["text"],
    ]
    # Re-running into a non-empty directory is refused (never overwrite).
    code2, result2 = build_context_v3.run_build(
        source_path=source_path,
        output_dir=out_dir,
        chunk_loader=lambda ids: _v3_chunk_docs(),
        run_id="pure-rag20-v3",
    )
    assert code2 == 2
    assert "not empty" in result2["error"]


def test_context_v3_artifacts_are_consistent_with_v1_predictions() -> None:
    v1_dir = RAGAS20_DIR / "runs" / "pure-rag20-v1"
    v3_dir = RAGAS20_DIR / "runs" / "pure-rag20-v3"
    v1_path = v1_dir / "predictions.jsonl"
    v3_path = v3_dir / "predictions.jsonl"
    if not v3_path.is_file():
        pytest.skip("pure-rag20-v3 artifacts not built yet")
    v1_rows = build_context_v3.load_jsonl(v1_path)
    v3_rows = build_context_v3.load_jsonl(v3_path)
    meta = json.loads((v3_dir / "meta.json").read_text(encoding="utf-8"))
    assert len(v1_rows) == 20 and len(v3_rows) == 20
    assert [r["id"] for r in v1_rows] == [r["id"] for r in v3_rows]
    assert meta["context_scope"] == "cited_full_chunks_v3"
    assert meta["source_predictions"]["sha256"] == build_context_v3.sha256_canonical_lf(
        v1_path.read_bytes()
    )
    assert meta["predictions_file"]["sha256"] == build_context_v3.sha256_canonical_lf(
        v3_path.read_bytes()
    )
    assert meta["summary"]["context_errors"] == 0
    by_id = {r["id"]: r for r in v3_rows}
    assert by_id["P2-Q013"]["retrieved_contexts"] == []
    assert by_id["P2-Q013"]["context_errors"] == []
    for row_v1, row_v3 in zip(v1_rows, v3_rows):
        assert row_v3["answer"] == row_v1["answer"]
        assert row_v3["citations"] == row_v1["citations"]
        assert row_v3["trace_id"] == row_v1["trace_id"]
        assert row_v3["latency_ms"] == row_v1["latency_ms"]
        assert row_v3["retrieved_context_scope"] == "cited_full_chunks_v3"
        assert row_v3["retrieved_context_snippets"] == row_v1["retrieved_contexts"]
        assert len(row_v3["retrieved_contexts"]) == len(row_v3["retrieved_context_meta"])
        for ctx, ctx_meta in zip(
            row_v3["retrieved_contexts"], row_v3["retrieved_context_meta"]
        ):
            assert ctx_meta["text_length"] == len(ctx)
            assert ctx_meta["text_sha256"] == build_context_v3.sha256_text(ctx)
            assert ctx_meta["source"].startswith("mongo:")
