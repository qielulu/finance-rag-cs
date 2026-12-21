"""Lightweight API error type rendered by the import server exception handler."""

from __future__ import annotations


class ApiError(Exception):
    """HTTP error with ``detail`` and an optional upload ``errors`` array."""

    def __init__(self, status_code: int, detail: str, errors: list[dict] | None = None):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
        self.errors = errors
