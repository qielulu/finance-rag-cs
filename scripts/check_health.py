"""Ping the /api/health endpoints of both services.

Usage:  uv run python scripts/check_health.py [--import-url URL] [--query-url URL]
Exit code 0 if both healthy, 1 otherwise.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import httpx  # noqa: E402

from config.settings import settings  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Check FinRAG CS service health")
    parser.add_argument("--import-url", default=settings.IMPORT_BASE_URL.rstrip("/"))
    parser.add_argument("--query-url", default=settings.RETRIEVAL_BASE_URL.rstrip("/"))
    args = parser.parse_args()

    ok = True
    for label, base in (("import", args.import_url), ("query", args.query_url)):
        url = f"{base}/api/health"
        try:
            resp = httpx.get(url, timeout=3.0)
            body = resp.text.strip()
            healthy = resp.status_code == 200 and '"ok"' in body
            print(f"[{'OK  ' if healthy else 'FAIL'}] {label}: {url} -> {resp.status_code} {body}")
            ok = ok and healthy
        except Exception as exc:  # noqa: BLE001
            print(f"[FAIL] {label}: {url} -> {type(exc).__name__}: {exc}")
            ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
