"""Shared pytest configuration for all test subtrees.

Worker-owned test subtrees live under:
  tests/processor/import_processor/  (Worker A)
  tests/processor/query_processor/   (Worker B)
  tests/web/import_server/           (Worker C)
  tests/web/query_server/            (Worker D)

Markers: ``integration`` = needs real infrastructure (Mongo/MinIO/Milvus/BGE/DashScope/MinerU).
Run offline tests with:  uv run pytest -m "not integration"
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture(scope="session")
def settings():
    from config.settings import settings as _settings

    return _settings
