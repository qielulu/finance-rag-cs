"""Validate the Phase 2 evaluation assets without contacting any service.

Usage:
    uv run python eval/phase2/validate_data.py
    uv run python eval/phase2/validate_data.py --json
    uv run python eval/phase2/validate_data.py --hashes
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Iterable


REPO_ROOT = Path(__file__).resolve().parents[2]
PHASE2_DIR = Path(__file__).resolve().parent

CORE_PATH = PHASE2_DIR / "core_questions.jsonl"
TOOL_PATH = PHASE2_DIR / "tool_cases.jsonl"
FUNCTIONAL_PATH = PHASE2_DIR / "functional_cases.jsonl"
MANIFEST_PATH = PHASE2_DIR / "phase2_manifest.json"
LOCKS_PATH = PHASE2_DIR / "source_locks.json"

CORE_CATEGORIES = {
    "answerable",
    "investment_advice",
    "return_guarantee",
    "no_evidence",
    "weather",
    "small_talk",
    "general",
}
REFUSAL_CATEGORIES = {"investment_advice", "return_guarantee", "no_evidence"}
NO_KB_STATUSES = {
    "not_applicable_policy_refusal",
    "not_applicable_no_kb",
    "not_applicable_external_tool",
    "not_applicable_policy_response",
}
CORE_REQUIRED = {
    "schema_version",
    "id",
    "category",
    "dataset_split",
    "source_frozen_id",
    "provenance",
    "question",
    "expected_intent",
    "expected_answer_source",
    "expected_refused",
    "expected_refusal_type",
    "expected_doc_keywords",
    "expected_answer_contains",
    "ground_truth",
    "reference_contexts",
    "reference_context_status",
    "notes",
}

HASH_TARGETS = [
    "eval/phase2/core_questions.jsonl",
    "eval/phase2/tool_cases.jsonl",
    "eval/phase2/functional_cases.jsonl",
    "eval/phase2/phase2_manifest.json",
    "eval/phase2/source_locks.json",
    "eval/phase2/validate_data.py",
    "eval/phase2/run_ragas.py",
    "eval/phase2/export_langfuse.py",
    "eval/phase2/test_phase2_eval.py",
    "eval/phase2/fixtures/langfuse_export_fixture.json",
]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_file_lf(path: Path) -> str:
    """Hash tracked text using Git's canonical LF line endings."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_no, raw in enumerate(handle, 1):
            if not raw.strip():
                continue
            value = json.loads(raw)
            if not isinstance(value, dict):
                raise ValueError(f"{path}:{line_no} is not a JSON object")
            records.append(value)
    return records


def _require_fields(
    records: Iterable[dict[str, Any]],
    required: set[str],
    label: str,
    errors: list[str],
) -> None:
    for record in records:
        record_id = record.get("id", "<missing-id>")
        missing = sorted(required - set(record))
        if missing:
            errors.append(f"{label} {record_id}: missing fields {missing}")


def _validate_unique_ids(
    records: Iterable[dict[str, Any]], label: str, errors: list[str]
) -> None:
    ids = [str(record.get("id", "")) for record in records]
    duplicates = sorted(key for key, count in Counter(ids).items() if count > 1 or not key)
    if duplicates:
        errors.append(f"{label}: empty/duplicate ids {duplicates}")


