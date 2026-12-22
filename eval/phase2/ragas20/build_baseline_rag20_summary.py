"""Build the desensitized pure-RAG20 baseline summary (JSON + Markdown).

Reads exam_20.jsonl, collected predictions, run meta and the final RAGAS
report; writes baseline_rag20_summary.json/.md in the run directory.  Missing
metrics are reported as missing (never 0).  No secrets/cookies/account ids are
read or written.

Usage:
  uv run --no-sync python eval/phase2/ragas20/build_baseline_rag20_summary.py \
    --run-id pure-rag20-v1 --capture-commit <sha> \
    --health-before-json '{...}' \
    --health-after-collection-json '{...}' \
    --health-after-ragas-json '{...}'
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

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[2]
EXAM_PATH = SCRIPT_DIR / "exam_20.jsonl"
RUNS_DIR = SCRIPT_DIR / "runs"
REPORTS_DIR = SCRIPT_DIR.parent / "reports" / "ragas"
METRICS = (
    "faithfulness",
    "answer_relevancy",
    "answer_correctness",
    "context_precision",
    "context_recall",
)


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


def parse_health(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {"provided": False}
    try:
        value = json.loads(raw)
        if not isinstance(value, dict):
            return {"provided": False}
        return {"provided": True, **value}
    except Exception:  # noqa: BLE001
        return {"provided": False}


def render_markdown(summary: dict[str, Any]) -> str:
    c = summary["collection"]
    r = summary["ragas"]
    lines = [
        f"# 纯 RAG 20 题基线摘要 · `{summary['run_id']}`",
        "",
        f"- 生成时间：`{summary['generated_at']}`",
        f"- 采集时代码提交：`{summary['capture_commit']}`",
        f"- 服务健康：采集前 `{summary['service_health']['before_collection']}`；"
        f"采集后 `{summary['service_health']['after_collection']}`；"
        f"RAGAS 后 `{summary['service_health']['after_ragas']}`。",
        "",
        "## 20 题采集",
        "",
        f"- 请求：{c['requests']['success']} 成功 / {c['requests']['failed']} 失败；"
        f"非空回答 {c['requests']['non_empty_answers']}；"
        f"`answer_source=kb` {c['requests']['answer_source_kb']}；"
        f"有引用 {c['requests']['with_citations']}；拒答 {c['requests']['refused']}。",
        f"- 延迟（服务端 `latency_ms`）：均值 {c['latency_ms']['mean']} ms，"
        f"P50 {c['latency_ms']['p50']} ms，P95 {c['latency_ms']['p95']} ms，"
        f"最大 {c['latency_ms']['max']} ms。",
        f"- 客户端墙钟（`client_wall_ms`）：均值 {c['client_wall_ms']['mean']} ms，"
        f"P50 {c['client_wall_ms']['p50']} ms，P95 {c['client_wall_ms']['p95']} ms，"
        f"最大 {c['client_wall_ms']['max']} ms。",
        f"- 无引用的题：{c['requests']['no_citation_ids'] or '无'}；"
        f"错误题：{c['requests']['failed_ids'] or '无'}。",
        "",
    ]
    if c.get("prediction_reuse_note"):
        lines.append(f"- 预测复用说明：{c['prediction_reuse_note']}")
        lines.append("")
    cs = summary.get("context_scope")
    if cs:
        stats = cs.get("summary") or {}
        snip = stats.get("snippet_lengths") or {}
        full = stats.get("full_chunk_lengths") or {}
        lines.extend(
            [
                f"## 评估 contexts 口径（`{cs['context_scope']}`）",
                "",
                f"- 定义：{cs.get('definition')}",
                f"- 是否注入 chunk 元数据 header：`{cs.get('include_metadata_header')}`；"
                f"理由：{cs.get('rationale')}",
                f"- 来源：{json.dumps(cs.get('context_sources'), ensure_ascii=False)}",
                f"- 上下文条数：{stats.get('contexts_total')}（"
                f"{stats.get('rows_with_contexts')} 题有上下文，"
                f"{stats.get('rows_without_contexts')} 题无上下文 "
                f"{stats.get('zero_context_ids') or '无'}）；"
                f"引用总数 {stats.get('kb_citations_total')}，"
                f"去重 chunk ids {stats.get('unique_chunk_ids_referenced')}，"
                f"context_errors {stats.get('context_errors')}。",
                f"- 旧口径 snippet 长度：count={snip.get('count')}，"
                f"mean={snip.get('mean')}，p50={snip.get('p50')}，"
                f"p95={snip.get('p95')}，min={snip.get('min')}，max={snip.get('max')}；"
                f"截断到 200+省略号的条数 {stats.get('snippet_truncated_200_count')}。",
                f"- 新口径 full chunk 长度：count={full.get('count')}，"
                f"mean={full.get('mean')}，p50={full.get('p50')}，"
                f"p95={full.get('p95')}，min={full.get('min')}，max={full.get('max')}。",
                f"- 源预测：`{json.dumps(cs.get('source_predictions'), ensure_ascii=False)}`",
                f"- 限制：{json.dumps(cs.get('limitations'), ensure_ascii=False)}",
                "",
            ]
        )
    lines.extend(
        [
        "## RAGAS（分母 20 eligible）",
        "",
        f"- 状态：`{r['status']}`；eligible {r['eligible']}，"
        f"实际 ready/scored {r['ready']} / {r['scored']}，"
        f"precheck missing {r['precheck_missing']}。",
        f"- 裁判限制：{json.dumps(r['limits'], ensure_ascii=False)}",
        "",
        "| 指标 | 均值 | 最小 | 最大 | observed | 报告内 missing | 按 eligible 计 missing |",
        "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for metric in METRICS:
        item = r["metrics"][metric]
        mean = "—" if item["mean"] is None else f"{item['mean']:.6f}"
        mn = "—" if item["min"] is None else f"{item['min']:.6f}"
        mx = "—" if item["max"] is None else f"{item['max']:.6f}"
        lines.append(
            f"| {metric} | {mean} | {mn} | {mx} | {item['observed']} | "
            f"{item['report_missing']} | {item['eligible_missing_total']} |"
        )
    lines.extend(
        [
            "",
            "缺失与 error 均保持 missing（不填 0、不删题、不删指标）；"
            "RAGAS 门槛尚未冻结。",
            "",
            "## 逐题缺项 / precheck / metric_errors",
            "",
        ]
    )
    for item in r["per_item_issues"]:
        if item["precheck_categories"] or item["missing_metrics"]:
            lines.append(
                f"- `{item['id']}`：precheck={item['precheck_categories'] or '无'}；"
                f"missing_metrics={item['missing_metrics'] or '无'}；"
                f"metric_errors={item['metric_errors'] or '无'}"
            )
    if not any(i["precheck_categories"] or i["missing_metrics"] for i in r["per_item_issues"]):
        lines.append("- 无")
    lines.extend(
        [
            "",
            "## 最差题（按观测指标最低与 fixture 观察）",
            "",
        ]
    )
    for metric, items in r["worst_by_metric"].items():
        if items:
            joined = "，".join(f"{i['id']}={i['value']:.4f}" for i in items)
            lines.append(f"- `{metric}`：{joined}")
        else:
            lines.append(f"- `{metric}`：无观测值")
    lines.extend(["", "- fixture 观察："])
    if r["fixture_observations"]:
        for obs in r["fixture_observations"]:
            lines.append(f"  - `{obs['id']}`：{obs['observation']}")
    else:
        lines.append("  - 无")
    lines.extend(
        [
            "",
            f"## P2-Q013 现状",
            "",
            f"- {json.dumps(summary['p2_q013_status'], ensure_ascii=False)}",
        ]
    )
    comparison = summary.get("previous_run_comparison")
    if comparison:
        lines.extend(
            [
                "",
                f"## 与 `{comparison['run_id']}` 对比（同预测，未改题/答案/ground_truth）",
                "",
                f"- 关系：{comparison['relationship']}",
                "",
                "| 指标 | 上一 run mean / observed / missing(eligible) | 本 run mean / observed / missing(eligible) |",
                "|---|---:|---:|",
            ]
        )
        for metric in METRICS:
            prev = comparison["metrics"][metric]
            cur = summary["ragas"]["metrics"][metric]
            fmt = lambda item: (  # noqa: E731
                "—" if item.get("mean") is None else f"{item['mean']:.6f}"
            )
            prev_missing = prev.get("eligible_missing_total")
            cur_missing = cur.get("eligible_missing_total")
            lines.append(
                f"| {metric} | {fmt(prev)} / {prev.get('observed')} / {prev_missing} | "
                f"{fmt(cur)} / {cur.get('observed')} / {cur_missing} |"
            )
        lines.append(
            f"- 上一 run 外部阻塞与缺项证据见 `eval/phase2/reports/ragas/{comparison['run_id']}/`，"
            "本 run 保留既有缺失，不填 0、不删题、不删指标。"
        )
    aborted = summary.get("aborted_attempts") or []
    external = summary.get("external_blockage")
    if external:
        lines.extend(
            [
                "",
                "## 外部阻塞结论",
                "",
                f"- {external.get('conclusion')}",
                f"- 证据：{json.dumps(external.get('evidence'), ensure_ascii=False)}",
            ]
        )
    if aborted:
        lines.extend(["", "## 已终止的后续尝试", ""])
        for item in aborted:
            lines.append(
                f"- `{item.get('run_id')}`：{item.get('stop_reason')} "
                f"（HTTP 请求 {item.get('http_request_count')} 次，"
                f"状态码 {item.get('http_status_counts')}；"
                f"未生成 ragas_report={not item.get('report_written')}；"
                f"复用 v1 预测 byte-identical={item.get('predictions_reused_byte_identical')}）。"
            )
        lines.append("- 该尝试不作为评分结果、不覆盖 v1 报告；v1 为唯一有效 RAGAS 报告。")
    lines.extend(
        [
            "",
            "## 声明",
            "",
            "- 本摘要脱敏，不含密钥、cookie、account_id 或完整请求头。",
            "- 门槛未冻结；缺失项保持 missing，不伪报 20/20 完整。",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--capture-commit", required=True)
    parser.add_argument("--health-before-json")
    parser.add_argument("--health-after-collection-json")
    parser.add_argument("--health-after-ragas-json")
    parser.add_argument(
        "--compare-run-id",
        help="Optional earlier run-id under reports/ragas for v1/v2 comparison",
    )
    parser.add_argument(
        "--aborted-attempt-json",
        action="append",
        default=[],
        help="Optional JSON file(s) describing aborted attempts to record as evidence",
    )
    parser.add_argument(
        "--http-evidence-json",
        action="append",
        default=[],
        help="Optional JSON file(s) with sanitized HTTP status counts for external blockage evidence",
    )
    args = parser.parse_args(argv)

    run_dir = RUNS_DIR / args.run_id
    report_dir = REPORTS_DIR / args.run_id
    exam_rows = load_jsonl(EXAM_PATH)
    exam_by_id = {str(r["id"]): r for r in exam_rows}
    predictions = load_jsonl(run_dir / "predictions.jsonl")
    pred_by_id = {str(r["id"]): r for r in predictions}
    meta = json.loads((run_dir / "meta.json").read_text(encoding="utf-8"))
    ragas_report = json.loads((report_dir / "ragas_report.json").read_text(encoding="utf-8"))

    context_scope: dict[str, Any] | None = None
    if meta.get("context_scope"):
        context_scope = {
            "context_scope": meta.get("context_scope"),
            "definition": meta.get("context_scope_definition"),
            "include_metadata_header": meta.get("include_metadata_header"),
            "rationale": meta.get("metadata_header_rationale"),
            "context_sources": meta.get("context_sources"),
            "source_predictions": meta.get("source_predictions"),
            "predictions_file": meta.get("predictions_file"),
            "summary": meta.get("summary"),
            "limitations": meta.get("limitations"),
            "per_question": meta.get("per_question"),
        }

    if ragas_report.get("run_id") != args.run_id:
        raise ValueError("RAGAS report run_id does not match")
    if ragas_report.get("summary", {}).get("eligible_dataset_rows") != 20:
        raise ValueError("final RAGAS report must use the 20-row pure-RAG exam")
    if len(exam_rows) != 20 or len(predictions) != 20:
        raise ValueError("expected 20 exam/prediction rows")

    errors = [row["id"] for row in predictions if row.get("error")]
    non_empty = [
        row["id"] for row in predictions if str(row.get("answer") or "").strip()
    ]
    source_kb = [row["id"] for row in predictions if row.get("answer_source") == "kb"]
    with_citations = [
        row["id"] for row in predictions if len(row.get("retrieved_contexts") or []) > 0
    ]
    no_citation = [
        row["id"] for row in predictions if len(row.get("retrieved_contexts") or []) == 0
    ]
    refused = [row["id"] for row in predictions if row.get("refused") is True]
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

    eligible = int(ragas_report["summary"]["eligible_dataset_rows"])
    metrics: dict[str, Any] = {}
    for name in METRICS:
        raw = ragas_report["metrics"][name]
        metrics[name] = {
            "mean": raw.get("mean"),
            "min": raw.get("min"),
            "max": raw.get("max"),
            "observed": raw.get("observed"),
            "report_missing": raw.get("missing"),
            "eligible_missing_total": eligible - int(raw.get("observed") or 0),
            "suggested_threshold_pending_review": raw.get(
                "suggested_threshold_pending_review"
            ),
        }

    precheck_by_id: dict[str, list[str]] = {}
    for item in ragas_report.get("precheck_failures", []) or [
        c for c in ragas_report.get("failure_classifications", []) if c.get("stage") == "precheck"
    ]:
        rid = str(item.get("id"))
        precheck_by_id.setdefault(rid, []).extend(item.get("categories", []))

    sample_by_id = {
        str(row["id"]): row for row in ragas_report.get("sample_results", [])
    }
    per_item_issues: list[dict[str, Any]] = []
    for rid in [str(r["id"]) for r in exam_rows]:
        sc = sample_by_id.get(rid)
        missing_metrics: list[str] = []
        for metric in METRICS:
            if sc is None or sc.get(metric) is None:
                missing_metrics.append(metric)
        per_item_issues.append(
            {
                "id": rid,
                "precheck_categories": precheck_by_id.get(rid, []),
                "missing_metrics": missing_metrics,
                "metric_errors": (sc or {}).get("metric_errors", {}),
                "metric_attempts": (sc or {}).get("metric_attempts", {}),
            }
        )

    error_type_counts: Counter[str] = Counter()
    attempt_error_counts: Counter[str] = Counter()
    for row in ragas_report.get("sample_results", []):
        for metric, detail in (row.get("metric_errors") or {}).items():
            if isinstance(detail, dict):
                error_type_counts[f"{metric}:{detail.get('error_type')}"] += 1
                for err in detail.get("attempt_error_types", []):
                    attempt_error_counts[f"{metric}:{err}"] += 1
            else:
                error_type_counts[f"{metric}:{detail}"] += 1
        for metric, info in (row.get("metric_attempts") or {}).items():
            for err in info.get("attempt_error_types", []):
                attempt_error_counts[f"{metric}:{err}"] += 1

    worst_by_metric: dict[str, list[dict[str, Any]]] = {}
    for metric in METRICS:
        observed_items = [
            {"id": str(row["id"]), "value": float(row[metric])}
            for row in ragas_report.get("sample_results", [])
            if isinstance(row.get(metric), (int, float))
        ]
        observed_items.sort(key=lambda x: (x["value"], x["id"]))
        worst_by_metric[metric] = observed_items[:3]

    fixture_observations: list[dict[str, Any]] = []
    for row in predictions:
        rid = str(row["id"])
        if row.get("error"):
            fixture_observations.append({"id": rid, "observation": f"request_error: {row.get('error')}"})
        if row.get("refused") is True:
            fixture_observations.append({"id": rid, "observation": "refused=true"})
        if row.get("answer_source") != "kb":
            fixture_observations.append(
                {"id": rid, "observation": f"answer_source={row.get('answer_source')}"}
            )
        if len(row.get("retrieved_contexts") or []) == 0:
            fixture_observations.append(
                {"id": rid, "observation": "zero retrieved_contexts/citations"}
            )
        if not str(row.get("answer") or "").strip():
            fixture_observations.append({"id": rid, "observation": "empty_answer"})

    q013 = pred_by_id.get("P2-Q013", {})
    p2_q013_status = {
        "id": "P2-Q013",
        "question": exam_by_id.get("P2-Q013", {}).get("question"),
        "request_error": q013.get("error", ""),
        "refused": q013.get("refused"),
        "refusal_type": q013.get("refusal_type"),
        "intent": q013.get("intent"),
        "answer_source": q013.get("answer_source"),
        "citation_count": len(q013.get("citations") or []),
        "retrieved_context_count": len(q013.get("retrieved_contexts") or []),
        "latency_ms": q013.get("latency_ms"),
        "answer_excerpt": str(q013.get("answer") or "")[:200],
        "precheck_categories": precheck_by_id.get("P2-Q013", []),
        "ragas_scored": "P2-Q013" in sample_by_id,
    }

    previous_comparison: dict[str, Any] | None = None
    if args.compare_run_id:
        prev_path = REPORTS_DIR / args.compare_run_id / "ragas_report.json"
        prev_report = json.loads(prev_path.read_text(encoding="utf-8"))
        prev_eligible = int(prev_report["summary"]["eligible_dataset_rows"])
        prev_metrics = {}
        for metric in METRICS:
            raw = prev_report["metrics"][metric]
            prev_metrics[metric] = {
                "mean": raw.get("mean"),
                "min": raw.get("min"),
                "max": raw.get("max"),
                "observed": raw.get("observed"),
                "report_missing": raw.get("missing"),
                "eligible_missing_total": prev_eligible - int(raw.get("observed") or 0),
            }
        relationship = (
            f"{args.run_id} reuses predictions from {args.compare_run_id} "
            "(no re-collection; exam/questions/answers/ground_truth unchanged)"
        )
        if context_scope:
            relationship += (
                f"; retrieved_contexts rebuilt with context_scope="
                f"{context_scope['context_scope']} from read-only Mongo chunks"
            )
        previous_comparison = {
            "run_id": args.compare_run_id,
            "relationship": relationship,
            "status": prev_report.get("status"),
            "eligible": prev_eligible,
            "ready": prev_report["summary"]["ready_rows"],
            "scored": len(prev_report.get("sample_results", [])),
            "precheck_missing": prev_report["summary"]["precheck_failures"],
            "metrics": prev_metrics,
            "limits": prev_report.get("limits", {}),
            "report_path": f"eval/phase2/reports/ragas/{args.compare_run_id}/ragas_report.json",
        }

    aborted_attempts = []
    for raw_path in args.aborted_attempt_json:
        path = Path(raw_path)
        if path.is_file():
            aborted_attempts.append(json.loads(path.read_text(encoding="utf-8")))

    http_evidence = []
    for raw_path in args.http_evidence_json:
        path = Path(raw_path)
        if path.is_file():
            http_evidence.append(json.loads(path.read_text(encoding="utf-8")))

    samples_with_metric_errors = sum(
        1
        for row in ragas_report.get("sample_results", [])
        if row.get("metric_errors")
    )
    scored_samples = len(ragas_report.get("sample_results", []))
    if samples_with_metric_errors:
        blockage_conclusion = (
            "RAGAS 裁判端（DashScope qwen3.8-flash）在运行窗口出现 HTTP 400 突发/慢响应硬超时等外部阻塞，"
            f"造成 {args.run_id} {scored_samples} 条已进入评分样本中 "
            f"{samples_with_metric_errors} 条含 metric_errors；"
            "缺失保持 missing（不填 0、不删题、不删指标、不改 ground_truth），门槛未冻结，"
            "按“有外部阻塞的未完成”记录。"
        )
    else:
        blockage_conclusion = (
            f"{args.run_id} 进入评分的 {scored_samples} 条样本未记录 metric_errors"
            f"（precheck 缺失 {ragas_report['summary']['precheck_failures']} 条，"
            "缺失保持 missing、不填 0、不删题、不删指标、不改 ground_truth）；"
            "门槛未冻结，仍为观察性结果。"
        )

    summary: dict[str, Any] = {
        "schema_version": "ragas20-baseline-summary-v1",
        "run_id": args.run_id,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "capture_commit": args.capture_commit,
        "previous_run_comparison": previous_comparison,
        "aborted_attempts": aborted_attempts,
        "context_scope": context_scope,
        "external_blockage": {
            "conclusion": blockage_conclusion,
            "evidence": {
                "http_evidence": http_evidence,
                "metric_error_type_counts": dict(sorted(error_type_counts.items())),
                "attempt_error_type_counts": dict(sorted(attempt_error_counts.items())),
                "samples_with_metric_errors": samples_with_metric_errors,
                "scored_samples": scored_samples,
                "precheck_failure_ids": sorted(precheck_by_id.keys()),
                "note": (
                    "HTTP counts derive from the local run log; they contain no keys, cookies, "
                    "account ids, or raw headers."
                ),
            },
        },
        "service_health": {
            "before_collection": parse_health(args.health_before_json),
            "after_collection": parse_health(args.health_after_collection_json),
            "after_ragas": parse_health(args.health_after_ragas_json),
        },
        "collection": {
            "meta": meta,
            "prediction_reuse_note": (
                f"Reuses {meta.get('predictions_reused_from')} predictions unchanged "
                "(no re-collection; answers/citations/trace_id/latency from v1); "
                "only retrieved_contexts was rebuilt from read-only Mongo chunks."
                if meta.get("context_scope")
                else None
            ),
            "requests": {
                "total": len(predictions),
                "success": len(predictions) - len(errors),
                "failed": len(errors),
                "failed_ids": errors,
                "non_empty_answers": len(non_empty),
                "answer_source_kb": len(source_kb),
                "with_citations": len(with_citations),
                "no_citation_ids": no_citation,
                "refused": len(refused),
                "refused_ids": refused,
            },
            "latency_ms": distribution(latency_ms),
            "client_wall_ms": distribution(client_wall_ms),
            "total_retrieved_contexts": sum(
                len(row.get("retrieved_contexts") or []) for row in predictions
            ),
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
            "precheck_failures": ragas_report.get("precheck_failures", []),
            "metrics": metrics,
            "metric_error_type_counts": dict(sorted(error_type_counts.items())),
            "attempt_error_type_counts": dict(sorted(attempt_error_counts.items())),
            "per_item_issues": per_item_issues,
            "worst_by_metric": worst_by_metric,
            "fixture_observations": fixture_observations,
            "failure_classification_count": len(
                ragas_report.get("failure_classifications", [])
            ),
            "limits": ragas_report.get("limits", {}),
            "thresholds_frozen": False,
        },
        "p2_q013_status": p2_q013_status,
        "artifacts": {
            "exam_jsonl": "eval/phase2/ragas20/exam_20.jsonl",
            "exam_ragas_jsonl": "eval/phase2/ragas20/exam_20_ragas.jsonl",
            "predictions_jsonl": f"eval/phase2/ragas20/runs/{args.run_id}/predictions.jsonl",
            "predictions_csv": f"eval/phase2/ragas20/runs/{args.run_id}/predictions.csv",
            "score_csv": f"eval/phase2/ragas20/runs/{args.run_id}/score_rag20.csv",
            "collection_meta": f"eval/phase2/ragas20/runs/{args.run_id}/meta.json",
            "ragas_json": f"eval/phase2/reports/ragas/{args.run_id}/ragas_report.json",
            "ragas_md": f"eval/phase2/reports/ragas/{args.run_id}/ragas_report.md",
            "manifest_json": "eval/phase2/ragas20/manifest.json",
        },
        "notes": [
            "20 eligible rows; missing/error metrics are kept missing, never zero-filled.",
            "Thresholds are not frozen; this is an observation baseline only.",
            "Desensitized: no keys, cookies, account_id, or raw headers.",
        ],
    }

    json_path = run_dir / "baseline_rag20_summary.json"
    md_path = run_dir / "baseline_rag20_summary.md"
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
                "scored_rows": len(ragas_report.get("sample_results", [])),
                "precheck_failures": ragas_report["summary"]["precheck_failures"],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
