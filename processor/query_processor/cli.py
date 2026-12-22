"""Command-line entry point for the retrieval workflow.

Usage::

    uv run python -m processor.query_processor.cli "天弘余额宝货币市场基金的管理费是多少？" \
        [--product-type 现金管理类] [--risk-level R1] [--history-file history.json] [--stream]

- default: prints the ``AnswerResult`` as JSON (``ensure_ascii=False``).
- ``--stream``: prints ``[meta]`` / delta text incrementally / ``[done]`` summary.
- ``--history-file``: JSON file containing ``[{"role": "user"|"assistant", "content": "..."}]``
  (or an object ``{"history": [...]}``), chronological order.
- Errors: ``RetrievalPipelineError`` → JSON ``{"error": {"code", "message"}}`` on
  stderr, exit code 1.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from pathlib import Path
from typing import Any, Sequence

from .errors import RetrievalPipelineError
from .service import answer_question, stream_answer

EXIT_OK = 0
EXIT_PIPELINE_ERROR = 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m processor.query_processor.cli",
        description="FinRAG CS 检索工作流 CLI（意图识别 → 改写 → 混合检索 → 精排 → 判定 → 生成 → 合规）",
    )
    parser.add_argument("question", help="用户问题（1–1000 字符）")
    parser.add_argument("--product-type", dest="product_type", default=None,
                        help="页面筛选：产品类型（现金管理类/固收类/混合类/权益类/其他）")
    parser.add_argument("--risk-level", dest="risk_level", default=None,
                        help="页面筛选：风险等级（R1/R2/R3/R4/R5/未知）")
    parser.add_argument("--history-file", dest="history_file", default=None,
                        help="历史消息 JSON 文件（[{role, content}, ...]，时间升序）")
    parser.add_argument("--stream", action="store_true", help="以流式文本模式输出 meta/stage/delta/done")
    parser.add_argument("--web-search", dest="web_search", action="store_true",
                        help="v1.5：开启联网搜索（web_search=true，仅影响 product_qa / general_qa）")
    parser.add_argument("--user-id", dest="user_id", default=None, help="可选：写入 trace metadata 的用户名")
    parser.add_argument("--conversation-id", dest="conversation_id", default=None,
                        help="可选：写入 trace metadata 的会话 ID")
    return parser


def load_history(path: str | None) -> list[dict] | None:
    if not path:
        return None
    file_path = Path(path)
    data: Any = json.loads(file_path.read_text(encoding="utf-8"))
    if isinstance(data, dict) and "history" in data:
        data = data["history"]
    if not isinstance(data, list):
        raise ValueError("history 文件内容必须是列表或 {\"history\": [...]}")
    return data


def build_filters(args: argparse.Namespace) -> dict | None:
    filters: dict[str, Any] = {}
    if args.product_type is not None:
        filters["product_type"] = args.product_type
    if args.risk_level is not None:
        filters["risk_level"] = args.risk_level
    return filters or None


def result_to_dict(result: Any) -> dict:
    return dataclasses.asdict(result)


def _run_stream(question: str, history: list[dict] | None, filters: dict | None,
                user_id: str | None, conversation_id: str | None,
                web_search: bool = False) -> int:
    saw_delta = False
    for event in stream_answer(
        question,
        history=history,
        filters=filters,
        user_id=user_id,
        conversation_id=conversation_id,
        web_search=web_search,
    ):
        kind = event.get("type")
        if kind == "meta":
            print(
                f"[meta] intent={event.get('intent')} refused={event.get('refused')} "
                f"rewritten_query={json.dumps(event.get('rewritten_query'), ensure_ascii=False)}",
                flush=True,
            )
        elif kind == "stage":
            print(f"[stage] {event.get('stage')} {event.get('message')}", flush=True)
        elif kind == "delta":
            sys.stdout.write(event.get("text") or "")
            sys.stdout.flush()
            saw_delta = True
        elif kind == "done":
            result = event["result"]
            if saw_delta:
                sys.stdout.write("\n")
            elif result.answer:
                # No delta was streamed (e.g. early exit / no-evidence): print the final answer first.
                print(result.answer, flush=True)
            print(
                f"[done] refused={result.refused} refusal_type={result.refusal_type} "
                f"intent={result.intent} source={result.answer_source} model={result.model} "
                f"citations={len(result.citations)} latency_ms={result.latency_ms} "
                f"trace_id={result.trace_id}",
                flush=True,
            )
            for citation in result.citations:
                if citation.source == "kb":
                    print(
                        f"  [{citation.index}] kb chunk_id={citation.chunk_id} "
                        f"filename={json.dumps(citation.filename, ensure_ascii=False)} "
                        f"section={json.dumps(citation.section_path, ensure_ascii=False)} "
                        f"score={float(citation.score or 0.0):.4f}",
                        flush=True,
                    )
                else:
                    print(
                        f"  [{citation.index}] {citation.source} "
                        f"title={json.dumps(citation.title, ensure_ascii=False)} "
                        f"url={citation.url} provider={citation.provider}",
                        flush=True,
                    )
    return EXIT_OK


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        history = load_history(args.history_file)
    except Exception as exc:  # noqa: BLE001 - CLI input error
        print(json.dumps({"error": {"code": "INVALID_HISTORY", "message": str(exc)}}, ensure_ascii=False),
              file=sys.stderr)
        return EXIT_PIPELINE_ERROR
    filters = build_filters(args)
    try:
        if args.stream:
            return _run_stream(
                args.question, history, filters, args.user_id, args.conversation_id,
                web_search=bool(args.web_search),
            )
        result = answer_question(
            args.question,
            history=history,
            filters=filters,
            user_id=args.user_id,
            conversation_id=args.conversation_id,
            web_search=bool(args.web_search),
        )
        print(json.dumps(result_to_dict(result), ensure_ascii=False, indent=2))
        return EXIT_OK
    except RetrievalPipelineError as exc:
        print(
            json.dumps({"error": {"code": exc.code, "message": exc.message}}, ensure_ascii=False),
            file=sys.stderr,
        )
        return EXIT_PIPELINE_ERROR


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
