"""Offline-test isolation for the import processor test subtree.

Offline tests must not depend on external configuration: even when the repository
``.env`` has real Langfuse keys, the tracer is forced into its disabled path so
``ImportResult.trace_id`` is deterministic (None). Tests that exercise the tracer
themselves monkeypatch ``observability._get_langfuse_class`` (fake SDK or raising
stub). Integration tests (``-m integration``) are left untouched.
"""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _isolate_langfuse_for_offline_tests(request, monkeypatch):
    if request.node.get_closest_marker("integration"):
        yield
        return
    from processor.import_processor import observability

    def _disabled():
        raise RuntimeError("Langfuse disabled in offline unit tests")

    monkeypatch.setattr(observability, "_get_langfuse_class", _disabled)
    yield
