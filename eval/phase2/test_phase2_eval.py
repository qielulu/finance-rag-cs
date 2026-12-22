"""Offline tests for Phase 2 evaluation preparation.

These tests never import a live model client and never call MongoDB, Milvus,
Langfuse, or an OpenAI-compatible endpoint.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

import pytest


PHASE2_DIR = Path(__file__).resolve().parent
if str(PHASE2_DIR) not in sys.path:
    sys.path.insert(0, str(PHASE2_DIR))

import export_langfuse  # noqa: E402
import run_ragas  # noqa: E402
import validate_data  # noqa: E402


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
