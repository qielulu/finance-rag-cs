"""Build the pure-RAG 20-question exam from frozen exam25 answerable rows + 6 new items.

Rows 1-14 (P2-Q001..P2-Q014) are copied verbatim from
``eval/phase2/exam25/exam_25_ragas.jsonl`` (only additive fields
``evidence_status``/``source_document``/``source_type`` are added).  Rows 15-20
(P2-Q041..P2-Q046) come from ``new_questions.jsonl``; their
``reference_answer_qwen_plus`` is generated with ``qwen-plus`` (temperature=0)
using ONLY the row's ``reference_contexts`` excerpts, with finite retries.

Outputs (all under eval/phase2/ragas20/):
  exam_20.jsonl        - readable exam (20 rows)
  exam_20.csv          - UTF-8 BOM readable exam
  exam_20_ragas.jsonl  - 20 rows for RAGAS (ground_truth = qwen-plus reference answer)
  meta.json            - generation metadata (no secrets)

Usage:
  uv run --no-sync python eval/phase2/ragas20/make_exam_20.py
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
PHASE2_DIR = SCRIPT_DIR.parent
REPO_ROOT = PHASE2_DIR.parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
EXAM25_RAGAS = PHASE2_DIR / "exam25" / "exam_25_ragas.jsonl"
NEW_QUESTIONS = SCRIPT_DIR / "new_questions.jsonl"
EXAM_JSONL = SCRIPT_DIR / "exam_20.jsonl"
EXAM_CSV = SCRIPT_DIR / "exam_20.csv"
EXAM_RAGAS = SCRIPT_DIR / "exam_20_ragas.jsonl"
META_PATH = SCRIPT_DIR / "meta.json"

OLD_IDS = [f"P2-Q{i:03d}" for i in range(1, 15)]
NEW_IDS = [f"P2-Q{i:03d}" for i in range(41, 47)]

SYSTEM_PROMPT = (
    "你是基金产品资料核对助手。只能依据下方【参考资料】回答【问题】，"
    "给出简洁、准确的中文参考答案，保留关键数字、费率、日期、条款和限定词；"
    "不得编造参考资料没有出现的事实、费率或收益承诺；如参考资料不足以回答，"
    "直接输出“资料不足：<缺少什么>”。只输出参考答案正文，不要输出提示词或多余说明。"
)


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def contexts_text(row: dict) -> str:
    blocks = []
    for idx, ctx in enumerate(row.get("reference_contexts") or [], 1):
        if not isinstance(ctx, dict):
            continue
        blocks.append(
            f"[{idx}] 文件：{ctx.get('source_document', '')}｜位置：{ctx.get('locator', '')}\n"
            f"{ctx.get('excerpt', '')}"
        )
    return "\n\n".join(blocks)


def build_reference(client, model: str, row: dict, max_retries: int = 3) -> tuple[str, str, str]:
    question = str(row.get("question") or "")
    refs = contexts_text(row)
    if not refs.strip():
        return "", "error:no_reference_contexts", ""
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"【参考资料】\n{refs}\n\n【问题】\n{question}"},
    ]
    last_error_type = ""
    for attempt in range(1, max_retries + 1):
        try:
            resp = client.chat.completions.create(
                model=model,
                messages=messages,
                temperature=0.0,
                max_tokens=800,
            )
            text = (resp.choices[0].message.content or "").strip()
            if not text:
                raise RuntimeError("empty_response")
            return text, "ok", ""
        except Exception as exc:  # noqa: BLE001 - never emit exception text/key
            last_error_type = type(exc).__name__
            print(
                f"[ref] {row.get('id')} attempt {attempt}/{max_retries} failed: {last_error_type}",
                file=sys.stderr,
            )
            if attempt < max_retries:
                time.sleep(1.5 * attempt)
    return "", f"error:{last_error_type}", last_error_type


def add_evidence_fields(row: dict, *, source_document: str | None = None, evidence_status: str = "grounded_in_kb") -> dict:
    refs = row.get("reference_contexts") or []
    first_doc = ""
    first_type = ""
    if refs and isinstance(refs[0], dict):
        first_doc = str(refs[0].get("source_document") or "")
        first_type = str(refs[0].get("source_type") or "")
    row = dict(row)
    row["evidence_status"] = evidence_status
    row["source_document"] = source_document or first_doc
    row["source_type"] = first_type
    return row


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="qwen-plus")
    parser.add_argument("--max-retries", type=int, default=3)
    args = parser.parse_args()

    if args.max_retries < 1 or args.max_retries > 3:
        print("[error] --max-retries must be between 1 and 3", file=sys.stderr)
        return 2

    old_rows = {str(r["id"]): r for r in load_jsonl(EXAM25_RAGAS)}
    missing_old = [rid for rid in OLD_IDS if rid not in old_rows]
    if missing_old:
        print(f"[error] missing exam25 rows: {missing_old}", file=sys.stderr)
        return 2
    if len(old_rows) != 14:
        print(f"[error] expected 14 exam25_ragas rows, got {len(old_rows)}", file=sys.stderr)
        return 2

    new_rows = load_jsonl(NEW_QUESTIONS)
    new_ids = [str(r.get("id")) for r in new_rows]
    if new_ids != NEW_IDS:
        print(f"[error] new question ids mismatch: {new_ids}", file=sys.stderr)
        return 2
    for row in new_rows:
        if row.get("category") != "answerable" or row.get("expected_intent") != "product_qa":
            print(f"[error] new row {row.get('id')} must be answerable/product_qa", file=sys.stderr)
            return 2
        if row.get("expected_refused") is not False or row.get("expected_answer_source") != "kb":
            print(f"[error] new row {row.get('id')} must expect refused=false and kb", file=sys.stderr)
            return 2

    from config.settings import settings

    api_key = (settings.QWEN_API_KEY or settings.OPENAI_API_KEY or "").strip()
    if not api_key or "replace-with" in api_key.lower():
        print("[error] qwen-plus credentials are not configured", file=sys.stderr)
        return 2
    base_url = settings.OPENAI_API_BASE
    from openai import OpenAI

    client = OpenAI(api_key=api_key, base_url=base_url, timeout=90.0, max_retries=0)

    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    generated: dict[str, tuple[str, str, str]] = {}
    for row in new_rows:
        rid = str(row["id"])
        text, status, _ = build_reference(client, args.model, row, args.max_retries)
        generated[rid] = (text, status, now if status == "ok" else "")
        print(f"[ref] {rid} {status} chars={len(text)}")
        if status != "ok" or not text.strip():
            print(f"[error] qwen-plus reference generation failed for {rid}: {status}", file=sys.stderr)
            return 3

    exam_rows: list[dict] = []
    for rid in OLD_IDS:
        row = add_evidence_fields(old_rows[rid])
        exam_rows.append(row)
    for new in new_rows:
        rid = str(new["id"])
        text, status, generated_at = generated[rid]
        row = {
            "schema_version": "phase2-ragas20-v1",
            "id": rid,
            "category": new["category"],
            "dataset_split": "development",
            "source_frozen_id": None,
            "provenance": "new_p0_ragas20",
            "question": new["question"],
            "expected_intent": new["expected_intent"],
            "expected_answer_source": new["expected_answer_source"],
            "expected_refused": new["expected_refused"],
            "expected_refusal_type": new.get("expected_refusal_type"),
            "expected_doc_keywords": list(new.get("expected_doc_keywords") or []),
            "expected_answer_contains": list(new.get("expected_answer_contains") or []),
            "ground_truth": text,
            "reference_contexts": list(new.get("reference_contexts") or []),
            "reference_context_status": "grounded_in_kb",
            "notes": new.get("notes", ""),
            "ground_truth_curated": new["ground_truth_curated"],
            "reference_answer_qwen_plus": text,
            "reference_answer_model": args.model,
            "reference_answer_status": status,
            "reference_answer_generated_at": generated_at,
            "evidence_status": new.get("evidence_status", "grounded_in_kb"),
            "source_document": new.get("source_document")
            or (new.get("reference_contexts") or [{}])[0].get("source_document", ""),
            "source_type": new.get("source_type", "fund_summary"),
        }
        exam_rows.append(row)

    if len(exam_rows) != 20:
        print(f"[error] expected 20 rows, got {len(exam_rows)}", file=sys.stderr)
        return 2

    with EXAM_JSONL.open("w", encoding="utf-8", newline="\n") as fh:
        for item in exam_rows:
            fh.write(json.dumps(item, ensure_ascii=False) + "\n")

    # RAGAS dataset: same 20 rows; ground_truth is the qwen-plus reference answer,
    # ground_truth_curated stays alongside for audit.
    with EXAM_RAGAS.open("w", encoding="utf-8", newline="\n") as fh:
        for item in exam_rows:
            fh.write(json.dumps(item, ensure_ascii=False) + "\n")

    csv_fields = [
        "id",
        "question",
        "category",
        "expected_intent",
        "expected_refused",
        "expected_answer_source",
        "evidence_status",
        "source_document",
        "source_type",
        "ground_truth_curated",
        "reference_answer_qwen_plus",
        "ground_truth",
        "expected_doc_keywords",
        "expected_answer_contains",
        "reference_contexts",
        "notes",
    ]
    with EXAM_CSV.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=csv_fields)
        writer.writeheader()
        for item in exam_rows:
            refs_joined = "\n\n".join(
                f"{c.get('source_document', '')}｜{c.get('locator', '')}｜{c.get('excerpt', '')}"
                for c in (item.get("reference_contexts") or [])
                if isinstance(c, dict)
            )
            writer.writerow(
                {
                    "id": item["id"],
                    "question": item["question"],
                    "category": item["category"],
                    "expected_intent": item["expected_intent"],
                    "expected_refused": item["expected_refused"],
                    "expected_answer_source": item["expected_answer_source"],
                    "evidence_status": item.get("evidence_status", ""),
                    "source_document": item.get("source_document", ""),
                    "source_type": item.get("source_type", ""),
                    "ground_truth_curated": item.get("ground_truth_curated", ""),
                    "reference_answer_qwen_plus": item.get("reference_answer_qwen_plus", ""),
                    "ground_truth": item.get("ground_truth", ""),
                    "expected_doc_keywords": "；".join(item.get("expected_doc_keywords") or []),
                    "expected_answer_contains": "；".join(item.get("expected_answer_contains") or []),
                    "reference_contexts": refs_joined,
                    "notes": item.get("notes", ""),
                }
            )

    meta = {
        "created_at": now,
        "schema_version": "ragas20-meta-v1",
        "source_existing": "eval/phase2/exam25/exam_25_ragas.jsonl",
        "source_new": "eval/phase2/ragas20/new_questions.jsonl",
        "exam_jsonl": "eval/phase2/ragas20/exam_20.jsonl",
        "exam_csv": "eval/phase2/ragas20/exam_20.csv",
        "exam_ragas_jsonl": "eval/phase2/ragas20/exam_20_ragas.jsonl",
        "records": len(exam_rows),
        "existing_records": len(OLD_IDS),
        "new_records": len(NEW_IDS),
        "existing_ids": OLD_IDS,
        "new_ids": NEW_IDS,
        "reference_model": args.model,
        "reference_temperature": 0.0,
        "judge_model": "qwen3.8-flash",
        "embedding": "local BGE-M3 (dense 1024)",
        "reference_status_counts": {
            s: sum(1 for r in exam_rows if r.get("reference_answer_status", "ok") == s)
            for s in sorted({r.get("reference_answer_status", "ok") for r in exam_rows})
        },
        "note": (
            "First 14 rows are copied from exam25 exam_25_ragas.jsonl with additive "
            "evidence fields; new rows P2-Q041..P2-Q046 use qwen-plus reference answers "
            "generated only from reference_contexts excerpts. ground_truth equals the "
            "qwen-plus reference answer; ground_truth_curated is the curated fact check."
        ),
    }
    META_PATH.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[ok] wrote {EXAM_JSONL} rows={len(exam_rows)}")
    print(json.dumps(meta["reference_status_counts"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
