"""Import workflow (Worker A): MinerU parse → clean → metadata → chunk → embed → index.

Public API lives in :mod:`processor.import_processor.service`; it is re-exported
lazily here so importing submodules (e.g. nodes in unit tests) stays lightweight.
"""

from __future__ import annotations

__all__ = ["ImportResult", "run_import", "delete_document", "ensure_collection"]


def __getattr__(name: str):
    if name in __all__:
        from processor.import_processor import service

        return getattr(service, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
