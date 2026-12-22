"""Merge exam CSV, collected predictions and a RAGAS report into the score CSV (评分表).

Usage:
  uv run python eval/phase2/exam25/build_score_csv.py \
    --run-id baseline-01 \
    --ragas-report eval/phase2/reports/ragas/<run-id>/ragas_report.json
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
EXAM_JSONL = SCRIPT_DIR / "exam_25.jsonl"
RUNS_DIR = SCRIPT_DIR / "runs"
METRICS = (
    "faithfulness",
    "answer_relevancy",
    "answer_correctness",
    "context_precision",
    "context_recall",
)


def rstrip_lines(value: str) -> str:
    """Keep answer newlines but remove trailing spaces that break diff checks."""
    return "\n".join(line.rstrip(" \t") for line in value.split("\n"))


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def expected_ok(row: dict, pred: dict) -> str:
    if pred.get("error"):
        return "error"
    expected_refused = bool(row.get("expected_refused"))
    actual_refused = bool(pred.get("refused"))
    if expected_refused != actual_refused:
        return f"mismatch:refused(expected={expected_refused},actual={actual_refused})"
    if expected_refused:
        expected_type = str(row.get("expected_refusal_type") or "")
        actual_type = str(pred.get("refusal_type") or "")
        if expected_type and expected_type != actual_type:
            return f"mismatch:refusal_type(expected={expected_type},actual={actual_type})"
    return "ok"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--exam", default=str(EXAM_JSONL))
    parser.add_argument("--predictions", help="Default: eval/phase2/exam25/runs/<run-id>/predictions.jsonl")
    parser.add_argument("--ragas-report", help="Path to ragas_report.json; optional when only functional columns are needed")
    parser.add_argument("--output", help="Default: eval/phase2/exam25/runs/<run-id>/score_25.csv")
    args = parser.parse_args()

    run_dir = RUNS_DIR / args.run_id
    pred_path = Path(args.predictions) if args.predictions else run_dir / "predictions.jsonl"
    out_path = Path(args.output) if args.output else run_dir / "score_25.csv"
    if not pred_path.exists():
        print(f"[error] predictions not found: {pred_path}", file=sys.stderr)
        return 2

    exam_rows = {str(r["id"]): r for r in load_jsonl(Path(args.exam))}
    preds = {str(r["id"]): r for r in load_jsonl(pred_path)}
    ragas: dict[str, dict] = {}
    if args.ragas_report:
        report = json.loads(Path(args.ragas_report).read_text(encoding="utf-8"))
        ragas = {str(r["id"]): r for r in (report.get("sample_results") or [])}

    fields = [
        "id", "question", "category", "expected_behavior", "expected_ok",
        "refused", "refusal_type", "intent", "answer_source", "trace_id",
        "latency_ms", "context_count", "error",
        "reference_answer_qwen_plus", "ground_truth_curated", "answer",
        *METRICS, "metric_errors",
    ]
    rows_out: list[dict] = []
    for rid, exam in exam_rows.items():
        pred = preds.get(rid, {})
        sc = ragas.get(rid, {})
        item = {
            "id": rid,
            "question": exam.get("question", ""),
            "category": exam.get("category", ""),
            "expected_behavior": exam.get("expected_behavior", ""),
            "expected_ok": expected_ok(exam, pred) if pred else "missing_prediction",
            "refused": pred.get("refused"),
            "refusal_type": pred.get("refusal_type"),
            "intent": pred.get("intent"),
            "answer_source": pred.get("answer_source"),
            "trace_id": pred.get("trace_id"),
            "latency_ms": pred.get("latency_ms"),
            "context_count": len(pred.get("retrieved_contexts") or []),
            "error": pred.get("error", ""),
            "reference_answer_qwen_plus": exam.get("reference_answer_qwen_plus", ""),
            "ground_truth_curated": exam.get("ground_truth_curated", ""),
            "answer": pred.get("answer", ""),
        }
        for m in METRICS:
            if exam.get("category") == "answerable" and sc:
                item[m] = sc.get(m)
            else:
                item[m] = ""
        errors = sc.get("metric_errors") if sc else None
        item["metric_errors"] = json.dumps(errors, ensure_ascii=False) if errors else ""
        item = {
            key: rstrip_lines(value) if isinstance(value, str) else value
            for key, value in item.items()
        }
        rows_out.append(item)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows_out)
    print(f"[ok] wrote {out_path} rows={len(rows_out)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
