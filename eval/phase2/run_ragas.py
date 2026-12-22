"""Offline-validated RAGAS runner for the Phase 2 answerable evaluation set.

The default mode is a dry run: it validates data and predictions, imports no
RAGAS evaluator, loads no API key, and makes no network/model calls. External
evaluation happens only when ``--run`` is supplied explicitly.

Example (future, after user approval):
    uv run python eval/phase2/run_ragas.py --run \
        --predictions eval/phase2/reports/predictions.jsonl \
        --run-id approved-20261222-01
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import os
import sys
import threading
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from validate_data import load_jsonl, sha256_file, validate_all  # noqa: E402


DATA_PATH = SCRIPT_DIR / "core_questions.jsonl"
REPORT_ROOT = SCRIPT_DIR / "reports" / "ragas"
METRICS = (
    "faithfulness",
    "answer_relevancy",
    "answer_correctness",
    "context_precision",
    "context_recall",
)
SUGGESTED_THRESHOLDS = {
    "faithfulness": 0.85,
    "answer_relevancy": 0.80,
    "answer_correctness": 0.75,
    "context_precision": 0.70,
    "context_recall": 0.80,
}
# P0 judge integrity limits: hard per-request timeout (90-120s), finite retries
# per metric, and a concurrency cap that is never raised to save time.
DEFAULT_JUDGE_TIMEOUT_SECONDS = 90.0
MAX_JUDGE_TIMEOUT_SECONDS = 120.0
DEFAULT_JUDGE_MAX_ATTEMPTS = 3
MAX_JUDGE_MAX_ATTEMPTS = 3
DEFAULT_JUDGE_RETRY_BACKOFF_SECONDS = 1.5
MAX_CONCURRENCY_LIMIT = 2


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _is_under(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def resolve_output_dir(
    output_dir: str | None, run_id: str, *, overwrite: bool = False
) -> Path:
    if not run_id or any(char not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-" for char in run_id):
        raise ValueError("run-id may contain only letters, digits, dot, underscore, and hyphen")
    candidate = (
        Path(output_dir).expanduser().resolve()
        if output_dir
        else (REPORT_ROOT / run_id).resolve()
    )
    if not _is_under(candidate, REPORT_ROOT):
        raise ValueError("RAGAS output must stay under eval/phase2/reports/ragas")
    if candidate == REPORT_ROOT.resolve():
        raise ValueError("RAGAS output must be a run-specific child directory")
    if candidate.exists() and any(candidate.iterdir()) and not overwrite:
        raise FileExistsError(f"output directory is not empty: {candidate}")
    return candidate


def _reference_text(item: dict[str, Any]) -> str:
    parts = []
    for ref in item.get("reference_contexts", []):
        if isinstance(ref, dict):
            excerpt = str(ref.get("excerpt", "")).strip()
            if excerpt:
                parts.append(excerpt)
    return "\n".join(parts)


def _prediction_contexts(row: dict[str, Any]) -> list[str]:
    raw = row.get("retrieved_contexts")
    if raw is None:
        raw = row.get("contexts")
    if raw is None:
        raw = row.get("citations")
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, list):
        return []

    texts: list[str] = []
    for value in raw:
        if isinstance(value, str):
            text = value
        elif isinstance(value, dict):
            text = (
                value.get("snippet")
                or value.get("text")
                or value.get("content")
                or ""
            )
        else:
            text = ""
        text = str(text).strip()
        if text:
            texts.append(text)
    return texts


def prepare_samples(
    dataset: list[dict[str, Any]],
    predictions_path: Path,
    *,
    limit: int | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    eligible = [
        item
        for item in dataset
        if item.get("category") == "answerable"
        and str(item.get("ground_truth", "")).strip()
        and _reference_text(item)
    ]
    if limit is not None:
        eligible = eligible[:limit]

    rows = load_jsonl(predictions_path)
    by_id: dict[str, dict[str, Any]] = {}
    duplicate_ids: list[str] = []
    for row in rows:
        row_id = str(row.get("id", ""))
        if not row_id:
            continue
        if row_id in by_id:
            duplicate_ids.append(row_id)
        by_id[row_id] = row

    samples: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    if duplicate_ids:
        failures.append(
            {
                "id": None,
                "stage": "precheck",
                "categories": ["duplicate_prediction_id"],
                "count": len(set(duplicate_ids)),
            }
        )

    for item in eligible:
        item_id = str(item["id"])
        prediction = by_id.get(item_id)
        if prediction is None:
            failures.append(
                {
                    "id": item_id,
                    "stage": "precheck",
                    "categories": ["missing_prediction"],
                }
            )
            continue
        answer = str(prediction.get("answer", "")).strip()
        contexts = _prediction_contexts(prediction)
        categories: list[str] = []
        if not answer:
            categories.append("empty_answer")
        if not contexts:
            categories.append("missing_contexts")
        if categories:
            failures.append(
                {"id": item_id, "stage": "precheck", "categories": categories}
            )
            continue
        samples.append(
            {
                "id": item_id,
                "user_input": item["question"],
                "response": answer,
                "retrieved_contexts": contexts,
                "reference": _reference_text(item),
                "reference_answer": item["ground_truth"],
            }
        )

    eligible_ids = {str(item["id"]) for item in eligible}
    unexpected = sorted(set(by_id) - eligible_ids)
    summary = {
        "prediction_rows": len(rows),
        "unique_prediction_ids": len(by_id),
        "eligible_dataset_rows": len(eligible),
        "ready_rows": len(samples),
        "precheck_failures": len(failures),
        "ignored_prediction_ids_outside_eligible_set": len(unexpected),
    }
    return samples, failures, summary


def _metric_value(result: Any) -> float:
    value = getattr(result, "value", result)
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("non-finite metric result")
    return number


async def _retry_backoff_sleep(seconds: float) -> None:
    if seconds > 0:
        await asyncio.sleep(seconds)


async def _run_metric_with_retry(
    call_factory,
    *,
    max_attempts: int,
    timeout_seconds: float,
    backoff_seconds: float,
    request_semaphore: asyncio.Semaphore | None = None,
) -> tuple[float | None, dict[str, Any]]:
    """Run one metric request with a hard timeout and finite retries.

    ``call_factory`` must return a fresh coroutine for each attempt.  Only the
    exception type name (never its message/headers/URLs) is recorded.  The
    optional ``request_semaphore`` caps the total number of in-flight judge
    metric requests at ``max_concurrency`` (<= 2) across all samples.
    """
    attempt_error_types: list[str] = []
    final_error_type: str | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            if request_semaphore is None:
                raw = await asyncio.wait_for(call_factory(), timeout=timeout_seconds)
            else:
                async with request_semaphore:
                    raw = await asyncio.wait_for(
                        call_factory(), timeout=timeout_seconds
                    )
            value = round(_metric_value(raw), 6)
            return value, {
                "attempts": attempt,
                "attempt_error_types": list(attempt_error_types),
                "final_error_type": None,
            }
        except asyncio.TimeoutError:
            final_error_type = "TimeoutError"
        except Exception as exc:  # noqa: BLE001 - never leak exception text
            final_error_type = type(exc).__name__
        attempt_error_types.append(final_error_type)
        if attempt < max_attempts:
            await _retry_backoff_sleep(backoff_seconds * attempt)
    return None, {
        "attempts": max_attempts,
        "attempt_error_types": list(attempt_error_types),
        "final_error_type": final_error_type,
    }


def _local_embedding_adapter():
    """Build a RAGAS embedding adapter over the existing local BGE-M3 utility."""
    from ragas.embeddings.base import BaseRagasEmbedding

    from utils.embedding_utils import embed_documents, embed_query

    # RAGAS evaluates multiple metrics concurrently while this adapter shares
    # one global BGE-M3 model.  Concurrent first-use/inference calls can raise
    # RuntimeError in the local embedding backend, so serialize only the local
    # embedding calls; LLM judging remains governed by max_concurrency.
    embedding_lock = threading.Lock()

    class LocalBGEM3Embedding(BaseRagasEmbedding):
        def embed_text(self, text: str, **kwargs: Any) -> list[float]:
            with embedding_lock:
                return embed_query(text)[0]

        async def aembed_text(self, text: str, **kwargs: Any) -> list[float]:
            return await asyncio.to_thread(self.embed_text, text)

        def embed_texts(
            self, texts: list[str], **kwargs: Any
        ) -> list[list[float]]:
            with embedding_lock:
                return embed_documents(texts)["dense"]

        async def aembed_texts(
            self, texts: list[str], **kwargs: Any
        ) -> list[list[float]]:
            return await asyncio.to_thread(self.embed_texts, texts)

    return LocalBGEM3Embedding()


def _external_embedding_adapter(model: str, client: Any):
    from ragas.embeddings.base import embedding_factory

    return embedding_factory("openai", model=model, client=client)


def _build_ragas_components(
    evaluator_model: str,
    embedding_model: str | None,
    *,
    judge_timeout_seconds: float = 90.0,
):
    # Imports intentionally occur only inside explicit --run.
    from openai import AsyncOpenAI, OpenAI
    from ragas.llms import llm_factory
    from ragas.metrics.collections import (
        AnswerCorrectness,
        AnswerRelevancy,
        ContextPrecisionWithReference,
        ContextRecall,
        Faithfulness,
    )

    from config.settings import settings

    api_key = (
        os.environ.get("RAGAS_API_KEY", "").strip()
        or settings.QWEN_API_KEY
        or settings.OPENAI_API_KEY
    )
    if not api_key or "replace-with" in api_key.lower():
        raise RuntimeError("RAGAS model credentials are not configured")
    # AsyncOpenAI lets asyncio.wait_for cancel the in-flight HTTP request on a
    # hard timeout; SDK-internal retries are disabled so retries are finite and
    # recorded by this runner only.
    async_client = AsyncOpenAI(
        api_key=api_key,
        base_url=settings.OPENAI_API_BASE,
        timeout=judge_timeout_seconds,
        max_retries=0,
    )
    evaluator_llm = llm_factory(evaluator_model, provider="openai", client=async_client)
    if embedding_model:
        sync_client = OpenAI(
            api_key=api_key,
            base_url=settings.OPENAI_API_BASE,
            timeout=judge_timeout_seconds,
            max_retries=0,
        )
        embeddings = _external_embedding_adapter(embedding_model, sync_client)
    else:
        embeddings = _local_embedding_adapter()
    metrics = {
        "faithfulness": Faithfulness(llm=evaluator_llm),
        "answer_relevancy": AnswerRelevancy(
            llm=evaluator_llm, embeddings=embeddings
        ),
        "answer_correctness": AnswerCorrectness(
            llm=evaluator_llm, embeddings=embeddings
        ),
        "context_precision": ContextPrecisionWithReference(llm=evaluator_llm),
        "context_recall": ContextRecall(llm=evaluator_llm),
    }
    return metrics, embeddings


async def _score_one(
    sample: dict[str, Any],
    metrics: dict[str, Any],
    semaphore: asyncio.Semaphore,
    *,
    max_attempts: int = DEFAULT_JUDGE_MAX_ATTEMPTS,
    timeout_seconds: float = DEFAULT_JUDGE_TIMEOUT_SECONDS,
    backoff_seconds: float = DEFAULT_JUDGE_RETRY_BACKOFF_SECONDS,
    request_semaphore: asyncio.Semaphore | None = None,
) -> dict[str, Any]:
    async with semaphore:
        results: dict[str, Any] = {"id": sample["id"]}
        metric_errors: dict[str, dict[str, Any]] = {}
        metric_attempts: dict[str, dict[str, Any]] = {}
        factories = {
            "faithfulness": lambda: metrics["faithfulness"].ascore(
                user_input=sample["user_input"],
                response=sample["response"],
                retrieved_contexts=sample["retrieved_contexts"],
            ),
            "answer_relevancy": lambda: metrics["answer_relevancy"].ascore(
                user_input=sample["user_input"],
                response=sample["response"],
            ),
            "answer_correctness": lambda: metrics["answer_correctness"].ascore(
                user_input=sample["user_input"],
                response=sample["response"],
                reference=sample["reference_answer"],
            ),
            "context_precision": lambda: metrics["context_precision"].ascore(
                user_input=sample["user_input"],
                reference=sample["reference"],
                retrieved_contexts=sample["retrieved_contexts"],
            ),
            "context_recall": lambda: metrics["context_recall"].ascore(
                user_input=sample["user_input"],
                retrieved_contexts=sample["retrieved_contexts"],
                reference=sample["reference"],
            ),
        }

        async def _run_named(name: str):
            value, info = await _run_metric_with_retry(
                factories[name],
                max_attempts=max_attempts,
                timeout_seconds=timeout_seconds,
                backoff_seconds=backoff_seconds,
                request_semaphore=request_semaphore,
            )
            return name, value, info

        settled = await asyncio.gather(*[_run_named(name) for name in METRICS])
        for name, value, info in settled:
            metric_attempts[name] = {
                "attempts": info["attempts"],
                "attempt_error_types": info["attempt_error_types"],
            }
            if info["final_error_type"] is not None:
                results[name] = None
                metric_errors[name] = {
                    "error_type": info["final_error_type"],
                    "attempts": info["attempts"],
                    "attempt_error_types": info["attempt_error_types"],
                    "timeout_seconds": timeout_seconds,
                }
            else:
                results[name] = value
        results["metric_attempts"] = metric_attempts
        if metric_errors:
            results["metric_errors"] = metric_errors
        return results


def _aggregate(sample_results: list[dict[str, Any]]) -> dict[str, Any]:
    summary: dict[str, Any] = {}
    for metric in METRICS:
        values = [
            float(row[metric])
            for row in sample_results
            if isinstance(row.get(metric), (int, float))
        ]
        summary[metric] = {
            "mean": round(sum(values) / len(values), 6) if values else None,
            "min": min(values) if values else None,
            "max": max(values) if values else None,
            "observed": len(values),
            "missing": len(sample_results) - len(values),
            "suggested_threshold_pending_review": SUGGESTED_THRESHOLDS[metric],
        }
    return summary


def _metric_error_type(error_value: Any) -> str:
    if isinstance(error_value, dict):
        return str(error_value.get("error_type") or error_value.get("type") or "unknown")
    return str(error_value)


def _classify_failures(
    sample_results: list[dict[str, Any]], precheck_failures: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    classified: list[dict[str, Any]] = list(precheck_failures)
    for row in sample_results:
        categories: list[str] = []
        for name, error_value in sorted(row.get("metric_errors", {}).items()):
            categories.append(
                f"metric_error:{name}:{_metric_error_type(error_value)}"
            )
        for metric in METRICS:
            value = row.get(metric)
            if isinstance(value, (int, float)) and value < SUGGESTED_THRESHOLDS[metric]:
                categories.append(f"below_suggested_threshold:{metric}")
        if categories:
            entry: dict[str, Any] = {
                "id": row["id"],
                "stage": "ragas",
                "categories": categories,
            }
            if row.get("metric_errors"):
                entry["metric_errors"] = row["metric_errors"]
            classified.append(entry)
    return classified


def _render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# Phase 2 RAGAS 评估报告",
        "",
        f"- 状态：`{report['status']}`",
        f"- 执行时间：`{report['executed_at']}`",
        f"- 数据 SHA-256：`{report['dataset_sha256']}`",
        f"- 预测 SHA-256：`{report['predictions_sha256']}`",
        f"- 评估模型：`{report['evaluator_model']}`",
        f"- 嵌入：`{report['embedding_backend']}`",
        f"- eligible / ready：`{report['summary']['eligible_dataset_rows']}` / "
        f"`{report['summary']['ready_rows']}`",
        "",
        "## 指标",
        "",
        "| 指标 | 均值 | 最小 | 最大 | 观测数 | 缺失数 | 建议门槛（未冻结） |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for metric in METRICS:
        item = report["metrics"][metric]
        mean = "—" if item["mean"] is None else f"{item['mean']:.4f}"
        minimum = "—" if item["min"] is None else f"{item['min']:.4f}"
        maximum = "—" if item["max"] is None else f"{item['max']:.4f}"
        lines.append(
            f"| {metric} | {mean} | {minimum} | {maximum} | "
            f"{item['observed']} | {item['missing']} | "
            f"{item['suggested_threshold_pending_review']:.2f} |"
        )
    limits = report.get("limits", {})
    lines.extend(
        [
            "",
            "## 裁判限制（P0）",
            "",
            f"- 单请求硬超时：`{limits.get('judge_request_timeout_seconds')}` 秒；"
            f"最大尝试次数：`{limits.get('judge_max_attempts')}`；"
            f"退避基数：`{limits.get('judge_retry_backoff_seconds')}` 秒；"
            f"并发：`{limits.get('max_concurrency')}`。",
            "- 失败只记 `metric_errors`/missing，不补 0、不删题、不删指标。",
        ]
    )
    precheck = report.get("precheck_failures") or [
        item
        for item in report.get("failure_classifications", [])
        if item.get("stage") == "precheck"
    ]
    if precheck:
        lines.append("")
        lines.append("## Precheck 缺项")
        lines.append("")
        for item in precheck:
            lines.append(
                f"- `{item.get('id')}`：`{', '.join(item.get('categories', []))}`"
            )
    metric_error_rows = [
        row for row in report.get("sample_results", []) if row.get("metric_errors")
    ]
    if metric_error_rows:
        lines.append("")
        lines.append("## 逐题 metric_errors（尝试摘要）")
        lines.append("")
        for row in metric_error_rows:
            for name, detail in sorted(row.get("metric_errors", {}).items()):
                if isinstance(detail, dict):
                    text = (
                        f"{detail.get('error_type')}；尝试 "
                        f"{detail.get('attempts')} 次；"
                        f"每次异常 {detail.get('attempt_error_types')}"
                    )
                else:
                    text = str(detail)
                lines.append(f"- `{row.get('id')}` / `{name}`：{text}")
    lines.extend(
        [
            "",
            "## 失败与缺项分类",
            "",
            f"- 去重后分类条目：{len(report['failure_classifications'])}",
        ]
    )
    counts: Counter[str] = Counter()
    for item in report["failure_classifications"]:
        for category in item["categories"]:
            counts[category] += 1
    if counts:
        for category, count in sorted(counts.items()):
            lines.append(f"- `{category}`：{count}")
    else:
        lines.append("- 无")
    lines.extend(
        [
            "",
            "> 本报告只证明脚本按显式 `--run` 调用 RAGAS 并记录结果。"
            "建议门槛尚未冻结，不能把低于建议值自动改写成通过或失败阈值。",
            "",
        ]
    )
    return "\n".join(lines)


def _write_reports(output_dir: Path, report: dict[str, Any]) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "ragas_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (output_dir / "ragas_report.md").write_text(
        _render_markdown(report), encoding="utf-8"
    )


def run_evaluation(
    samples: list[dict[str, Any]],
    precheck_failures: list[dict[str, Any]],
    *,
    evaluator_model: str,
    embedding_model: str | None,
    max_concurrency: int,
    judge_timeout_seconds: float = DEFAULT_JUDGE_TIMEOUT_SECONDS,
    judge_max_attempts: int = DEFAULT_JUDGE_MAX_ATTEMPTS,
    judge_retry_backoff_seconds: float = DEFAULT_JUDGE_RETRY_BACKOFF_SECONDS,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if judge_timeout_seconds <= 0 or judge_timeout_seconds > MAX_JUDGE_TIMEOUT_SECONDS:
        raise ValueError("judge_timeout_seconds must be in (0, 120]")
    if not (1 <= judge_max_attempts <= MAX_JUDGE_MAX_ATTEMPTS):
        raise ValueError("judge_max_attempts must be between 1 and 3")
    if judge_retry_backoff_seconds < 0:
        raise ValueError("judge_retry_backoff_seconds must be >= 0")
    effective_concurrency = max(1, min(MAX_CONCURRENCY_LIMIT, max_concurrency))
    metrics, embeddings = _build_ragas_components(
        evaluator_model,
        embedding_model,
        judge_timeout_seconds=judge_timeout_seconds,
    )

    async def run_all() -> list[dict[str, Any]]:
        semaphore = asyncio.Semaphore(effective_concurrency)
        # Cap total in-flight judge metric requests (across all samples and
        # metrics) at max_concurrency (<=2) instead of letting each sample fan
        # out 5 concurrent judge calls.
        request_semaphore = asyncio.Semaphore(effective_concurrency)
        return await asyncio.gather(
            *[
                _score_one(
                    sample,
                    metrics,
                    semaphore,
                    max_attempts=judge_max_attempts,
                    timeout_seconds=judge_timeout_seconds,
                    backoff_seconds=judge_retry_backoff_seconds,
                    request_semaphore=request_semaphore,
                )
                for sample in samples
            ]
        )

    results = asyncio.run(run_all())
    aggregate = _aggregate(results)
    aggregate["failure_classifications"] = _classify_failures(
        results, precheck_failures
    )
    # Keep a reference to the object so the local BGE instance stays alive for
    # all asyncio tasks that may lazily initialize it.
    aggregate["embedding_backend"] = (
        "openai" if embedding_model else type(embeddings).__name__
    )
    return results, aggregate


def _resolve_model_name(cli_value: str | None) -> tuple[str, str | None, str]:
    if cli_value:
        model = cli_value
        embedding_model = None
        backend = "local_bge"
        return model, embedding_model, backend

    from config.settings import settings

    model = os.environ.get("RAGAS_EVALUATOR_MODEL", "").strip()
    if not model:
        model = getattr(settings, "LLM_MODEL_ANSWER", "") or settings.LLM_MODEL
    embedding_model = os.environ.get("RAGAS_EMBEDDING_MODEL", "").strip() or None
    backend = "openai" if embedding_model else "local_bge"
    return model, embedding_model, backend


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Validate and optionally run RAGAS metrics. The default is an offline dry run; "
            "only --run can invoke external models/services."
        )
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate only (default); no RAGAS import, model, or network call",
    )
    mode.add_argument(
        "--run",
        action="store_true",
        help="Explicitly call RAGAS and the configured model/embedding services",
    )
    parser.add_argument(
        "--dataset", default=str(DATA_PATH), help="Core JSONL dataset path"
    )
    parser.add_argument(
        "--predictions",
        help="JSONL rows with id, answer, and retrieved_contexts/contexts/citations",
    )
    parser.add_argument(
        "--evaluator-model",
        help="RAGAS LLM model; also may be set with RAGAS_EVALUATOR_MODEL",
    )
    parser.add_argument(
        "--embedding-model",
        help=(
            "Optional OpenAI-compatible RAGAS embedding model. If omitted, --run "
            "uses the existing local BGE-M3 utility."
        ),
    )
    parser.add_argument(
        "--run-id", default=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    )
    parser.add_argument(
        "--output-dir",
        help=(
            "Run-specific output directory under eval/phase2/reports/ragas; "
            "defaults to reports/ragas/<run-id>"
        ),
    )
    parser.add_argument("--limit", type=int, help="Evaluate only first N answerable rows")
    parser.add_argument("--max-concurrency", type=int, default=2)
    parser.add_argument(
        "--judge-timeout-seconds",
        type=float,
        default=DEFAULT_JUDGE_TIMEOUT_SECONDS,
        help=(
            "Hard per-request timeout for each RAGAS judge call (default 90, max 120). "
            "Timeouts are recorded as metric errors instead of blocking the full run."
        ),
    )
    parser.add_argument(
        "--judge-max-attempts",
        type=int,
        default=DEFAULT_JUDGE_MAX_ATTEMPTS,
        help="Finite attempts per metric request (default 3, max 3).",
    )
    parser.add_argument(
        "--judge-retry-backoff-seconds",
        type=float,
        default=DEFAULT_JUDGE_RETRY_BACKOFF_SECONDS,
        help="Linear backoff base (seconds) between judge retry attempts.",
    )
    parser.add_argument(
        "--allow-incomplete",
        action="store_true",
        help="Allow missing/invalid prediction rows and record them as failures",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Allow an explicit non-empty run output directory under the new report root",
    )
    args = parser.parse_args(argv)

    run_mode = bool(args.run)
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be a positive integer")
    if (
        args.judge_timeout_seconds <= 0
        or args.judge_timeout_seconds > MAX_JUDGE_TIMEOUT_SECONDS
    ):
        parser.error("--judge-timeout-seconds must be in (0, 120]")
    if not (1 <= args.judge_max_attempts <= MAX_JUDGE_MAX_ATTEMPTS):
        parser.error("--judge-max-attempts must be between 1 and 3")
    if args.judge_retry_backoff_seconds < 0:
        parser.error("--judge-retry-backoff-seconds must be >= 0")
    if not (1 <= args.max_concurrency <= MAX_CONCURRENCY_LIMIT):
        parser.error("--max-concurrency must be 1 or 2")
    if args.run and not args.predictions:
        parser.error("--run requires --predictions")

    dataset_path = Path(args.dataset).expanduser().resolve()
    if dataset_path != DATA_PATH.resolve():
        print(
            f"--dataset must reference the validated canonical file {DATA_PATH}",
            file=sys.stderr,
        )
        return 2
    dataset = load_jsonl(dataset_path)
    validation = validate_all()
    if not validation["ok"]:
        print("Phase 2 data validation failed; run validate_data.py for details", file=sys.stderr)
        return 2

    predictions_path: Path | None = None
    samples: list[dict[str, Any]] = []
    precheck_failures: list[dict[str, Any]] = []
    summary = {
        "prediction_rows": 0,
        "unique_prediction_ids": 0,
        "eligible_dataset_rows": sum(
            1
            for item in dataset
            if item.get("category") == "answerable"
            and str(item.get("ground_truth", "")).strip()
            and _reference_text(item)
        ),
        "ready_rows": 0,
        "precheck_failures": 0,
        "ignored_prediction_ids_outside_eligible_set": 0,
    }
    if args.predictions:
        predictions_path = Path(args.predictions).expanduser().resolve()
        samples, precheck_failures, summary = prepare_samples(
            dataset, predictions_path, limit=args.limit
        )
        if run_mode and precheck_failures and not args.allow_incomplete:
            print(
                "Prediction precheck is incomplete; normalize predictions or use "
                "--allow-incomplete to record failures",
                file=sys.stderr,
            )
            return 2

    plan = {
        "mode": "run" if run_mode else "dry-run",
        "executed": False,
        "external_calls_allowed": run_mode,
        "dataset": str(dataset_path.relative_to(REPO_ROOT))
        if _is_under(dataset_path, REPO_ROOT)
        else str(dataset_path),
        "dataset_records": len(dataset),
        "summary": summary,
    }
    if not run_mode:
        print(json.dumps(plan, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    assert predictions_path is not None
    evaluator_model, embedding_model, embedding_backend = _resolve_model_name(
        args.evaluator_model
    )
    if args.embedding_model:
        embedding_model = args.embedding_model
        embedding_backend = "openai"
    if not evaluator_model:
        print("No RAGAS evaluator model configured", file=sys.stderr)
        return 2

    try:
        output_dir = resolve_output_dir(
            args.output_dir, args.run_id, overwrite=args.overwrite
        )
    except (ValueError, FileExistsError) as exc:
        print(str(exc), file=sys.stderr)
        return 2

    try:
        sample_results, aggregate = run_evaluation(
            samples,
            precheck_failures,
            evaluator_model=evaluator_model,
            embedding_model=embedding_model,
            max_concurrency=args.max_concurrency,
            judge_timeout_seconds=args.judge_timeout_seconds,
            judge_max_attempts=args.judge_max_attempts,
            judge_retry_backoff_seconds=args.judge_retry_backoff_seconds,
        )
    except Exception as exc:  # noqa: BLE001
        # Do not print exception messages: SDK errors can echo URLs/headers.
        missing = (
            f" missing_module={exc.name or '<unknown>'}"
            if isinstance(exc, ModuleNotFoundError)
            else ""
        )
        print(
            f"RAGAS run failed before producing metrics ({type(exc).__name__}){missing}",
            file=sys.stderr,
        )
        return 2

    report = {
        "schema_version": "phase2-ragas-report-v1",
        "status": "completed" if sample_results else "completed_without_scored_rows",
        "executed_at": _utc_now(),
        "executed": True,
        "run_id": args.run_id,
        "dataset_sha256": sha256_file(dataset_path),
        "predictions_sha256": sha256_file(predictions_path),
        "evaluator_model": evaluator_model,
        "embedding_backend": "openai" if embedding_model else "local_bge",
        "summary": summary,
        "metrics": {
            name: aggregate[name] for name in METRICS
        },
        "precheck_failures": precheck_failures,
        "failure_classifications": aggregate["failure_classifications"],
        "sample_results": sample_results,
        "limits": {
            "limit": args.limit,
            "context_precision_and_recall_reference": "dataset reference_contexts excerpts joined with newlines",
            "answer_correctness_reference": "dataset ground_truth",
            "thresholds_frozen": False,
            "judge_request_timeout_seconds": args.judge_timeout_seconds,
            "judge_timeout_enforced_by": (
                "asyncio.wait_for hard timeout per metric attempt around "
                "AsyncOpenAI request"
            ),
            "judge_max_attempts": args.judge_max_attempts,
            "judge_retry_backoff_seconds": args.judge_retry_backoff_seconds,
            "judge_retry_backoff": "linear: attempt_index * backoff_seconds",
            "judge_sdk_client_max_retries": 0,
            "max_concurrency": args.max_concurrency,
            "max_inflight_metric_requests": args.max_concurrency,
            "embedding_serial_lock": True,
            "metric_error_schema": {
                "metric_errors[metric]": [
                    "error_type",
                    "attempts",
                    "attempt_error_types",
                    "timeout_seconds",
                ],
                "zero_fill_missing": False,
            },
        },
    }
    _write_reports(output_dir, report)
    print(
        json.dumps(
            {
                "status": report["status"],
                "scored_rows": len(sample_results),
                "failure_classifications": len(report["failure_classifications"]),
                "json_report": str((output_dir / "ragas_report.json").relative_to(REPO_ROOT)),
                "md_report": str((output_dir / "ragas_report.md").relative_to(REPO_ROOT)),
            },
            ensure_ascii=False,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