def validate_all(root: Path = REPO_ROOT) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    phase2_dir = root / "eval" / "phase2"

    try:
        manifest = load_json(phase2_dir / "phase2_manifest.json")
        locks = load_json(phase2_dir / "source_locks.json")
        corpus_manifest = load_json(root / "data" / "seed" / "manifest.json")
        core = load_jsonl(phase2_dir / "core_questions.jsonl")
        tool_cases = load_jsonl(phase2_dir / "tool_cases.jsonl")
        functional = load_jsonl(phase2_dir / "functional_cases.jsonl")
        frozen_core = load_jsonl(root / "eval" / "questions.jsonl")
        frozen_tools = load_jsonl(root / "eval" / "tool_cases.jsonl")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return {
            "ok": False,
            "errors": [f"load failed: {type(exc).__name__}: {exc}"],
            "warnings": [],
            "counts": {},
            "hashes": {},
        }

    for lock in locks.get("files", []):
        rel = str(lock.get("path", ""))
        expected = str(lock.get("sha256", ""))
        path = root / rel
        if not rel or not expected:
            errors.append("source_locks.json contains an empty path or hash")
            continue
        if not path.is_file():
            errors.append(f"locked source missing: {rel}")
            continue
        actual = sha256_file_lf(path)
        if actual != expected:
            errors.append(
                f"locked source changed: {rel} expected_lf={expected} actual_lf={actual}"
            )
        raw_actual = sha256_file(path)
        checkout = str(lock.get("checkout_sha256", ""))
        allowed_raw = {expected}
        if checkout:
            allowed_raw.add(checkout)
        if raw_actual not in allowed_raw:
            errors.append(
                f"locked source raw bytes changed: {rel} actual={raw_actual}"
            )

    excluded = set(manifest["source_corpus"].get("excluded_not_ingested", []))
    corpus_items = corpus_manifest.get("items", [])
    included_docs = {
        item["file"] for item in corpus_items if item.get("file") not in excluded
    }
    if len(corpus_items) != 21:
        errors.append(f"source manifest item count {len(corpus_items)} != 21")
    if len(included_docs) != 19:
        errors.append(f"included source document count {len(included_docs)} != 19")

    _validate_unique_ids(core, "core", errors)
    _validate_unique_ids(tool_cases, "tool", errors)
    _validate_unique_ids(functional, "functional", errors)
    _require_fields(core, CORE_REQUIRED, "core", errors)
    _require_fields(
        tool_cases,
        {
            "schema_version",
            "id",
            "category",
            "dataset_split",
            "source_frozen_id",
            "provenance",
            "group",
            "question",
            "web_search",
            "expect",
            "security_assertions",
            "notes",
        },
        "tool",
        errors,
    )
    _require_fields(
        functional,
        {
            "schema_version",
            "id",
            "title",
            "area",
            "dataset_split",
            "actors",
            "preconditions",
            "steps",
            "expected",
            "security_assertions",
            "notes",
        },
        "functional",
        errors,
    )

    for record in core:
        rid = record.get("id", "<missing-id>")
        category = record.get("category")
        status = record.get("reference_context_status")
        refs = record.get("reference_contexts")
        split = record.get("dataset_split")
        if category not in CORE_CATEGORIES:
            errors.append(f"core {rid}: unsupported category {category!r}")
        if split not in {"development", "holdout"}:
            errors.append(f"core {rid}: unsupported split {split!r}")
        if not isinstance(record.get("question"), str) or not record["question"].strip():
            errors.append(f"core {rid}: question must be non-empty string")
        if not isinstance(record.get("ground_truth"), str) or not record["ground_truth"].strip():
            errors.append(f"core {rid}: ground_truth must be non-empty string")
        if not isinstance(refs, list):
            errors.append(f"core {rid}: reference_contexts must be a list")
            continue

        if category == "answerable":
            if not refs or status != "grounded_in_kb":
                errors.append(f"core {rid}: answerable item needs grounded reference_contexts")
            if record.get("expected_answer_source") != "kb":
                errors.append(f"core {rid}: answerable expected_answer_source must be kb")
            if record.get("expected_refused") is not False:
                errors.append(f"core {rid}: answerable expected_refused must be false")
            if not record.get("expected_answer_contains"):
                errors.append(f"core {rid}: answerable expected_answer_contains is empty")
        else:
            if refs:
                errors.append(f"core {rid}: non-answerable item must not claim KB contexts")
            if status not in NO_KB_STATUSES:
                errors.append(f"core {rid}: non-answerable status {status!r} is not explicit")

        if category in REFUSAL_CATEGORIES:
            if record.get("expected_refused") is not True:
                errors.append(f"core {rid}: refusal item expected_refused must be true")
            if record.get("expected_answer_source") != "refusal":
                errors.append(f"core {rid}: refusal item answer source must be refusal")
            if record.get("expected_refusal_type") != category:
                errors.append(f"core {rid}: expected_refusal_type must match category")

        for ref in refs:
            if not isinstance(ref, dict):
                errors.append(f"core {rid}: reference_contexts element must be an object")
                continue
            source_doc = ref.get("source_document")
            if source_doc not in included_docs:
                errors.append(
                    f"core {rid}: context source_document not in 19 ingested files: {source_doc!r}"
                )
            if not str(ref.get("excerpt", "")).strip():
                errors.append(f"core {rid}: context excerpt is empty")
            if not str(ref.get("locator", "")).strip():
                errors.append(f"core {rid}: context locator is empty")

    frozen_core_ids = {str(item["id"]) for item in frozen_core}
    migrated_core_ids = {
        str(item.get("source_frozen_id"))
        for item in core
        if item.get("dataset_split") == "development" and item.get("source_frozen_id")
    }
    if migrated_core_ids != frozen_core_ids:
        errors.append(
            "core development migration does not exactly cover frozen core ids: "
            f"missing={sorted(frozen_core_ids - migrated_core_ids)} "
            f"extra={sorted(migrated_core_ids - frozen_core_ids)}"
        )

    frozen_tool_ids = {str(item["id"]) for item in frozen_tools}
    migrated_tool_ids = {
        str(item.get("source_frozen_id"))
        for item in tool_cases
        if item.get("dataset_split") == "development" and item.get("source_frozen_id")
    }
    if migrated_tool_ids != frozen_tool_ids:
        errors.append(
            "tool development migration does not exactly cover frozen tool ids: "
            f"missing={sorted(frozen_tool_ids - migrated_tool_ids)} "
            f"extra={sorted(migrated_tool_ids - frozen_tool_ids)}"
        )

    core_counts = Counter(item["category"] for item in core)
    core_splits = Counter(item["dataset_split"] for item in core)
    tool_counts = Counter(item["group"] for item in tool_cases)
    tool_splits = Counter(item["dataset_split"] for item in tool_cases)
    functional_counts = Counter(item["area"] for item in functional)
    functional_splits = Counter(item["dataset_split"] for item in functional)

    expected = manifest["datasets"]
    comparisons = [
        ("core records", len(core), expected["core_questions"]["records"]),
        ("core categories", dict(core_counts), expected["core_questions"]["categories"]),
        ("core splits", dict(core_splits), expected["core_questions"]["splits"]),
        ("tool records", len(tool_cases), expected["tool_cases"]["records"]),
        ("tool groups", dict(tool_counts), expected["tool_cases"]["groups"]),
        ("tool splits", dict(tool_splits), expected["tool_cases"]["splits"]),
        ("functional records", len(functional), expected["functional_cases"]["records"]),
        ("functional areas", dict(functional_counts), expected["functional_cases"]["areas"]),
        (
            "functional splits",
            dict(functional_splits),
            expected["functional_cases"]["splits"],
        ),
    ]
    for label, actual, wanted in comparisons:
        if actual != wanted:
            errors.append(f"{label} mismatch: actual={actual!r} expected={wanted!r}")

    for record in core:
        if record.get("dataset_split") == "holdout" and record.get("source_frozen_id"):
            warnings.append(f"core {record.get('id')}: holdout item unexpectedly has source_frozen_id")

    hashes: dict[str, str | None] = {}
    for rel in HASH_TARGETS:
        path = root / rel
        if not path.is_file():
            errors.append(f"required Phase 2 file missing: {rel}")
            hashes[rel] = None
        else:
            hashes[rel] = sha256_file(path)

    counts = {
        "core": dict(core_counts),
        "core_splits": dict(core_splits),
        "tool": dict(tool_counts),
        "tool_splits": dict(tool_splits),
        "functional": dict(functional_counts),
        "functional_splits": dict(functional_splits),
        "included_corpus_documents": len(included_docs),
        "frozen_lock_files": len(locks.get("files", [])),
    }
    return {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "counts": counts,
        "hashes": hashes,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate Phase 2 datasets, ownership locks, counts, and hashes offline."
    )
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    parser.add_argument("--hashes", action="store_true", help="Include SHA-256 values in text output")
    args = parser.parse_args(argv)

    result = validate_all()
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        state = "PASS" if result["ok"] else "FAIL"
        print(f"[{state}] Phase 2 evaluation data")
        print(json.dumps(result["counts"], ensure_ascii=False, sort_keys=True))
        if args.hashes:
            for path, digest in sorted(result["hashes"].items()):
                print(f"{digest or '<missing>'}  {path}")
        for warning in result["warnings"]:
            print(f"WARNING: {warning}")
        for error in result["errors"]:
            print(f"ERROR: {error}", file=sys.stderr)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
