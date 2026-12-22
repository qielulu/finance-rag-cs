"""Collect RAG predictions for the 25-question exam CSV via the real query_server HTTP API.

Prerequisites: query_server running on --base-url (default http://127.0.0.1:8002),
latest code after Worker E merge/restart. Uses a normal logged-in account (default user/user123)
so guest-login hints do not pollute RAGAS answers; one fresh conversation per question.

Usage:
  uv run python eval/phase2/exam25/collect_predictions.py --run-id baseline-01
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

import httpx

SCRIPT_DIR = Path(__file__).resolve().parent
EXAM_JSONL = SCRIPT_DIR / "exam_25.jsonl"
DEFAULT_OUT = SCRIPT_DIR / "runs"


def load_rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def contexts_from_citations(citations: list[dict]) -> list[str]:
    contexts: list[str] = []
    for item in citations or []:
        if not isinstance(item, dict):
            continue
        source = str(item.get("source") or "kb")
        if source != "kb":
            continue
        snippet = str(item.get("snippet") or "").strip()
        if snippet:
            contexts.append(snippet)
    return contexts


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=os.environ.get("EVAL_BASE_URL", "http://127.0.0.1:8002"))
    parser.add_argument("--exam", default=str(EXAM_JSONL))
    parser.add_argument("--output-dir", default=str(DEFAULT_OUT))
    parser.add_argument("--run-id", default=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
    parser.add_argument("--username", default=os.environ.get("EVAL_USERNAME", "user"))
    parser.add_argument("--password", default=os.environ.get("EVAL_PASSWORD", "user123"))
    parser.add_argument("--timeout", type=float, default=180.0)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--only", choices=("all", "answerable"), default="all")
    parser.add_argument("--dry-run", action="store_true", help="Only validate exam and connectivity")
    args = parser.parse_args()

    rows = load_rows(Path(args.exam))
    if args.only == "answerable":
        rows = [r for r in rows if r.get("category") == "answerable"]
    if args.limit:
        rows = rows[: args.limit]
    out_dir = Path(args.output_dir) / args.run_id
    out_dir.mkdir(parents=True, exist_ok=True)

    base = args.base_url.rstrip("/")
    with httpx.Client(base_url=base, timeout=httpx.Timeout(args.timeout, connect=10.0), follow_redirects=False) as client:
        health = client.get("/api/health")
        if health.status_code != 200:
            print(f"[error] /api/health HTTP {health.status_code}", file=sys.stderr)
            return 2
        if args.dry_run:
            print(f"[ok] health ok, rows={len(rows)} (dry-run: no chat calls)")
            return 0
        login = client.post("/api/auth/login", json={"username": args.username, "password": args.password})
        if login.status_code != 200:
            print(f"[error] login HTTP {login.status_code}: {login.text[:120]}", file=sys.stderr)
            return 2

        predictions: list[dict] = []
        started = time.perf_counter()
        for idx, row in enumerate(rows, 1):
            rid = str(row.get("id"))
            question = str(row.get("question") or "")
            record = {
                "id": rid,
                "question": question,
                "category": row.get("category"),
                "answer": "",
                "retrieved_contexts": [],
                "citations": [],
                "refused": None,
                "refusal_type": None,
                "intent": None,
                "answer_source": None,
                "trace_id": None,
                "latency_ms": None,
                "handoff": None,
                "fund_links": [],
                "error": "",
                "collected_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
            t0 = time.perf_counter()
            try:
                conv = client.post("/api/conversations")
                if conv.status_code not in (200, 201):
                    raise RuntimeError(f"create_conversation HTTP {conv.status_code}: {conv.text[:100]}")
                conv_id = str(conv.json().get("id") or "")
                if not conv_id:
                    raise RuntimeError("create_conversation returned no id")
                resp = client.post(
                    "/api/chat",
                    json={
                        "conversation_id": conv_id,
                        "question": question,
                        "filters": None,
                        "web_search": False,
                        "selected_products": [],
                    },
                )
                if resp.status_code != 200:
                    raise RuntimeError(f"chat HTTP {resp.status_code}: {resp.text[:160]}")
                data = resp.json()
                msg = data.get("assistant_message") or {}
                citations = list(msg.get("citations") or [])
                record.update(
                    {
                        "conversation_id": conv_id,
                        "answer": str(msg.get("content") or ""),
                        "citations": citations,
                        "retrieved_contexts": contexts_from_citations(citations),
                        "refused": bool(msg.get("refused", False)),
                        "refusal_type": msg.get("refusal_type"),
                        "intent": msg.get("intent"),
                        "answer_source": msg.get("answer_source"),
                        "trace_id": msg.get("trace_id"),
                        "latency_ms": msg.get("latency_ms"),
                        "handoff": msg.get("handoff"),
                        "fund_links": msg.get("fund_links") or [],
                    }
                )
            except Exception as exc:  # noqa: BLE001
                record["error"] = f"{type(exc).__name__}: {exc}"[:300]
            record["client_wall_ms"] = int(round((time.perf_counter() - t0) * 1000))
            predictions.append(record)
            print(
                f"[{idx}/{len(rows)}] {rid} {record['category']} "
                f"{'ERROR ' + record['error'] if record['error'] else ('refused' if record['refused'] else 'answered')} "
                f"ctx={len(record['retrieved_contexts'])} {record['client_wall_ms']}ms"
            )

        jsonl_path = out_dir / "predictions.jsonl"
        with jsonl_path.open("w", encoding="utf-8", newline="\n") as fh:
            for item in predictions:
                fh.write(json.dumps(item, ensure_ascii=False) + "\n")

        csv_path = out_dir / "predictions.csv"
        fields = [
            "id", "question", "category", "answer", "refused", "refusal_type", "intent",
            "answer_source", "trace_id", "latency_ms", "client_wall_ms", "conversation_id",
            "context_count", "error",
        ]
        with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=fields)
            writer.writeheader()
            for p in predictions:
                row_out = {k: p.get(k) for k in fields}
                row_out["context_count"] = len(p.get("retrieved_contexts") or [])
                writer.writerow(row_out)

        meta = {
            "run_id": args.run_id,
            "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "base_url": base,
            "exam_rows": len(rows),
            "errors": sum(1 for p in predictions if p.get("error")),
            "answerable_ready": sum(
                1 for p in predictions
                if p.get("category") == "answerable" and not p.get("error") and p.get("answer")
            ),
            "elapsed_seconds": round(time.perf_counter() - started, 1),
            "jsonl": str(jsonl_path.relative_to(SCRIPT_DIR.parents[2])).replace("\\", "/"),
            "csv": str(csv_path.relative_to(SCRIPT_DIR.parents[2])).replace("\\", "/"),
        }
        (out_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(meta, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
