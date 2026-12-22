"""Internal streaming output-guard helper (O3, contract v1.6 §3.5).

Shared by the two streaming generation nodes (``f_generate`` for product_qa and
``i_general`` for general_qa / small_talk). Judge-before-emit: every arriving
piece is appended to a *candidate* copy of the whole accumulated text and
checked with the existing :func:`output_guard.inspect_output` (same function
and patterns, no new regex). On the first violation the piece is neither
appended nor emitted, the underlying stream generator is closed (close errors
swallowed) and no further chunk is read; no exception is raised. The full
accumulated text is always passed so ``_is_negated``'s 24-char prefix window is
never truncated.

Pure internal module; not part of the public API.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from .output_guard import inspect_output


@dataclass(frozen=True)
class GuardOutcome:
    """Result of consuming a stream under the incremental guard.

    ``violation`` is ``None`` when the stream completed cleanly; otherwise it is
    the ``inspect_output`` violation type and ``text`` is empty (the violating
    prefix is never kept in state / trace).
    """

    violation: str | None
    text: str
    delta_count: int


def _close_quietly(stream: Any) -> None:
    close = getattr(stream, "close", None)
    if callable(close):
        try:
            close()
        except Exception:  # noqa: BLE001 - closing must never raise
            pass


def consume_guarded(
    stream: Any,
    emit: Callable[[str], Any],
    inspect: Callable[[str], str | None] = inspect_output,
) -> GuardOutcome:
    """Consume ``stream`` piece by piece, emitting only guard-clean pieces."""
    parts: list[str] = []
    delta_count = 0
    try:
        for piece in stream:
            if not piece:
                continue
            candidate = "".join(parts) + piece
            violation = inspect(candidate)
            if violation is not None:
                _close_quietly(stream)
                return GuardOutcome(violation=violation, text="", delta_count=delta_count)
            parts.append(piece)
            delta_count += 1
            emit(piece)
    except BaseException:
        _close_quietly(stream)
        raise
    return GuardOutcome(violation=None, text="".join(parts), delta_count=delta_count)


__all__ = ["GuardOutcome", "consume_guarded"]
