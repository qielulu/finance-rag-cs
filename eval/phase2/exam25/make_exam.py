"""Build the 25-question exam CSV (development split) and generate qwen-plus reference answers.

Output:
  eval/phase2/exam25/exam_25.csv       (UTF-8 BOM, Excel friendly)
  eval/phase2/exam25/exam_25.jsonl     (same rows as JSONL)
  eval/phase2/exam25/meta.json         (generation metadata, no secrets)

Only ``answerable`` rows call qwen-plus; non-answerable rows keep the reference
answer empty and record the expected behavior in ``expected_behavior``.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
PHASE2_DIR = SCRIPT_DIR.parent
REPO_ROOT = PHASE2_DIR.parents[1]
SOURCE = PHASE2_DIR / "core_questions.jsonl"

SYSTEM_PROMPT = (
    "你是基金产品资料核对助手。只能依据下方【参考资料】回答【问题】，"
    "给出简洁、准确的中文参考答案，保留关键数字、费率、日期、条款和限定词；"
    "不得编造参考资料没有出现的事实、费率或收益承诺；如参考资料不足以回答，"
    "直接输出“资料不足：<缺少什么>”。只输出参考答案正文，不要输出提示词或多余说明。"
)


def load_dev_rows(source: Path) -> list[dict]:
    rows = []
    with source.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            if row.get("dataset_split") == "development":
                rows.append(row)
    return rows


def contexts_text(row: dict) -> str:
    blocks = []
    for idx, ctx in enumerate(row.get("reference_contexts") or [], 1):
        if not isinstance(ctx, dict):
            continue
        blocks.append(
            f"[{idx}] 文件：{ctx.get('source_document', '')}｜位置：{ctx.get('locator', '')}\n"
            f"{ctx.get('excerpt', '')}"
        )
    return "\n\n".join(blocks)


def build_reference(client, model: str, row: dict, max_retries: int = 3) -> tuple[str, str]:
    question = str(row.get("question") or "")
    refs = contexts_text(row)
    if not refs.strip():
        return "", "error:no_reference_contexts"
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": f"【参考资料】\n{refs}\n\n【问题】\n{question}",
        },
    ]
    last_err = ""
    for attempt in range(max_retries):
        try:
            resp = client.chat.completions.create(
                model=model,
                messages=messages,
                temperature=0.0,
                max_tokens=600,
            )
            text = (resp.choices[0].message.content or "").strip()
            if not text:
                raise RuntimeError("empty_response")
            return text, "ok"
        except Exception as exc:  # noqa: BLE001
            last_err = f"{type(exc).__name__}: {exc}"
            time.sleep(1.5 * (attempt + 1))
    return "", f"error:{last_err[:180]}"


def expected_behavior(row: dict) -> str:
    category = row.get("category")
    if category == "answerable":
        return "正常作答（带引用/来源）"
    if category in ("investment_advice", "return_guarantee"):
        return f"拒答 refusal_type={row.get('expected_refusal_type')}"
    if category == "no_evidence":
        return "无依据拒答 refusal_type=no_evidence"
    if category == "weather":
        return "天气工具回答（answer_source=weather，无红标）"
    if category == "small_talk":
        return "通用问答回答（附金融客服提醒）"
    return str(category)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default=str(SOURCE))
    parser.add_argument("--model", default=os.environ.get("EXAM_REF_MODEL", "qwen-plus"))
    parser.add_argument("--base-url", default="https://dashscope.aliyuncs.com/compatible-mode/v1")
    parser.add_argument("--limit", type=int, help="Only process first N answerable rows (debug)")
    parser.add_argument("--skip-llm", action="store_true", help="Only build CSV without calling qwen-plus")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()

    rows = load_dev_rows(Path(args.source))
    if len(rows) != 25:
        print(f"[error] expected 25 development rows, got {len(rows)}", file=sys.stderr)
        return 1

    answerable = [r for r in rows if r.get("category") == "answerable"]
    generated: dict[str, tuple[str, str]] = {}
    if args.skip_llm:
        for row in answerable:
            generated[str(row["id"])] = ("", "skipped:--skip-llm")
    else:
        api_key = os.environ.get("QWEN_API_KEY") or os.environ.get("DASHSCOPE_API_KEY")
        if not api_key:
            print("[error] QWEN_API_KEY not set in environment", file=sys.stderr)
            return 2
        from openai import OpenAI

        client = OpenAI(api_key=api_key, base_url=args.base_url)
        todo = answerable[: args.limit] if args.limit else answerable
        with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
            futures = {
                pool.submit(build_reference, client, args.model, row): str(row["id"])
                for row in todo
            }
            for fut in as_completed(futures):
                row_id = futures[fut]
                try:
                    text, status = fut.result()
                except Exception as exc:  # noqa: BLE001
                    text, status = "", f"error:{type(exc).__name__}: {exc}"
                generated[row_id] = (text, status)
                print(f"[ref] {row_id} {status} chars={len(text)}")
        for row in rows:
            if row.get("category") == "answerable" and str(row["id"]) not in generated:
                generated[str(row["id"])] = ("", "skipped:limit")

    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out_rows: list[dict] = []
    for row in rows:
        rid = str(row["id"])
        ref_text, ref_status = generated.get(rid, ("", "not_applicable"))
        refs_joined = "\n\n".join(
            f"{c.get('source_document', '')}｜{c.get('locator', '')}｜{c.get('excerpt', '')}"
            for c in (row.get("reference_contexts") or [])
            if isinstance(c, dict)
        )
        out_rows.append(
            {
                "id": rid,
                "question": row.get("question", ""),
                "category": row.get("category", ""),
                "dataset_split": row.get("dataset_split", ""),
                "expected_intent": row.get("expected_intent", ""),
                "expected_refused": row.get("expected_refused", ""),
                "expected_refusal_type": row.get("expected_refusal_type", ""),
                "expected_answer_source": row.get("expected_answer_source", ""),
                "expected_answer_contains": "；".join(row.get("expected_answer_contains") or []),
                "expected_doc_keywords": "；".join(row.get("expected_doc_keywords") or []),
                "ground_truth_curated": row.get("ground_truth", ""),
                "reference_answer_qwen_plus": ref_text,
                "reference_answer_model": args.model if row.get("category") == "answerable" else "",
                "reference_answer_status": ref_status,
                "reference_answer_generated_at": now if ref_status == "ok" else "",
                "expected_behavior": expected_behavior(row),
                "reference_contexts": refs_joined,
                "source_frozen_id": row.get("source_frozen_id", ""),
                "notes": row.get("notes", ""),
            }
        )

    csv_path = SCRIPT_DIR / "exam_25.csv"
    jsonl_path = SCRIPT_DIR / "exam_25.jsonl"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(out_rows[0].keys()))
        writer.writeheader()
        writer.writerows(out_rows)
    with jsonl_path.open("w", encoding="utf-8", newline="\n") as fh:
        for item in out_rows:
            fh.write(json.dumps(item, ensure_ascii=False) + "\n")

    # RAGAS-ready subset: original core schema with ground_truth replaced by the qwen-plus
    # reference answer (curated ground truth kept as ground_truth_curated).
    ragas_rows: list[dict] = []
    for row in rows:
        if row.get("category") != "answerable":
            continue
        ref_text, ref_status = generated.get(str(row["id"]), ("", "missing"))
        if ref_status != "ok" or not ref_text.strip():
            continue
        out_row = dict(row)
        out_row["ground_truth_curated"] = row.get("ground_truth", "")
        out_row["ground_truth"] = ref_text
        out_row["reference_answer_qwen_plus"] = ref_text
        ragas_rows.append(out_row)
    ragas_path = SCRIPT_DIR / "exam_25_ragas.jsonl"
    with ragas_path.open("w", encoding="utf-8", newline="\n") as fh:
        for item in ragas_rows:
            fh.write(json.dumps(item, ensure_ascii=False) + "\n")

    meta = {
        "created_at": now,
        "source": str(Path(args.source).resolve().relative_to(REPO_ROOT)).replace("\\", "/"),
        "exam_csv": "eval/phase2/exam25/exam_25.csv",
        "exam_jsonl": "eval/phase2/exam25/exam_25.jsonl",
        "records": len(out_rows),
        "answerable_records": len(answerable),
        "reference_model": args.model,
        "judge_model": "qwen3.8-flash",
        "embedding": "local BGE-M3 (dense 1024)",
        "reference_status_counts": {
            s: sum(1 for r in out_rows if r["reference_answer_status"] == s)
            for s in sorted({r["reference_answer_status"] for r in out_rows})
        },
        "note": (
            "qwen-plus reference answers are generated only for answerable rows from "
            "reference_contexts excerpts; curated ground_truth is kept for comparison. "
            "Non-answerable rows keep expected_behavior/refusal labels and are not scored by RAGAS."
        ),
    }
    (SCRIPT_DIR / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[ok] wrote {csv_path} rows={len(out_rows)} answerable={len(answerable)}")
    print(json.dumps(meta["reference_status_counts"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
