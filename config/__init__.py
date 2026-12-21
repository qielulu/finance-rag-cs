"""Shared configuration package (supervisor-owned)."""

from config.settings import (
    DEFAULT_DISCLAIMER_TEXT,
    DEFAULT_GENERAL_REMINDER_TEXT,
    MissingConfigError,
    settings,
)

__all__ = [
    "settings",
    "DEFAULT_DISCLAIMER_TEXT",
    "DEFAULT_GENERAL_REMINDER_TEXT",
    "MissingConfigError",
]
