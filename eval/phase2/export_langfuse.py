"""Read-only, desensitizing Langfuse exporter for explicitly selected traces.

The default is validation/dry-run. Only ``--run`` creates a Lanfuse SDK client;
that client is created with tracing disabled and only read APIs are called.
Offline fixtures are processed without importing the SDK or touching settings.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from validate_data import validate_all  # noqa: E402


REPORT_ROOT = SCRIPT_DIR / "reports" / "langfuse"
FIXTURE_PATH = SCRIPT_DIR / "fixtures" / "langfuse_export_fixture.json"

SAFE_METADATA_KEYS = {
    "intent",
    "refused",
    "refusal_type",
    "answer_source",
    "citations_count",
    "chunk_ids",
    "rerank_scores",
    "matched_products",
    "product_filter_alias_used",
    "soft_filter_merged",
    "recall_expanded",
    "rerank_degraded",
    "guard_aborted",
    "web_search_degraded",
    "weather_status",
    "weather_provider",
    "selected_products",
    "slots",
    "emotion",
    "handoff_suggested",
    "handoff_requested",
    "queried_funds",
    "ticket_no",
    "trigger",
    "last_intent",
    "last_selected_products",
    "simulated",
    "agent_badge_no",
}
PSEUDONYMIZE_KEYS = {
    "user_id",
    "session_id",
    "conversation_id",
    "owner_id",
    "username",
    "weather_city",
}
SAFE_SLOT_KEYS = {
    "product_name",
    "fund_code",
    "share_class",
    "fee_type",
    "product_type",
    "risk_level",
    "date_range",
    "city",
    "district",
}
NUMERIC_USAGE_KEYS = {
    "input",
    "output",
    "total",
    "input_tokens",
    "output_tokens",
    "total_tokens",
    "cost",
}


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
    if not run_id or any(
        char not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-"
        for char in run_id
    ):
        raise ValueError("run-id may contain only letters, digits, dot, underscore, and hyphen")
    candidate = (
        Path(output_dir).expanduser().resolve()
        if output_dir
        else (REPORT_ROOT / run_id).resolve()
    )
    if not _is_under(candidate, REPORT_ROOT):
        raise ValueError("Langfuse export output must stay under eval/phase2/reports/langfuse")
    if candidate == REPORT_ROOT.resolve():
        raise ValueError("Langfuse export output must be a run-specific child directory")
    if candidate.exists() and any(candidate.iterdir()) and not overwrite:
        raise FileExistsError(f"output directory is not empty: {candidate}")
    return candidate


def _jsonable(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if hasattr(value, "__dict__"):
        return {
            str(key): _jsonable(item)
            for key, item in vars(value).items()
            if not key.startswith("_")
        }
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def extract_trace_ids(value: Any) -> list[str]:
    found: list[str] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for key, item in node.items():
                if key in {"trace_id", "traceId"} and isinstance(item, str):
                    candidate = item.strip()
                    if candidate and candidate not in found:
                        found.append(candidate)
                else:
                    walk(item)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(value)
    return found


def load_trace_ids_from_file(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    stripped = text.lstrip()
    if stripped.startswith("{") or stripped.startswith("["):
        try:
            return extract_trace_ids(json.loads(text))
        except json.JSONDecodeError:
            pass

    ids: list[str] = []
    for raw in text.splitlines():
        if not raw.strip():
            continue
        value = json.loads(raw)
        for trace_id in extract_trace_ids(value):
            if trace_id not in ids:
                ids.append(trace_id)
    return ids


def _pseudonymize(value: Any, salt: bytes) -> str:
    digest = hmac.new(
        salt, str(value).encode("utf-8"), hashlib.sha256
    ).hexdigest()[:12]
    return f"hmac-sha256:{digest}"


def _safe_nested_metadata(key: str, value: Any, salt: bytes) -> Any:
    if key == "slots" and isinstance(value, dict):
        cleaned_slots: dict[str, Any] = {}
        for slot_key, slot_value in value.items():
            if (
                slot_key not in SAFE_SLOT_KEYS
                or not isinstance(slot_value, (str, int, float, bool))
            ):
                continue
            if slot_key in {"city", "district"}:
                cleaned_slots[str(slot_key)] = _pseudonymize(slot_value, salt)
            else:
                cleaned_slots[str(slot_key)] = _jsonable(slot_value)
        return cleaned_slots
    if key == "queried_funds" and isinstance(value, list):
        safe_funds = []
        for fund in value:
            if not isinstance(fund, dict):
                continue
            safe_funds.append(
                {
                    field: fund[field]
                    for field in ("fund_code", "product_name", "short_name")
                    if isinstance(fund.get(field), str)
                }
            )
        return safe_funds
    if key in {
        "selected_products",
        "last_selected_products",
        "matched_products",
        "chunk_ids",
        "weather_provider",
    }:
        if isinstance(value, list):
            return [
                _jsonable(item)
                for item in value
                if isinstance(item, (str, int, float, bool))
            ][:100]
        if isinstance(value, (str, int, float, bool)) or value is None:
            return value
        return None
    if key == "rerank_scores" and isinstance(value, list):
        return [
            float(item)
            for item in value[:50]
            if isinstance(item, (int, float)) and not isinstance(item, bool)
        ]
    if key in {"intent", "refusal_type", "answer_source", "emotion", "trigger"}:
        return value if isinstance(value, (str, type(None))) else None
    if key in {
        "refused",
        "product_filter_alias_used",
        "soft_filter_merged",
        "recall_expanded",
        "rerank_degraded",
        "guard_aborted",
        "web_search_degraded",
        "handoff_suggested",
        "handoff_requested",
        "simulated",
    }:
        return value if isinstance(value, bool) else None
    if key in {"citations_count"}:
        return value if isinstance(value, int) and not isinstance(value, bool) else None
    if key in {"weather_status", "ticket_no", "agent_badge_no", "last_intent"}:
        return value if isinstance(value, (str, int)) and not isinstance(value, bool) else None
    if key in PSEUDONYMIZE_KEYS:
        return _pseudonymize(value, salt) if value is not None else None
    return None


def sanitize_metadata(
    metadata: Any, salt: bytes
) -> tuple[dict[str, Any], list[str]]:
    if not isinstance(metadata, dict):
        return {}, []
    cleaned: dict[str, Any] = {}
    redacted: list[str] = []
    for raw_key, value in metadata.items():
        key = str(raw_key)
        lower_key = key.lower()
        # Internal account IDs and all credential/session-cookie-like fields are
        # never exported, even as pseudonyms.
        if lower_key == "account_id" or any(
            fragment in lower_key
            for fragment in ("cookie", "password", "secret", "token", "authorization", "api_key")
        ):
            redacted.append(key)
            continue
        if key in PSEUDONYMIZE_KEYS:
            cleaned[key] = _pseudonymize(value, salt) if value is not None else None
            continue
        if key in SAFE_METADATA_KEYS:
            safe_value = _safe_nested_metadata(key, value, salt)
            if safe_value is not None or value is None:
                cleaned[key] = safe_value
            else:
                redacted.append(key)
            continue
        redacted.append(key)
    return cleaned, sorted(set(redacted))


def _numeric_dict(value: Any) -> dict[str, float]:
    if not isinstance(value, dict):
        return {}
    result: dict[str, float] = {}
    for key, item in value.items():
        if isinstance(item, (int, float)) and not isinstance(item, bool):
            result[str(key)] = float(item)
        elif isinstance(item, dict):
            nested = _numeric_dict(item)
            for nested_key, nested_value in nested.items():
                result[f"{key}.{nested_key}"] = nested_value
    return result


def sanitize_observation(
    raw: Any, salt: bytes
) -> tuple[dict[str, Any], dict[str, float]]:
    value = _jsonable(raw)
    if not isinstance(value, dict):
        return {"_invalid_observation": True}, {}

    metadata, redacted = sanitize_metadata(value.get("metadata"), salt)
    redacted_fields = list(redacted)
    if value.get("input") is not None:
        redacted_fields.append("input")
    if value.get("output") is not None:
        redacted_fields.append("output")

    observation: dict[str, Any] = {
        "id": value.get("id"),
        "parent_observation_id": value.get("parent_observation_id"),
        "name": value.get("name") or "<unnamed>",
        "type": value.get("type"),
        "level": value.get("level"),
        "status_message_present": bool(value.get("status_message")),
        "start_time": value.get("start_time"),
        "end_time": value.get("end_time"),
        "completion_start_time": value.get("completion_start_time"),
        "model": value.get("model"),
        "metadata": metadata,
        "redacted_fields": sorted(set(redacted_fields)),
        "input": "[REDACTED]" if value.get("input") is not None else None,
        "output": "[REDACTED]" if value.get("output") is not None else None,
    }
    usage = _numeric_dict(value.get("usage_details") or value.get("usage"))
    if usage:
        observation["usage"] = usage
    return observation, usage


def sanitize_score(raw: Any) -> dict[str, Any]:
    value = _jsonable(raw)
    if not isinstance(value, dict):
        return {"_invalid_score": True}
    score_value = value.get("value")
    if isinstance(score_value, str):
        if not re.fullmatch(r"[A-Za-z0-9_.:/+-]{1,64}", score_value):
            score_value = "[REDACTED]"
    elif not isinstance(score_value, (int, float, bool)) and score_value is not None:
        score_value = "[REDACTED]"
    result: dict[str, Any] = {
        "id": value.get("id"),
        "trace_id": value.get("trace_id"),
        "observation_id": value.get("observation_id"),
        "name": value.get("name"),
        "data_type": value.get("data_type"),
        "value": score_value,
        "source": value.get("source"),
        "timestamp": value.get("timestamp"),
    }
    if value.get("comment") is not None:
        result["comment"] = "[REDACTED]"
    if value.get("metadata") is not None:
        result["metadata"] = "[REDACTED]"
    return result


def normalize_trace_record(
    trace_id: str,
    raw_record: dict[str, Any] | None,
    salt: bytes,
    *,
    error_type: str | None = None,
) -> dict[str, Any]:
    if error_type:
        return {
            "schema_version": "phase2-langfuse-trace-v1",
            "trace_id": trace_id,
            "status": "error",
            "error_type": error_type,
            "metadata": {},
            "spans": [],
            "scores": [],
            "usage": {},
        }
    raw_record = raw_record or {}
    observations = raw_record.get("observations")
    if observations is None:
        observations = raw_record.get("spans", [])
    if not isinstance(observations, list):
        observations = [observations] if observations else []

    sanitized_spans: list[dict[str, Any]] = []
    usage_totals: dict[str, float] = {}
    root_metadata: dict[str, Any] = {}
    root_redacted: list[str] = []
    for observation in observations:
        span, usage = sanitize_observation(observation, salt)
        sanitized_spans.append(span)
        for key, value in usage.items():
            usage_totals[key] = round(usage_totals.get(key, 0.0) + value, 6)
        raw_observation = _jsonable(observation)
        if isinstance(raw_observation, dict) and (
            raw_observation.get("is_root") is True
            or raw_observation.get("parent_observation_id") is None
            and raw_observation.get("name") == "chat-answer"
        ):
            root_metadata = span["metadata"]
            root_redacted = span["redacted_fields"]

    raw_scores = raw_record.get("scores", [])
    if raw_scores is None:
        raw_scores = []
    if not isinstance(raw_scores, list):
        raw_scores = [raw_scores]
    scores = [sanitize_score(score) for score in raw_scores]

    return {
        "schema_version": "phase2-langfuse-trace-v1",
        "trace_id": trace_id,
        "status": "found" if sanitized_spans else "missing",
        "metadata": root_metadata,
        "metadata_redacted_fields": root_redacted,
        "spans": sanitized_spans,
        "scores": scores,
        "usage": usage_totals,
    }


def load_fixture(path: Path, salt: bytes) -> list[dict[str, Any]]:
    fixture = json.loads(path.read_text(encoding="utf-8"))
    records = fixture.get("records", []) if isinstance(fixture, dict) else []
    normalized = []
    for record in records:
        if not isinstance(record, dict) or not str(record.get("trace_id", "")).strip():
            raise ValueError("fixture record requires trace_id")
        trace_id = str(record["trace_id"]).strip()
        normalized.append(normalize_trace_record(trace_id, record, salt))
    return normalized


def _page_items(response: Any) -> tuple[list[Any], str | None]:
    value = _jsonable(response)
    if isinstance(value, dict):
        data = value.get("data", [])
        meta = value.get("meta") if isinstance(value.get("meta"), dict) else {}
        cursor = (
            value.get("next_cursor")
            or value.get("cursor")
            or meta.get("next_cursor")
            or meta.get("cursor")
        )
        return (data if isinstance(data, list) else []), (
            str(cursor) if cursor else None
        )
    if isinstance(value, list):
        return value, None
    return [], None


OBSERVATION_EXPORT_FIELDS = (
    "core,basic,time,io,metadata,model,usage,prompt,metrics,trace_context"
)


def _fetch_paginated(
    method: Any, trace_id: str, *, fields: str | None = None
) -> list[Any]:
    items: list[Any] = []
    cursor: str | None = None
    for _ in range(100):
        kwargs: dict[str, Any] = {"trace_id": trace_id, "limit": 100}
        if fields:
            kwargs["fields"] = fields
        if cursor:
            kwargs["cursor"] = cursor
        page, cursor = _page_items(method(**kwargs))
        items.extend(page)
        if not cursor:
            break
    return items


def fetch_trace_with_client(
    client: Any, trace_id: str, salt: bytes
) -> dict[str, Any]:
    try:
        observations = _fetch_paginated(
            client.api.observations.get_many,
            trace_id,
            fields=OBSERVATION_EXPORT_FIELDS,
        )
        scores = _fetch_paginated(client.api.scores.get_many, trace_id)
    except Exception as exc:  # noqa: BLE001
        # Exception messages may contain request URLs or authorization state.
        return normalize_trace_record(
            trace_id, None, salt, error_type=type(exc).__name__
        )
    return normalize_trace_record(
        trace_id,
        {"observations": observations, "scores": scores},
        salt,
    )


def _network_client():
    from langfuse import Langfuse

    from config.settings import settings

    required = {
        "host": settings.LANGFUSE_HOST,
        "public_key": settings.LANGFUSE_PUBLIC_KEY,
        "secret_key": settings.LANGFUSE_SECRET_KEY,
    }
    for name, value in required.items():
        if not value or "replace-with" in str(value).lower() or "{{" in str(value):
            raise RuntimeError(f"Langfuse configuration missing: {name}")
    return Langfuse(
        host=settings.LANGFUSE_HOST,
        public_key=settings.LANGFUSE_PUBLIC_KEY,
        secret_key=settings.LANGFUSE_SECRET_KEY,
        tracing_enabled=False,
        debug=False,
    )


def build_report(records: list[dict[str, Any]], mode: str) -> dict[str, Any]:
    counts = Counter(record["status"] for record in records)
    incomplete = bool(counts["missing"] or counts["error"])
    return {
        "schema_version": "phase2-langfuse-export-report-v1",
        "executed_at": _utc_now(),
        "mode": mode,
        "read_only": True,
        "complete": not incomplete,
        "counts": {
            "requested": len(records),
            "found": counts["found"],
            "missing": counts["missing"],
            "error": counts["error"],
        },
        "records": records,
    }


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# Phase 2 Langfuse 只读脱敏导出",
        "",
        f"- 模式：`{report['mode']}`",
        f"- 完整：`{'是' if report['complete'] else '否'}`",
        f"- requested / found / missing / error：`{report['counts']['requested']}` / "
        f"`{report['counts']['found']}` / `{report['counts']['missing']}` / "
        f"`{report['counts']['error']}`",
        "",
        "| trace_id | 状态 | spans | scores | usage keys |",
        "|---|---|---:|---:|---:|",
    ]
    for record in report["records"]:
        lines.append(
            f"| `{record['trace_id']}` | `{record['status']}` | "
            f"{len(record.get('spans', []))} | {len(record.get('scores', []))} | "
            f"{len(record.get('usage', {}))} |"
        )
    lines.extend(
        [
            "",
            "> 原始 trace input/output、score comment/metadata、cookie、凭据与 "
            "account_id 不导出；user/session 标识只在单次导出内做 HMAC 伪匿名化。"
            "缺失或错误的 trace 计入 incomplete，不显示为成功。",
            "",
        ]
    )
    return "\n".join(lines)


def write_outputs(output_dir: Path, report: dict[str, Any]) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "langfuse_traces.jsonl").write_text(
        "".join(
            json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n"
            for record in report["records"]
        ),
        encoding="utf-8",
    )
    (output_dir / "langfuse_export_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (output_dir / "langfuse_export_report.md").write_text(
        render_markdown(report), encoding="utf-8"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Read-only Langfuse trace export. Defaults to validation/dry-run; "
            "--run is required for any real API read."
        )
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run", action="store_true", help="Validate only (default); no SDK/network call"
    )
    mode.add_argument(
        "--run",
        action="store_true",
        help="Read explicitly selected traces from configured Langfuse; never writes back",
    )
    parser.add_argument(
        "--report", action="append", default=[], help="Run/report JSON or JSONL containing trace_id values"
    )
    parser.add_argument(
        "--trace-file", help="JSON/JSONL list containing trace_id values"
    )
    parser.add_argument(
        "--trace-id", action="append", default=[], help="Explicit trace_id (repeatable)"
    )
    parser.add_argument(
        "--fixture",
        help="Safe offline fixture; cannot be combined with --run or live trace sources",
    )
    parser.add_argument(
        "--run-id", default=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    )
    parser.add_argument(
        "--output-dir",
        help=(
            "Run-specific output under eval/phase2/reports/langfuse; defaults to "
            "reports/langfuse/<run-id>"
        ),
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Allow an explicit non-empty output directory under the new report root",
    )
    args = parser.parse_args(argv)

    fixture_path = Path(args.fixture).expanduser().resolve() if args.fixture else None
    live_sources_present = bool(args.report or args.trace_file or args.trace_id)
    if fixture_path and (args.run or live_sources_present):
        parser.error("--fixture is an isolated offline mode and cannot be mixed with --run or live trace sources")
    if args.run and not (args.report or args.trace_file or args.trace_id):
        parser.error("--run requires --report, --trace-file, or --trace-id")

    data_validation = validate_all()
    if not data_validation["ok"]:
        print("Phase 2 data validation failed; run validate_data.py for details", file=sys.stderr)
        return 2

    trace_ids: list[str] = []
    if not fixture_path:
        file_ids = list(args.trace_id)
        source_paths = [Path(item).expanduser().resolve() for item in args.report]
        if args.trace_file:
            source_paths.append(Path(args.trace_file).expanduser().resolve())
        for path in source_paths:
            for trace_id in load_trace_ids_from_file(path):
                if trace_id not in file_ids:
                    file_ids.append(trace_id)
        trace_ids = [item.strip() for item in file_ids if item and item.strip()]
        if args.run and not trace_ids:
            print("No trace_id values were found in the selected source files", file=sys.stderr)
            return 2

    dry_plan = {
        "mode": "fixture" if fixture_path else ("run" if args.run else "dry-run"),
        "executed": False,
        "external_calls_allowed": bool(args.run),
        "trace_ids": trace_ids,
        "fixture": str(fixture_path.relative_to(REPO_ROOT))
        if fixture_path and _is_under(fixture_path, REPO_ROOT)
        else (str(fixture_path) if fixture_path else None),
    }
    if not args.run and not (fixture_path and args.output_dir):
        if fixture_path:
            try:
                fixture_records = load_fixture(fixture_path, os.urandom(32))
                fixture_report = build_report(fixture_records, "fixture-dry-run")
                dry_plan["fixture_validation"] = {
                    "complete": fixture_report["complete"],
                    "counts": fixture_report["counts"],
                }
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                print(f"Fixture load failed ({type(exc).__name__})", file=sys.stderr)
                return 2
        print(json.dumps(dry_plan, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    try:
        output_dir = resolve_output_dir(
            args.output_dir, args.run_id, overwrite=args.overwrite
        )
    except (ValueError, FileExistsError) as exc:
        print(str(exc), file=sys.stderr)
        return 2

    salt = os.urandom(32)
    if fixture_path:
        try:
            records = load_fixture(fixture_path, salt)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            print(f"Fixture load failed ({type(exc).__name__})", file=sys.stderr)
            return 2
        report = build_report(records, "fixture")
    else:
        try:
            client = _network_client()
        except Exception as exc:  # noqa: BLE001
            print(f"Langfuse client setup failed ({type(exc).__name__})", file=sys.stderr)
            return 2
        records = [
            fetch_trace_with_client(client, trace_id, salt)
            for trace_id in trace_ids
        ]
        report = build_report(records, "network-read-only")

    write_outputs(output_dir, report)
    summary = {
        "complete": report["complete"],
        "counts": report["counts"],
        "output_dir": str(output_dir.relative_to(REPO_ROOT)),
    }
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    # A missing/error trace is persisted as evidence, but the process is not
    # marked successful ("green") when the selected export is incomplete.
    return 0 if report["complete"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
