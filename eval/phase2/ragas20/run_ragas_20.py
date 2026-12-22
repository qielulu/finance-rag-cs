"""Run the phase2 RAGAS runner against the pure-RAG 20-question exam.

Reuses eval/phase2/run_ragas.py (same metrics, judge model, local BGE-M3
serial-lock adapter, hard timeout / finite retry / metric-level error capture),
only pointing its canonical dataset path at exam_20_ragas.jsonl.

Example:
  uv run --no-sync python eval/phase2/ragas20/run_ragas_20.py --run \
    --predictions eval/phase2/ragas20/runs/pure-rag20-v1/predictions.jsonl \
    --run-id pure-rag20-v1 --evaluator-model qwen3.8-flash --allow-incomplete
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PHASE2_DIR = HERE.parent
if str(PHASE2_DIR) not in sys.path:
    sys.path.insert(0, str(PHASE2_DIR))

import run_ragas as rr  # noqa: E402

rr.DATA_PATH = HERE / "exam_20_ragas.jsonl"


def _arguments_with_exam_dataset(argv: list[str]) -> list[str]:
    if any(arg == "--dataset" or arg.startswith("--dataset=") for arg in argv):
        return argv
    return ["--dataset", str(rr.DATA_PATH), *argv]


if __name__ == "__main__":
    raise SystemExit(rr.main(_arguments_with_exam_dataset(sys.argv[1:])))
