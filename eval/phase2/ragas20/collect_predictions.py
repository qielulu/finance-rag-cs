"""Thin wrapper around exam25/collect_predictions.py for the pure-RAG 20-question exam.

Defaults to the ragas20 exam file and run directory without changing the old
exam25 script's defaults or behavior.  Collects 20 real predictions from
http://localhost:8002 (user account, one conversation per question,
web_search=false, selected_products=[]).

Usage:
  uv run --no-sync python eval/phase2/ragas20/collect_predictions.py --run-id pure-rag20-v1
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
PHASE2_DIR = SCRIPT_DIR.parent
REPO_ROOT = PHASE2_DIR.parents[1]
EXAM_JSONL = SCRIPT_DIR / "exam_20.jsonl"
RUNS_DIR = SCRIPT_DIR / "runs"
DEFAULT_RUN_ID = "pure-rag20-v1"


def main(argv: list[str] | None = None) -> int:
    user_argv = list(sys.argv[1:] if argv is None else argv)
    # Explicit user arguments win over wrapper defaults: append a default only
    # when the option is not already present.
    merged: list[str] = []
    defaults = {
        "--exam": str(EXAM_JSONL),
        "--output-dir": str(RUNS_DIR),
        "--base-url": "http://localhost:8002",
        "--run-id": DEFAULT_RUN_ID,
    }
    skip_next = False
    present: set[str] = set()
    for idx, arg in enumerate(user_argv):
        if skip_next:
            skip_next = False
            continue
        if arg in defaults:
            present.add(arg)
            skip_next = idx + 1 < len(user_argv)
        elif arg.startswith("--") and "=" in arg:
            present.add(arg.split("=", 1)[0])
    merged.extend(user_argv)
    for flag, value in defaults.items():
        if flag not in present:
            merged.extend([flag, value])

    exam25_dir = PHASE2_DIR / "exam25"
    if str(exam25_dir) not in sys.path:
        sys.path.insert(0, str(exam25_dir))
    import collect_predictions as exam25_collect  # noqa: E402

    old_argv = sys.argv
    sys.argv = ["collect_predictions.py", *merged]
    try:
        code = exam25_collect.main()
    finally:
        sys.argv = old_argv

    if code == 0:
        run_id = DEFAULT_RUN_ID
        for idx, arg in enumerate(merged):
            if arg == "--run-id" and idx + 1 < len(merged):
                run_id = merged[idx + 1]
            elif arg.startswith("--run-id="):
                run_id = arg.split("=", 1)[1]
        out_dir = Path(RUNS_DIR) / run_id
        meta_path = out_dir / "meta.json"
        if meta_path.is_file():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            try:
                commit = subprocess.check_output(
                    ["git", "rev-parse", "HEAD"], cwd=str(REPO_ROOT), text=True
                ).strip()
            except Exception:  # noqa: BLE001
                commit = ""
            meta["capture_commit"] = commit
            meta["exam"] = "eval/phase2/ragas20/exam_20.jsonl"
            meta["web_search"] = False
            meta["selected_products"] = []
            meta_path.write_text(
                json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
    return code


if __name__ == "__main__":
    raise SystemExit(main())
