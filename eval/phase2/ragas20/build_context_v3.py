"""Build RAGAS20 v3 predictions with full cited-chunk contexts (read-only).

Background (Worker L diagnosis §4): the v1 collector used
``assistant_message.citations[].snippet`` as ``retrieved_contexts``.  Each
snippet is produced by ``compliance.make_snippet`` and is truncated to 200
characters + ``…``, and only chunks actually cited in the answer appear.  That
is a measurement-scope artifact for RAGAS Context Precision/Recall.

This builder reuses the existing ``pure-rag20-v1/predictions.jsonl`` predictions
(answers, citations, trace ids, latencies, etc. are NOT re-collected or
changed).  For every citation with ``source == "kb"`` that carries a
``chunk_id``, it reads the full chunk text from the read-only MongoDB
``chunks`` collection (via ``config.settings``), in citation order, and writes
those texts to ``retrieved_contexts``:

* ``context_scope = "cited_full_chunks_v3"``
* ``retrieved_contexts``: full Mongo chunk ``text`` in citation order
* ``retrieved_context_snippets``: the old v1 200-char snippet list (preserved
  for before/after comparison)
* ``retrieved_context_meta``: per-context chunk_id / doc_id / filename /
  section_path / lengths / SHA-256 / source (desensitized)
* ``context_errors``: per-row list; a missing chunk_id or missing/empty Mongo
  chunk is NEVER silently replaced by the snippet.  If any error occurs the
  builder writes ``context_errors.json`` and exits non-zero without writing
  ``predictions.jsonl``.

Metadata header decision: the canonical v3 run does NOT prepend chunk metadata
(filename/section_path/risk_level) to context text.  RAGAS reference excerpts
are chunk-body evidence; ``risk_level`` in particular can be rule-inferred at
import time (not necessarily stated in the body), so injecting it as context
text would let the judge credit non-body facts.  Metadata is recorded in
``retrieved_context_meta`` instead for audit/contrast.

Un-referenced rerank top-5 chunks are NOT included in v3: they are not stored
in the v1 prediction artifact, and retrieving them would require per-trace
Langfuse API reads/export outside this task's boundary.  The limitation is
recorded in ``meta.json`` and the report.

Usage:
  uv run --no-sync python eval/phase2/ragas20/build_context_v3.py \
    --run-id pure-rag20-v3
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

SCRIPT_DIR = Path(__file__).resolve().parent
PHASE2_DIR = SCRIPT_DIR.parent
REPO_ROOT = PHASE2_DIR.parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

RUNS_DIR = SCRIPT_DIR / "runs"
DEFAULT_SOURCE_RUN_ID = "pure-rag20-v1"
DEFAULT_RUN_ID = "pure-rag20-v3"
SOURCE_PREDICTIONS = RUNS_DIR / DEFAULT_SOURCE_RUN_ID / "predictions.jsonl"
CONTEXT_SCOPE = "cited_full_chunks_v3"
INCLUDE_METADATA_HEADER = False


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def sha256_canonical_lf(data: bytes) -> str:
    """Hash tracked text in canonical LF form (Windows checkout may use CRLF)."""
    return sha256_bytes(data.replace(b"\r\n", b"\n"))


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def snippet_contexts_from_citations(citations: list[dict[str, Any]]) -> list[str]:
    """Reproduce the v1 (exam25 collector) snippet-only context list."""
    contexts: list[str] = []
    for item in citations or []:
        if not isinstance(item, dict):
            continue
        source = str(item.get("source") or "kb")
        if source != "kb":
            continue
        snippet = str(item.get("snippet") or "").strip()
        if snippet:
            contexts.append(snippet)
    return contexts


def length_distribution(values: list[int]) -> dict[str, Any]:
    if not values:
        return {
            "count": 0,
            "total": 0,
            "mean": None,
            "p50": None,
            "p95": None,
            "min": None,
            "max": None,
        }
    ordered = sorted(int(v) for v in values)
    p95_index = max(0, math.ceil(len(ordered) * 0.95) - 1)
    return {
        "count": len(ordered),
        "total": int(sum(ordered)),
        "mean": round(sum(ordered) / len(ordered), 1),
        "p50": round(float(statistics.median(ordered)), 1),
        "p95": round(float(ordered[p95_index]), 1),
        "min": ordered[0],
        "max": ordered[-1],
    }


def build_prediction_row(
    row: dict[str, Any],
    chunk_docs: dict[str, dict[str, Any]],
    *,
    source_label: str = "mongo:chunks",
) -> dict[str, Any]:
    """Return a v3 prediction row with full cited chunk texts.

    ``chunk_docs`` maps ``chunk_id`` -> Mongo chunk document.  Missing chunks
    are recorded in ``context_errors`` and are never substituted with snippets.
    """
    citations = row.get("citations") or []
    if not isinstance(citations, list):
        citations = []
    old_snippets = list(row.get("retrieved_contexts") or [])
    contexts: list[str] = []
    metas: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    for position, citation in enumerate(citations):
        if not isinstance(citation, dict):
            continue
        source = str(citation.get("source") or "kb")
        if source != "kb":
            continue
        citation_index = citation.get("index", position + 1)
        chunk_id = str(citation.get("chunk_id") or "").strip()
        snippet = str(citation.get("snippet") or "").strip()
        if not chunk_id:
            errors.append(
                {
                    "citation_position": position,
                    "citation_index": citation_index,
                    "chunk_id": "",
                    "error": "missing_chunk_id",
                }
            )
            continue
        doc = chunk_docs.get(chunk_id)
        if doc is None:
            errors.append(
                {
                    "citation_position": position,
                    "citation_index": citation_index,
                    "chunk_id": chunk_id,
                    "error": "chunk_not_found_in_mongo",
                }
            )
            continue
        text = str(doc.get("text") or "")
        if not text.strip():
            errors.append(
                {
                    "citation_position": position,
                    "citation_index": citation_index,
                    "chunk_id": chunk_id,
                    "error": "empty_chunk_text",
                }
            )
            continue
        context_position = len(contexts)
        contexts.append(text)
        metas.append(
            {
                "context_position": context_position,
                "citation_position": position,
                "citation_index": citation_index,
                "chunk_id": chunk_id,
                "doc_id": str(doc.get("doc_id") or citation.get("doc_id") or ""),
                "filename": str(doc.get("filename") or citation.get("filename") or ""),
                "section_path": str(
                    doc.get("section_path") or citation.get("section_path") or ""
                ),
                "risk_level": str(
                    doc.get("risk_level") or citation.get("risk_level") or ""
                ),
                "product_name": str(
                    doc.get("product_name") or citation.get("product_name") or ""
                ),
                "title": str(doc.get("title") or citation.get("title") or ""),
                "chunk_index": doc.get("chunk_index"),
                "chunk_char_count": doc.get("char_count"),
                "text_length": len(text),
                "text_sha256": sha256_text(text),
                "snippet_length": len(snippet),
                "source": source_label,
                "citation_score": citation.get("score"),
                "mongo_doc_id_matches": (
                    str(doc.get("_id")) == chunk_id if doc.get("_id") is not None else None
                ),
            }
        )

    out = copy.deepcopy(row)
    out["retrieved_contexts"] = contexts
    out["retrieved_context_snippets"] = old_snippets
    out["retrieved_context_meta"] = metas
    out["retrieved_context_scope"] = CONTEXT_SCOPE
    out["retrieved_context_source"] = source_label
    out["context_errors"] = errors
    return out


def collect_kb_chunk_ids(rows: list[dict[str, Any]]) -> list[str]:
    ids: list[str] = []
    for row in rows:
        for citation in row.get("citations") or []:
            if not isinstance(citation, dict):
                continue
            if str(citation.get("source") or "kb") != "kb":
                continue
            chunk_id = str(citation.get("chunk_id") or "").strip()
            if chunk_id:
                ids.append(chunk_id)
    return ids


def connect_mongo_chunks_readonly():
    """Open a Mongo client using config.settings and return (client, chunks coll)."""
    from pymongo import MongoClient

    from config.settings import settings

    if not settings.MONGO_URL:
        raise RuntimeError("MONGO_URL is not configured")
    client = MongoClient(
        settings.MONGO_URL,
        serverSelectionTimeoutMS=5000,
        connectTimeoutMS=5000,
    )
    collection = client[settings.MONGO_DB_NAME]["chunks"]
    return client, collection


def load_chunk_docs_from_collection(
    chunk_ids: list[str], collection: Any
) -> dict[str, dict[str, Any]]:
    unique = sorted({str(cid) for cid in chunk_ids if str(cid).strip()})
    if not unique:
        return {}
    docs: dict[str, dict[str, Any]] = {}
    for doc in collection.find({"_id": {"$in": unique}}):
        docs[str(doc.get("_id"))] = doc
    return docs


def build_rows(
    source_rows: list[dict[str, Any]],
    chunk_docs: dict[str, dict[str, Any]],
    *,
    source_label: str = "mongo:chunks",
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    built: list[dict[str, Any]] = []
    global_errors: list[dict[str, Any]] = []
    for row in source_rows:
        built_row = build_prediction_row(row, chunk_docs, source_label=source_label)
        built.append(built_row)
        for error in built_row.get("context_errors") or []:
            global_errors.append({"id": str(row.get("id")), **error})
    return built, global_errors


def build_meta(
    *,
    run_id: str,
    source_path: Path,
    source_sha256: str,
    source_working_tree_sha256: str | None,
    predictions_path: Path | None,
    predictions_sha256: str | None,
    predictions_working_tree_sha256: str | None,
    rows: list[dict[str, Any]],
    source_rows: list[dict[str, Any]],
    source_label: str,
    capture_commit: str | None = None,
    created_at: str | None = None,
) -> dict[str, Any]:
    snippet_lengths: list[int] = []
    chunk_lengths: list[int] = []
    per_question: list[dict[str, Any]] = []
    chunk_id_counts: dict[str, int] = {}
    for row, source_row in zip(rows, source_rows):
        snippets = list(row.get("retrieved_context_snippets") or [])
        contexts = list(row.get("retrieved_contexts") or [])
        metas = list(row.get("retrieved_context_meta") or [])
        snippet_lens = [len(str(s)) for s in snippets]
        chunk_lens = [len(str(c)) for c in contexts]
        snippet_lengths.extend(snippet_lens)
        chunk_lengths.extend(chunk_lens)
        chunk_ids = [str(m.get("chunk_id")) for m in metas]
        for cid in chunk_ids:
            chunk_id_counts[cid] = chunk_id_counts.get(cid, 0) + 1
        per_question.append(
            {
                "id": str(row.get("id")),
                "source_prediction_id": str(source_row.get("id")),
                "citation_count": len(row.get("citations") or []),
                "context_count": len(contexts),
                "snippet_count": len(snippets),
                "snippet_lengths": snippet_lens,
                "full_chunk_lengths": chunk_lens,
                "chunk_ids": chunk_ids,
                "unique_chunk_ids": sorted(set(chunk_ids)),
                "chunk_text_sha256": [
                    str(m.get("text_sha256")) for m in metas
                ],
                "source": source_label,
                "context_errors": row.get("context_errors") or [],
            }
        )

    zero_context_ids = [
        str(row.get("id")) for row in rows if not (row.get("retrieved_contexts") or [])
    ]
    duplicate_chunk_ids = {
        cid: count for cid, count in sorted(chunk_id_counts.items()) if count > 1
    }
    return {
        "schema_version": "ragas20-context-v3-meta-v1",
        "run_id": run_id,
        "created_at": created_at
        or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "context_scope": CONTEXT_SCOPE,
        "context_scope_definition": (
            "For each v1 prediction, collected in citation order: full text of every "
            "source=kb citation's chunk_id read read-only from MongoDB chunks.text; "
            "no metadata header; cited-only (unreferenced rerank top-5 chunks not included)."
        ),
        "include_metadata_header": INCLUDE_METADATA_HEADER,
        "metadata_header_rationale": (
            "RAGAS reference excerpts are chunk-body evidence; chunk metadata such as "
            "risk_level can be rule-inferred at import time, so injecting metadata as "
            "context text could credit non-body facts. Metadata is kept in "
            "retrieved_context_meta for audit/contrast."
        ),
        "context_sources": {
            "type": "mongodb_read_only",
            "schema": "chunks",
            "id_field": "_id",
            "text_field": "text",
            "source_label": source_label,
            "writes_performed": False,
        },
        "capture_commit": capture_commit or "",
        "capture_commit_note": (
            "v1 predictions were captured at this commit and are reused unchanged; "
            "v3 only rebuilds retrieved_contexts from Mongo chunks."
        ),
        "source_predictions": {
            "run_id": DEFAULT_SOURCE_RUN_ID,
            "path": str(source_path.relative_to(REPO_ROOT)).replace("\\", "/")
            if source_path.is_relative_to(REPO_ROOT)
            else str(source_path),
            "rows": len(source_rows),
            "sha256": source_sha256,
            "sha256_canonical_lf": source_sha256,
            "working_tree_sha256": source_working_tree_sha256,
            "reused_without_recollection": True,
        },
        "predictions_file": {
            "path": str(predictions_path.relative_to(REPO_ROOT)).replace("\\", "/")
            if predictions_path is not None and predictions_path.is_relative_to(REPO_ROOT)
            else (str(predictions_path) if predictions_path is not None else None),
            "rows": len(rows),
            "sha256": predictions_sha256,
            "sha256_canonical_lf": predictions_sha256,
            "working_tree_sha256": predictions_working_tree_sha256,
        },
        "summary": {
            "exam_rows": len(rows),
            "rows_with_contexts": len(rows) - len(zero_context_ids),
            "rows_without_contexts": len(zero_context_ids),
            "zero_context_ids": zero_context_ids,
            "kb_citations_total": len(chunk_lengths),
            "contexts_total": len(chunk_lengths),
            "unique_chunk_ids_referenced": len(chunk_id_counts),
            "duplicate_chunk_ids_across_questions": duplicate_chunk_ids,
            "snippet_truncated_200_count": sum(
                1 for s in snippet_lengths if s >= 201
            ),
            "snippet_ellipsis_count": sum(
                1
                for row in rows
                for s in (row.get("retrieved_context_snippets") or [])
                if str(s).endswith("…")
            ),
            "snippet_lengths": length_distribution(snippet_lengths),
            "full_chunk_lengths": length_distribution(chunk_lengths),
            "context_errors": sum(
                len(row.get("context_errors") or []) for row in rows
            ),
        },
        "per_question": per_question,
        "limitations": [
            "Only kb citations present in the v1 answer (and their full chunks) are included; "
            "unreferenced rerank top-5 chunks are NOT included because they are not stored "
            "in predictions and would require per-trace Langfuse reads/export.",
            "P2-Q013 has zero citations in the v1 predictions (multi-product clarification "
            "shortcut) and therefore zero contexts; it is not backfilled or fabricated.",
            "v1 predictions (answers/citations/trace_id/latency) are reused unchanged; "
            "no business service call or re-collection was performed.",
        ],
        "predictions_reused_from": DEFAULT_SOURCE_RUN_ID,
        "predictions_reused": True,
        "source_predictions_sha256": source_sha256,
        "context_errors": [
            {"id": str(row.get("id")), **error}
            for row in rows
            for error in (row.get("context_errors") or [])
        ],
        "desensitized": True,
        "contains_secrets": False,
    }


def run_build(
    *,
    source_path: Path,
    output_dir: Path,
    chunk_loader: Callable[[list[str]], dict[str, dict[str, Any]]],
    source_label: str = "mongo:chunks",
    run_id: str = DEFAULT_RUN_ID,
    created_at: str | None = None,
) -> tuple[int, dict[str, Any]]:
    """Build predictions/meta under ``output_dir``; never overwrites non-empty dir."""
    if output_dir.exists() and any(output_dir.iterdir()):
        return 2, {"error": f"output directory is not empty: {output_dir}"}
    source_bytes = source_path.read_bytes()
    source_sha = sha256_canonical_lf(source_bytes)
    source_working_tree_sha = sha256_bytes(source_bytes)
    source_meta: dict[str, Any] = {}
    source_meta_path = source_path.parent / "meta.json"
    if source_meta_path.is_file():
        try:
            loaded_meta = json.loads(source_meta_path.read_text(encoding="utf-8"))
            if isinstance(loaded_meta, dict):
                source_meta = loaded_meta
        except Exception:  # noqa: BLE001
            source_meta = {}
    source_rows = [
        json.loads(line)
        for line in source_bytes.decode("utf-8").splitlines()
        if line.strip()
    ]
    chunk_ids = collect_kb_chunk_ids(source_rows)
    chunk_docs = chunk_loader(chunk_ids)
    rows, errors = build_rows(source_rows, chunk_docs, source_label=source_label)
    if errors:
        output_dir.mkdir(parents=True, exist_ok=True)
        errors_path = output_dir / "context_errors.json"
        errors_path.write_text(
            json.dumps(
                {
                    "run_id": run_id,
                    "source_predictions_sha256": source_sha,
        "source_predictions_sha256_working_tree": source_working_tree_sha,
                    "context_errors": errors,
                    "note": (
                        "Snippets were NOT silently substituted for missing full chunks; "
                        "no predictions.jsonl was written."
                    ),
                },
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
        return 2, {
            "error": "context_errors",
            "context_errors_count": len(errors),
            "context_errors_path": str(errors_path),
        }

    output_dir.mkdir(parents=True, exist_ok=True)
    predictions_path = output_dir / "predictions.jsonl"
    predictions_bytes = (
        "".join(
            json.dumps(row, ensure_ascii=False) + "\n" for row in rows
        )
    ).encode("utf-8")
    predictions_path.write_bytes(predictions_bytes)
    predictions_sha = sha256_canonical_lf(predictions_bytes)
    predictions_working_tree_sha = sha256_bytes(predictions_bytes)
    meta = build_meta(
        run_id=run_id,
        source_path=source_path,
        source_sha256=source_sha,
        source_working_tree_sha256=source_working_tree_sha,
        predictions_path=predictions_path,
        predictions_sha256=predictions_sha,
        predictions_working_tree_sha256=predictions_working_tree_sha,
        rows=rows,
        source_rows=source_rows,
        source_label=source_label,
        capture_commit=str(source_meta.get("capture_commit") or "") or None,
        created_at=created_at,
    )
    meta_path = output_dir / "meta.json"
    meta_path.write_text(
        json.dumps(meta, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return 0, {
        "run_id": run_id,
        "context_scope": CONTEXT_SCOPE,
        "predictions_jsonl": str(predictions_path),
        "predictions_sha256": predictions_sha,
        "meta_json": str(meta_path),
        "contexts_total": meta["summary"]["contexts_total"],
        "unique_chunk_ids": meta["summary"]["unique_chunk_ids_referenced"],
        "context_errors": 0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", default=DEFAULT_RUN_ID)
    parser.add_argument(
        "--source-predictions",
        default=str(SOURCE_PREDICTIONS),
        help="Read-only v1 predictions JSONL (default: pure-rag20-v1/predictions.jsonl)",
    )
    parser.add_argument(
        "--output-dir",
        help="Default: eval/phase2/ragas20/runs/<run-id>",
    )
    args = parser.parse_args(argv)

    source_path = Path(args.source_predictions).expanduser().resolve()
    output_dir = (
        Path(args.output_dir).expanduser().resolve()
        if args.output_dir
        else (RUNS_DIR / args.run_id).resolve()
    )
    if not source_path.is_file():
        print(f"[error] source predictions not found: {source_path}", file=sys.stderr)
        return 2
    if args.run_id == DEFAULT_SOURCE_RUN_ID:
        print("[error] refusing to overwrite the source run-id", file=sys.stderr)
        return 2

    from config.settings import settings

    source_label = f"mongo:{settings.MONGO_DB_NAME}.chunks"
    client = None
    try:
        client, collection = connect_mongo_chunks_readonly()

        def loader(ids: list[str]) -> dict[str, dict[str, Any]]:
            return load_chunk_docs_from_collection(ids, collection)

        code, result = run_build(
            source_path=source_path,
            output_dir=output_dir,
            chunk_loader=loader,
            source_label=source_label,
            run_id=args.run_id,
        )
    except Exception as exc:  # noqa: BLE001 - never print URLs/credentials/exception text
        print(
            f"[error] failed to read Mongo chunks or build v3 contexts ({type(exc).__name__})",
            file=sys.stderr,
        )
        return 2
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:  # noqa: BLE001
                pass

    if code != 0:
        print(json.dumps(result, ensure_ascii=False, sort_keys=True), file=sys.stderr)
        return code
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
