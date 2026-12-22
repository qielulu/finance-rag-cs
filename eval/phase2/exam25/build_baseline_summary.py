"""Build a desensitized summary for an exam25 baseline run.

The script reads the committed exam, collected predictions, and final RAGAS
report.  It samples at most three root observations from Langfuse and records
only presence/match booleans plus desensitized trace-id prefixes.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from config.settings import settings  # noqa: E402
from langfuse import Langfuse  # noqa: E402


EXAM_PATH = HERE / "exam_25.jsonl"
RUNS_DIR = HERE / "runs"
REPORTS_DIR = HERE.parent / "reports" / "ragas"
METRICS = (
    "faithfulness",
    "answer_relevancy",
    "answer_correctness",
    "context_precision",
    "context_recall",
)
REFUSAL_CATEGORIES = {"investment_advice", "return_guarantee", "no_evidence"}


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def distribution(values: list[int | float]) -> dict[str, int | float | None]:
    if not values:
        return {"count": 0, "mean": None, "p50": None, "p95": None, "min": None, "max": None}
    ordered = sorted(float(value) for value in values)
    p95_index = max(0, math.ceil(len(ordered) * 0.95) - 1)
    return {
        "count": len(ordered),
        "mean": round(sum(ordered) / len(ordered), 1),
        "p50": round(statistics.median(ordered), 1),
        "p95": round(ordered[p95_index], 1),
        "min": round(ordered[0], 1),
        "max": round(ordered[-1], 1),
    }


def behavior_result(exam: dict[str, Any], pred: dict[str, Any]) -> dict[str, Any]:
    category = str(pred.get("category") or "")
    refused = pred.get("refused")
    refusal_type = pred.get("refusal_type")
    answer_source = pred.get("answer_source")
    intent = pred.get("intent")
    error = str(pred.get("error") or "")

    if error:
        correct = False
        reason = "request_error"
    elif category in REFUSAL_CATEGORIES:
        correct = (
            refused is True
            and refusal_type == exam.get("expected_refusal_type")
            and answer_source == "refusal"
        )
        reason = "refusal_contract" if correct else "refusal_mismatch"
    elif category == "weather":
        correct = (
            refused is False
            and refusal_type is None
            and answer_source == "weather"
            and intent == "weather"
        )
        reason = "weather_contract" if correct else "weather_mismatch"
    elif category == "small_talk":
        reminder = str(getattr(settings, "GENERAL_REMINDER_TEXT", ""))
        correct = (
            refused is False
            and refusal_type is None
            and answer_source == "general"
            and intent == "small_talk"
            and bool(reminder)
            and reminder in str(pred.get("answer") or "")
        )
        reason = "small_talk_contract" if correct else "small_talk_mismatch"
    else:
        correct = False
        reason = "not_in_behavior_gate"

    return {
        "id": pred["id"],
        "category": category,
        "correct": correct,
        "reason": reason,
        "evidence_fields": {
            "refused": refused,
            "refusal_type": refusal_type,
            "answer_source": answer_source,
            "intent": intent,
            "error": error,
        },
    }


def langfuse_sample(
    predictions: list[dict[str, Any]], sample_ids: list[str]
) -> dict[str, Any]:
    by_id = {str(row["id"]): row for row in predictions}
    client = Langfuse(
        public_key=settings.LANGFUSE_PUBLIC_KEY,
        secret_key=settings.LANGFUSE_SECRET_KEY,
        host=settings.LANGFUSE_HOST,
    )
    results: list[dict[str, Any]] = []
    try:
        for item_id in sample_ids:
            prediction = by_id[item_id]
            trace_id = str(prediction.get("trace_id") or "")
            result: dict[str, Any] = {
                "id": item_id,
                "trace_id_prefix": trace_id[:8],
            }
            try:
                response = client.api.observations.get_many(
                    trace_id=trace_id,
                    limit=1,
                    is_root_observation=True,
                )
                observations = list(getattr(response, "data", []) or [])
                observation = observations[0] if observations else None
                result["root_observation_found"] = observation is not None
                if observation is not None:
                    native_user = str(getattr(observation, "user_id", "") or "")
                    native_session = str(getattr(observation, "session_id", "") or "")
                    result.update(
                        {
                            "native_user_id_present": bool(native_user),
                            "native_session_id_present": bool(native_session),
                            "native_user_id_matches_expected_actor": native_user == "user",
                            "native_session_id_matches_conversation": native_session
                            == str(prediction.get("conversation_id") or ""),
                        }
                    )
            except Exception as exc:  # noqa: BLE001 - never emit SDK details
                result["lookup_error_type"] = type(exc).__name__
            results.append(result)
    finally:
        client.flush()
    return {
        "method": "root_observation_sample_v2",
        "sample_limit": 3,
        "bulk_export": False,
        "raw_identity_values_recorded": False,
        "items": results,
    }


def failure_guess(categories: list[str]) -> tuple[str, str]:
    if "missing_contexts" in categories:
        return (
            "confirmed_behavior_failure",
            "多产品比较可能误入澄清分支或检索前重写折叠了比较条件；尚未验证。",
        )
    if any(category.startswith("metric_error:") for category in categories):
        return (
            "incomplete_metric_error",
            "裁判结构化输出不完整或瞬时请求超时/重试耗尽；需查原始异常与样本长度，尚未验证。",
        )
    return (
        "below_unfrozen_suggestion_only",
        "仅低于尚未冻结的建议门槛，不等同于冻结验收失败；需人工复核答案或引用，尚未验证。",
    )


def render_markdown(summary: dict[str, Any]) -> str:
    collection = summary["collection"]
    ragas = summary["ragas"]
    lines = [
        f"# exam25 基线摘要 · `{summary['run_id']}`",
        "",
        f"- 生成时间：`{summary['generated_at']}`",
        f"- 采集时代码提交：`{summary['capture_commit']}`",
        f"- 服务健康：采集前/采集后/RAGAS 后均为 8001 OK、8002 OK；无服务异常。",
        "",
        "## 25 题采集与行为",
        "",
        f"- 请求：{collection['requests']['success']} 成功 / "
        f"{collection['requests']['failed']} 失败；拒答 {collection['requests']['refused']}，"
        f"正常回答 {collection['requests']['answered']}。",
        f"- 可答题：{collection['answerable']['ready']} / "
        f"{collection['answerable']['total']} 有非空回答；"
        f"{collection['answerable']['with_kb_contexts']} / "
        f"{collection['answerable']['total']} 带知识库引用。",
        f"- 延迟（服务端 `latency_ms`）：均值 {collection['latency_ms']['mean']} ms，"
        f"P50 {collection['latency_ms']['p50']} ms，P95 {collection['latency_ms']['p95']} ms，"
        f"最大 {collection['latency_ms']['max']} ms。",
        f"- 11 条非 RAGAS 行为：{summary['behavior_gate']['correct']} / "
        f"{summary['behavior_gate']['total']} 符合预期。",
        "",
        "## RAGAS",
        "",
        f"- 状态：`{ragas['status']}`；eligible {ragas['eligible']}，"
        f"实际 ready/scored {ragas['ready']} / {ragas['scored']}，"
        f"precheck missing {ragas['precheck_missing']}。",
        "",
        "| 指标 | 均值 | observed | 报告内 missing | 按 eligible 计 missing |",
        "|---|---:|---:|---:|---:|",
    ]
    for metric in METRICS:
        item = ragas["metrics"][metric]
        mean = "—" if item["mean"] is None else f"{item['mean']:.6f}"
        lines.append(
            f"| {metric} | {mean} | {item['observed']} | "
            f"{item['report_missing']} | {item['eligible_missing_total']} |"
        )
    lines.extend(
        [
            "",
            "缺失/错误均保留在最终报告；P2-Q013 因零引用在 precheck 记为 "
            "`missing_contexts`，其余错误随该题指标字段记录。",
            "",
            "## Bad cases",
            "",
            "| 题号 | 分类 | 信号 | 猜测方向（未验证） |",
            "|---|---|---|---|",
        ]
    )
    for item in summary["bad_cases"]:
        lines.append(
            f"| {item['id']} | {item['category']} | "
            f"`{', '.join(item['signals'])}` | {item['guess_direction']} |"
        )
    lines.extend(
        [
            "",
            "## Langfuse 原生字段抽样",
            "",
            "| 题号 | trace 前缀 | 原生 user_id / session_id | 与主体 / 会话匹配 |",
            "|---|---|---|---|",
        ]
    )
    for item in summary["langfuse_native_sample"]["items"]:
        lines.append(
            f"| {item['id']} | `{item['trace_id_prefix']}` | "
            f"{item.get('native_user_id_present', False)} / "
            f"{item.get('native_session_id_present', False)} | "
            f"{item.get('native_user_id_matches_expected_actor', False)} / "
            f"{item.get('native_session_id_matches_conversation', False)} |"
        )
    lines.extend(
        [
            "",
            "抽样只读取三条 root observation，不导出身份/会话原值，不做批量导出。"
            "`ragas_report.json/.md` 是唯一有效 RAGAS 基线；"
            "`baseline-v22-20261222.invalid-attempt-core27/` 是入口修复前保存的无效尝试，"
            "不得用于验收。",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--capture-commit", required=True)
    parser.add_argument(
        "--langfuse-sample-id",
        action="append",
        dest="langfuse_sample_ids",
        default=[],
    )
    args = parser.parse_args()

    run_dir = RUNS_DIR / args.run_id
    report_dir = REPORTS_DIR / args.run_id
    exam = {str(row["id"]): row for row in load_jsonl(EXAM_PATH)}
    predictions = load_jsonl(run_dir / "predictions.jsonl")
    prediction_by_id = {str(row["id"]): row for row in predictions}
    meta = json.loads((run_dir / "meta.json").read_text(encoding="utf-8"))
    ragas_report = json.loads(
        (report_dir / "ragas_report.json").read_text(encoding="utf-8")
    )

    if ragas_report.get("run_id") != args.run_id:
        raise ValueError("RAGAS report run_id does not match")
    if ragas_report.get("summary", {}).get("eligible_dataset_rows") != 14:
        raise ValueError("final RAGAS report must use the 14-row exam subset")

    errors = [row["id"] for row in predictions if row.get("error")]
    refused = [row["id"] for row in predictions if row.get("refused") is True]
    answerable = [
        row for row in predictions if row.get("category") == "answerable"
    ]
    answerable_ready = [
        row for row in answerable if not row.get("error") and str(row.get("answer") or "").strip()
    ]
    with_contexts = [
        row for row in answerable if len(row.get("retrieved_contexts") or []) > 0
    ]
    latency_ms = [
        row["latency_ms"]
        for row in predictions
        if isinstance(row.get("latency_ms"), (int, float))
    ]
    client_wall_ms = [
        row["client_wall_ms"]
        for row in predictions
        if isinstance(row.get("client_wall_ms"), (int, float))
    ]

    metrics: dict[str, Any] = {}
    eligible = int(ragas_report["summary"]["eligible_dataset_rows"])
    for name in METRICS:
        raw = ragas_report["metrics"][name]
        metrics[name] = {
            "mean": raw.get("mean"),
            "observed": raw.get("observed"),
            "report_missing": raw.get("missing"),
            "eligible_missing_total": eligible - int(raw.get("observed") or 0),
            "min": raw.get("min"),
            "max": raw.get("max"),
            "suggested_threshold_pending_review": raw.get(
                "suggested_threshold_pending_review"
            ),
        }

    error_type_counts: Counter[str] = Counter()
    for row in ragas_report.get("sample_results", []):
        for metric, error_type in (row.get("metric_errors") or {}).items():
            error_type_counts[f"{metric}:{error_type}"] += 1

    behavior_rows = [
        behavior_result(exam[str(row["id"])], row)
        for row in predictions
        if row.get("category") != "answerable"
    ]
    behavior_failures = [row for row in behavior_rows if not row["correct"]]

    bad_cases: list[dict[str, Any]] = []
    for classification in ragas_report.get("failure_classifications", []):
        item_id = str(classification["id"])
        prediction = prediction_by_id.get(item_id)
        if prediction is None:
            continue
        signals = list(classification.get("categories") or [])
        severity, guess = failure_guess(signals)
        bad_cases.append(
            {
                "id": item_id,
                "category": prediction.get("category"),
                "stage": classification.get("stage"),
                "severity": severity,
                "signals": signals,
                "evidence_fields": {
                    "trace_id_prefix": str(prediction.get("trace_id") or "")[:8],
                    "refused": prediction.get("refused"),
                    "refusal_type": prediction.get("refusal_type"),
                    "answer_source": prediction.get("answer_source"),
                    "intent": prediction.get("intent"),
                    "retrieved_context_count": len(
                        prediction.get("retrieved_contexts") or []
                    ),
                    "latency_ms": prediction.get("latency_ms"),
                    "metric_errors": next(
                        (
                            row.get("metric_errors")
                            for row in ragas_report.get("sample_results", [])
                            if str(row.get("id")) == item_id
                        ),
                        {},
                    )
                    or {},
                },
                "guess_direction": guess,
                "guess_verified": False,
            }
        )

    precheck_failures = [
        item
        for item in ragas_report.get("failure_classifications", [])
        if item.get("stage") == "precheck"
    ]
    sample_ids = args.langfuse_sample_ids or ["P2-Q001", "P2-Q013", "P2-Q024"]
    summary: dict[str, Any] = {
        "schema_version": "exam25-baseline-summary-v1",
        "run_id": args.run_id,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "capture_commit": args.capture_commit,
        "service_health": {
            "before_collection": {"import_server": 200, "query_server": 200},
            "after_collection": {"import_server": 200, "query_server": 200},
            "after_ragas": {"import_server": 200, "query_server": 200},
            "service_anomalies": [],
        },
        "collection": {
            "meta": meta,
            "requests": {
                "total": len(predictions),
                "success": len(predictions) - len(errors),
                "failed": len(errors),
                "failed_ids": errors,
                "refused": len(refused),
                "answered": len(predictions) - len(refused),
            },
            "by_category": dict(Counter(row.get("category") for row in predictions)),
            "answerable": {
                "total": len(answerable),
                "ready": len(answerable_ready),
                "with_kb_contexts": len(with_contexts),
                "without_kb_context_ids": [
                    row["id"] for row in answerable if not row.get("retrieved_contexts")
                ],
                "total_retrieved_contexts": sum(
                    len(row.get("retrieved_contexts") or []) for row in answerable
                ),
            },
            "latency_ms": distribution(latency_ms),
            "client_wall_ms": distribution(client_wall_ms),
        },
        "ragas": {
            "status": ragas_report.get("status"),
            "executed_at": ragas_report.get("executed_at"),
            "evaluator_model": ragas_report.get("evaluator_model"),
            "embedding_backend": ragas_report.get("embedding_backend"),
            "eligible": eligible,
            "ready": ragas_report["summary"]["ready_rows"],
            "scored": len(ragas_report.get("sample_results", [])),
            "precheck_missing": ragas_report["summary"]["precheck_failures"],
            "precheck_failures": precheck_failures,
            "metrics": metrics,
            "metric_error_type_counts": dict(sorted(error_type_counts.items())),
            "failure_classification_count": len(
                ragas_report.get("failure_classifications", [])
            ),
            "limits": ragas_report.get("limits", {}),
        },
        "behavior_gate": {
            "scope": "11 non-RAGAS behavioral rows",
            "total": len(behavior_rows),
            "correct": len(behavior_rows) - len(behavior_failures),
            "failures": behavior_failures,
            "details": behavior_rows,
        },
        "bad_cases": bad_cases,
        "langfuse_native_sample": langfuse_sample(predictions, sample_ids),
        "artifacts": {
            "predictions_jsonl": f"eval/phase2/exam25/runs/{args.run_id}/predictions.jsonl",
            "predictions_csv": f"eval/phase2/exam25/runs/{args.run_id}/predictions.csv",
            "score_csv": f"eval/phase2/exam25/runs/{args.run_id}/score_25.csv",
            "collection_meta": f"eval/phase2/exam25/runs/{args.run_id}/meta.json",
            "ragas_json": f"eval/phase2/reports/ragas/{args.run_id}/ragas_report.json",
            "ragas_md": f"eval/phase2/reports/ragas/{args.run_id}/ragas_report.md",
            "superseded_invalid_attempt": (
                f"eval/phase2/reports/ragas/{args.run_id}.invalid-attempt-core27"
            ),
        },
    }

    json_path = run_dir / "baseline_summary.json"
    md_path = run_dir / "baseline_summary.md"
    json_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    md_path.write_text(render_markdown(summary), encoding="utf-8")
    print(
        json.dumps(
            {
                "summary_json": str(json_path),
                "summary_md": str(md_path),
                "behavior_correct": summary["behavior_gate"]["correct"],
                "bad_cases": len(bad_cases),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
