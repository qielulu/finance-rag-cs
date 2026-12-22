"""Run the Phase 2 RAGAS runner against the 25-question exam (exam_25_ragas.jsonl).

Reuses eval/phase2/run_ragas.py unchanged (same metrics, judge model and local BGE-M3 adapter),
only pointing its canonical dataset path at the 25-question exam derived from the development split.

Example:
  uv run python eval/phase2/exam25/run_ragas_25.py --run \
    --predictions eval/phase2/exam25/runs/<run-id>/predictions.jsonl \
    --run-id <run-id> --evaluator-model qwen3.8-flash
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PHASE2_DIR = HERE.parent
if str(PHASE2_DIR) not in sys.path:
    sys.path.insert(0, str(PHASE2_DIR))

import run_ragas as rr  # noqa: E402

rr.DATA_PATH = HERE / "exam_25_ragas.jsonl"


if __name__ == "__main__":
    raise SystemExit(rr.main(sys.argv[1:]))
