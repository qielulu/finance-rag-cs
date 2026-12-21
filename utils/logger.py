"""Unified logger factory (colorlog), level from settings.LOG_LEVEL."""

from __future__ import annotations

import logging
import sys

import colorlog

from config.settings import settings

_configured = False


def _configure_root() -> None:
    global _configured
    if _configured:
        return
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(
        colorlog.ColoredFormatter(
            "%(log_color)s%(asctime)s %(levelname)-7s %(name)s:%(lineno)d%(reset)s - %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
    )
    root = logging.getLogger()
    if not root.handlers:
        root.addHandler(handler)
    root.setLevel(str(settings.LOG_LEVEL or "INFO").upper())
    _configured = True


def get_logger(name: str = "finrag") -> logging.Logger:
    _configure_root()
    logger = logging.getLogger(name)
    logger.setLevel(str(settings.LOG_LEVEL or "INFO").upper())
    return logger


__all__ = ["get_logger"]
