"""Offline validator for the pure-RAG 20-question exam (eval/phase2/ragas20).

Checks:
  - 20 rows, 20 unique IDs, all answerable / product_qa / refused=false / kb
  - required fields present and non-empty
  - rows P2-Q001..P2-Q014 identical to exam25 on all shared fields
  - rows P2-Q041..P2-Q046 exist; no P2-Q026..P2-Q040 IDs; new questions do not
    equal any holdout question text
  - every reference_contexts.source_document is in the 20-doc allowlist and is
    not the non-ingested 沪深300ETF联接 summary
  - every context has non-empty locator/excerpt; ground_truth equals
    reference_answer_qwen_plus; ground_truth_curated and expected_doc_keywords
    are non-empty
  - no refusal/weather/general/small_talk rows are mixed in
  - exam_20_ragas.jsonl and exam_20.csv mirror the 20 rows

Usage:
  uv run --no-sync python eval/phase2/ragas20/validate_ragas20.py
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
PHASE2_DIR = SCRIPT_DIR.parent
REPO_ROOT = PHASE2_DIR.parents[1]

EXAM_JSONL = SCRIPT_DIR / "exam_20.jsonl"
EXAM_RAGAS = SCRIPT_DIR / "exam_20_ragas.jsonl"
EXAM_CSV = SCRIPT_DIR / "exam_20.csv"
MANIFEST = SCRIPT_DIR / "manifest.json"
EXAM25_RAGAS = PHASE2_DIR / "exam25" / "exam_25_ragas.jsonl"
EXAM25_JSONL = PHASE2_DIR / "exam25" / "exam_25.jsonl"
CORE_QUESTIONS = PHASE2_DIR / "core_questions.jsonl"
SEED_MANIFEST = REPO_ROOT / "data" / "seed" / "manifest.json"

OLD_IDS = [f"P2-Q{i:03d}" for i in range(1, 15)]
NEW_IDS = [f"P2-Q{i:03d}" for i in range(41, 47)]
HOLDOUT_IDS = [f"P2-Q{i:03d}" for i in range(26, 41)]
EXCLUDED_SUMMARY = "易方达沪深300ETF联接A-基金产品资料概要更新-20261130.pdf"

REQUIRED_FIELDS = [
    "id",
    "question",
    "category",
    "expected_intent",
    "expected_refused",
    "expected_answer_source",
    "ground_truth_curated",
    "reference_contexts",
    "reference_answer_qwen_plus",
    "ground_truth",
    "expected_doc_keywords",
    "evidence_status",
    "source_document",
    "notes",
]


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def load_allowlist() -> tuple[set[str], list[str]]:
    errors: list[str] = []
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    docs = manifest.get("documents", [])
    allow = {str(d.get("file")) for d in docs if d.get("file")}
    if len(allow) != 20:
        errors.append(f"manifest allowlist must contain 20 documents, got {len(allow)}")
    if EXCLUDED_SUMMARY in allow:
        errors.append("manifest allowlist must not contain 沪深300联接 summary")
    for d in docs:
        path = REPO_ROOT / "data" / "seed" / str(d.get("file", ""))
        if not path.is_file():
            errors.append(f"manifest document missing from seed dir: {d.get('file')}")
            continue
        # Hash tracked text in canonical LF form so the check is stable across
        # Git worktrees/checkouts with different CRLF checkout bytes; binary
        # PDFs are hashed as raw bytes.
        data = path.read_bytes()
        if path.suffix.lower() in {".md", ".txt", ".json", ".jsonl", ".csv"}:
            data = data.replace(b"\r\n", b"\n")
        actual = hashlib.sha256(data).hexdigest()
        if actual != d.get("sha256"):
            errors.append(f"manifest sha256 mismatch for {d.get('file')}")
    return allow, errors


def _joined_contexts(row: dict[str, Any]) -> str:
    return "\n\n".join(
        f"{c.get('source_document', '')}｜{c.get('locator', '')}｜{c.get('excerpt', '')}"
        for c in (row.get("reference_contexts") or [])
        if isinstance(c, dict)
    )


def validate_all() -> dict[str, Any]:
    errors: list[str] = []
    if not EXAM_JSONL.is_file():
        return {"ok": False, "errors": ["exam_20.jsonl missing"], "counts": {}}
    rows = load_jsonl(EXAM_JSONL)
    allow, allow_errors = load_allowlist()
    errors.extend(allow_errors)

    if len(rows) != 20:
        errors.append(f"expected 20 rows, got {len(rows)}")
    ids = [str(r.get("id")) for r in rows]
    dupes = sorted(k for k, v in Counter(ids).items() if v > 1 or not k)
    if dupes:
        errors.append(f"empty/duplicate ids: {dupes}")
    if set(ids) != set(OLD_IDS + NEW_IDS):
        errors.append(
            f"id set mismatch: missing={sorted(set(OLD_IDS + NEW_IDS) - set(ids))} "
            f"extra={sorted(set(ids) - set(OLD_IDS + NEW_IDS))}"
        )
    for hid in HOLDOUT_IDS:
        if hid in ids:
            errors.append(f"holdout id used: {hid}")

    holdout_questions = {
        str(r.get("question"))
        for r in load_jsonl(CORE_QUESTIONS)
        if r.get("dataset_split") == "holdout"
    }
    old_exam25_ragas = {str(r["id"]): r for r in load_jsonl(EXAM25_RAGAS)}
    old_exam25_jsonl = {str(r["id"]): r for r in load_jsonl(EXAM25_JSONL)}

    for row in rows:
        rid = str(row.get("id"))
        missing = [f for f in REQUIRED_FIELDS if f not in row]
        if missing:
            errors.append(f"{rid}: missing fields {missing}")
        if row.get("category") != "answerable":
            errors.append(f"{rid}: category must be answerable")
        if row.get("expected_intent") != "product_qa":
            errors.append(f"{rid}: expected_intent must be product_qa")
        if row.get("expected_refused") is not False:
            errors.append(f"{rid}: expected_refused must be false")
        if row.get("expected_answer_source") != "kb":
            errors.append(f"{rid}: expected_answer_source must be kb")
        if row.get("evidence_status") != "grounded_in_kb":
            errors.append(f"{rid}: evidence_status must be grounded_in_kb")
        if not str(row.get("question") or "").strip():
            errors.append(f"{rid}: question empty")
        if not str(row.get("notes") or "").strip():
            errors.append(f"{rid}: notes empty")
        curated = str(row.get("ground_truth_curated") or "").strip()
        ref_answer = str(row.get("reference_answer_qwen_plus") or "").strip()
        ground_truth = str(row.get("ground_truth") or "").strip()
        if not curated:
            errors.append(f"{rid}: ground_truth_curated empty")
        if not ref_answer:
            errors.append(f"{rid}: reference_answer_qwen_plus empty")
        if not ground_truth:
            errors.append(f"{rid}: ground_truth empty")
        if ground_truth != ref_answer:
            errors.append(f"{rid}: ground_truth must equal reference_answer_qwen_plus")
        kws = row.get("expected_doc_keywords")
        if not isinstance(kws, list) or not [k for k in kws if str(k).strip()]:
            errors.append(f"{rid}: expected_doc_keywords must be a non-empty list")
        source_doc = str(row.get("source_document") or "")
        if source_doc not in allow:
            errors.append(f"{rid}: source_document not in 20-doc allowlist: {source_doc!r}")
        refs = row.get("reference_contexts")
        if not isinstance(refs, list) or not refs:
            errors.append(f"{rid}: reference_contexts must be a non-empty list")
            continue
        for idx, ctx in enumerate(refs):
            if not isinstance(ctx, dict):
                errors.append(f"{rid}: reference_contexts[{idx}] must be an object")
                continue
            doc = str(ctx.get("source_document") or "")
            if doc not in allow:
                errors.append(f"{rid}: context source_document not allowed: {doc!r}")
            if doc == EXCLUDED_SUMMARY:
                errors.append(f"{rid}: context cites non-ingested 沪深300联接 summary")
            if not str(ctx.get("locator") or "").strip():
                errors.append(f"{rid}: context[{idx}] locator empty")
            if not str(ctx.get("excerpt") or "").strip():
                errors.append(f"{rid}: context[{idx}] excerpt empty")

        if rid in OLD_IDS:
            source_row = old_exam25_ragas.get(rid)
            if source_row is None:
                errors.append(f"{rid}: missing in exam_25_ragas.jsonl")
            else:
                for key, value in source_row.items():
                    if key in ("evidence_status", "source_document", "source_type"):
                        continue
                    if row.get(key) != value:
                        errors.append(f"{rid}: field {key} differs from exam_25_ragas.jsonl")
            legacy = old_exam25_jsonl.get(rid)
            if legacy is not None:
                for key in (
                    "question",
                    "category",
                    "expected_intent",
                    "expected_refused",
                    "expected_answer_source",
                    "ground_truth_curated",
                    "reference_answer_qwen_plus",
                    "notes",
                    "source_frozen_id",
                    "reference_answer_model",
                ):
                    if row.get(key) != legacy.get(key):
                        errors.append(f"{rid}: field {key} differs from exam_25.jsonl")
                if _joined_contexts(row) != str(legacy.get("reference_contexts") or ""):
                    errors.append(f"{rid}: reference_contexts differ from exam_25.jsonl")
                if "；".join(row.get("expected_doc_keywords") or []) != str(
                    legacy.get("expected_doc_keywords") or ""
                ):
                    errors.append(f"{rid}: expected_doc_keywords differ from exam_25.jsonl")
        elif rid in NEW_IDS:
            if str(row.get("question")) in holdout_questions:
                errors.append(f"{rid}: question text equals a holdout question")
        else:
            errors.append(f"{rid}: unexpected id")

    for nid in NEW_IDS:
        if nid not in ids:
            errors.append(f"missing new id {nid}")

    if EXAM_RAGAS.is_file():
        ragas_rows = load_jsonl(EXAM_RAGAS)
        if len(ragas_rows) != 20 or [str(r.get("id")) for r in ragas_rows] != ids:
            errors.append("exam_20_ragas.jsonl must mirror the 20 exam rows")
        elif ragas_rows != rows:
            errors.append("exam_20_ragas.jsonl content differs from exam_20.jsonl")
    else:
        errors.append("exam_20_ragas.jsonl missing")

    if EXAM_CSV.is_file():
        with EXAM_CSV.open("r", encoding="utf-8-sig", newline="") as fh:
            csv_rows = list(csv.DictReader(fh))
        if len(csv_rows) != 20:
            errors.append(f"exam_20.csv must have 20 rows, got {len(csv_rows)}")
        elif [str(r.get("id")) for r in csv_rows] != ids:
            errors.append("exam_20.csv ids differ from exam_20.jsonl")
        elif any(not str(r.get("reference_answer_qwen_plus") or "").strip() for r in csv_rows):
            errors.append("exam_20.csv has empty reference_answer_qwen_plus")
    else:
        errors.append("exam_20.csv missing")

    counts = {
        "records": len(rows),
        "unique_ids": len(set(ids)),
        "existing_rows": sum(1 for i in ids if i in OLD_IDS),
        "new_rows": sum(1 for i in ids if i in NEW_IDS),
        "allowlist_documents": len(allow),
        "holdout_ids_used": sum(1 for i in ids if i in HOLDOUT_IDS),
    }
    return {"ok": not errors, "errors": errors, "counts": counts}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    result = validate_all()
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        state = "PASS" if result["ok"] else "FAIL"
        print(f"[{state}] pure RAG20 exam")
        print(json.dumps(result["counts"], ensure_ascii=False, sort_keys=True))
        for error in result["errors"]:
            print(f"ERROR: {error}", file=sys.stderr)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
