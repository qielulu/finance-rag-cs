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


def _arguments_with_exam_dataset(argv: list[str]) -> list[str]:
    """Bind the wrapper's dataset explicitly.

    ``run_ragas.main`` captures its ``--dataset`` default when the function is
    defined, so changing ``rr.DATA_PATH`` after import does not change that
    argparse default.  Passing it explicitly keeps the argument count check in
    the reused runner and guarantees that this wrapper evaluates the committed
    25-question exam subset.
    """

    if any(arg == "--dataset" or arg.startswith("--dataset=") for arg in argv):
        return argv
    return ["--dataset", str(rr.DATA_PATH), *argv]


if __name__ == "__main__":
    raise SystemExit(rr.main(_arguments_with_exam_dataset(sys.argv[1:])))
