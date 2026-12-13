"""The bot's notion of "today".

Live runs use the real time. Backtests set AS_OF for each question (in a context variable, so concurrent
questions each see their own date) to the moment the question opened; prompts and news search then see only
that date, which keeps the outcome out of the model's inputs.
"""

from __future__ import annotations

from contextvars import ContextVar
from datetime import UTC, datetime, tzinfo

AS_OF: ContextVar[datetime | None] = ContextVar("as_of", default=None)


def today() -> datetime:
    return AS_OF.get() or datetime.now(UTC)


class FrozenDatetime(datetime):
    """Drop-in for `datetime` in modules that call datetime.now(): returns AS_OF when it is set."""

    @classmethod
    def now(cls, tz: tzinfo | None = None) -> datetime:  # type: ignore[override]
        as_of = AS_OF.get()
        if as_of is None:
            return datetime.now(tz)
        return as_of.astimezone(tz) if tz else as_of.astimezone(UTC).replace(tzinfo=None)
