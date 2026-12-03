"""Small encoding helpers shared by repositories."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal


def ts(instant: datetime) -> str:
    if instant.tzinfo is None:
        raise ValueError("Timestamps must be timezone-aware")
    return instant.astimezone(UTC).isoformat()


def parse_ts(text: str | None) -> datetime | None:
    return datetime.fromisoformat(text) if text else None


def day(d: date) -> str:
    return d.isoformat()


def parse_day(text: str) -> date:
    return date.fromisoformat(text)


def days_to_text(days: frozenset[int]) -> str:
    return ",".join(str(d) for d in sorted(days))


def text_to_days(text: str) -> frozenset[int]:
    return frozenset(int(x) for x in text.split(",") if x != "")


def dec(value: Decimal) -> str:
    return format(value, "f")


class ConflictError(RuntimeError):
    """Optimistic version check failed: someone else changed the row first."""
