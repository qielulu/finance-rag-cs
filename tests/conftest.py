"""Shared pytest configuration for all test subtrees.

Test subtrees mirror the source packages:
  tests/processor/import_processor/
  tests/processor/query_processor/
  tests/web/import_server/
  tests/web/query_server/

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
