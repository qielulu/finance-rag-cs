"""Build the pure-RAG20 evidence manifest (independent from source_locks.json).

The allowlist is the current ingested-corpus scope: all 21 items in
``data/seed/manifest.json`` minus the one summary PDF that is still not
ingested (``易方达沪深300ETF联接A-基金产品资料概要更新-20261130.pdf``), i.e.
20 documents.  Local seed file SHA-256 hashes are recorded for audit.

Usage:
  uv run --no-sync python eval/phase2/ragas20/build_manifest.py
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
PHASE2_DIR = SCRIPT_DIR.parent
REPO_ROOT = PHASE2_DIR.parents[1]
SEED_MANIFEST = REPO_ROOT / "data" / "seed" / "manifest.json"
SEED_DIR = REPO_ROOT / "data" / "seed"
OUT_PATH = SCRIPT_DIR / "manifest.json"

EXCLUDED_NOT_INGESTED = [
    "易方达沪深300ETF联接A-基金产品资料概要更新-20261130.pdf",
]
HOLDOUT_IDS = [f"P2-Q{i:03d}" for i in range(26, 41)]


TEXT_SUFFIXES = {".md", ".txt", ".json", ".jsonl", ".csv"}


def sha256_file(path: Path) -> str:
    """Canonical LF SHA-256 for tracked text; raw bytes for binary PDFs."""
    import hashlib

    data = path.read_bytes()
    if path.suffix.lower() in TEXT_SUFFIXES:
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def checkout_sha256_file(path: Path) -> str:
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    raw = SEED_MANIFEST.read_bytes()
    manifest = json.loads(raw.decode("utf-8"))
    items = manifest.get("items", [])
    if len(items) != 21:
        raise SystemExit(f"unexpected seed manifest item count: {len(items)}")

    allowlist = []
    excluded_found = []
    for item in items:
        filename = item["file"]
        if filename in EXCLUDED_NOT_INGESTED:
            excluded_found.append(filename)
            continue
        path = SEED_DIR / filename
        if not path.is_file():
            raise SystemExit(f"seed file missing: {filename}")
        entry = {
            "file": filename,
            "title": item.get("title", ""),
            "product_name": item.get("product_name", ""),
            "product_type": item.get("product_type", ""),
            "risk_level": item.get("risk_level", ""),
            "source_type": item.get("source_type", ""),
            "sha256": sha256_file(path),
        }
        checkout_sha = checkout_sha256_file(path)
        if checkout_sha != entry["sha256"]:
            entry["checkout_sha256"] = checkout_sha
        allowlist.append(entry)

    if sorted(excluded_found) != sorted(EXCLUDED_NOT_INGESTED):
        raise SystemExit("excluded document not found in seed manifest")
    if len(allowlist) != 20:
        raise SystemExit(f"allowlist must contain 20 documents, got {len(allowlist)}")

    import hashlib

    out = {
        "schema_version": "ragas20-evidence-manifest-v1",
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "purpose": "pure RAG 20-question exam evidence allowlist / hashes (independent of source_locks.json)",
        "source_corpus_manifest": "data/seed/manifest.json",
        "source_corpus_manifest_sha256": hashlib.sha256(
            raw.replace(b"\r\n", b"\n")
        ).hexdigest(),
        "ingested_document_count": len(allowlist),
        "excluded_not_ingested": list(EXCLUDED_NOT_INGESTED),
        "documents": allowlist,
        "question_ids": {
            "existing": [f"P2-Q{i:03d}" for i in range(1, 15)],
            "new": [f"P2-Q{i:03d}" for i in range(41, 47)],
            "total": 20,
        },
        "holdout": {
            "ids_reserved_not_used": HOLDOUT_IDS,
            "used": False,
            "note": (
                "Holdout IDs P2-Q026..P2-Q040 are not used; new question strings are "
                "checked not to equal any holdout question text."
            ),
        },
        "notes": [
            "Allowlist = 20 currently ingested docs: original 19 + 易方达消费行业股票A summary; "
            "易方达沪深300ETF联接A summary is NOT ingested and must not be cited.",
            "This manifest does not modify eval/phase2/source_locks.json, "
            "eval/phase2/phase2_manifest.json, or data/seed/manifest.json.",
        ],
    }
    OUT_PATH.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[ok] wrote {OUT_PATH} documents={len(allowlist)} excluded={len(EXCLUDED_NOT_INGESTED)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
