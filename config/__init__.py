"""Shared configuration package (supervisor-owned)."""

from config.settings import settings, DEFAULT_DISCLAIMER_TEXT, MissingConfigError

__all__ = ["settings", "DEFAULT_DISCLAIMER_TEXT", "MissingConfigError"]
