"""Parsing and formatting of StationXML dates."""

from __future__ import annotations

import contextlib
import re
from datetime import datetime, timedelta, timezone

_DATETIME_RE = re.compile(
    r"^(?P<year>-?\d{4,})-(?P<month>\d{2})-(?P<day>\d{2})"
    r"(?:T(?P<hour>\d{2}):(?P<minute>\d{2}):(?P<second>\d{2})"
    r"(?:\.(?P<fraction>\d+))?)?"
    r"(?P<offset>Z|[+-]\d{2}:\d{2})?$"
)


def parse_datetime(text: str | None) -> datetime | None:
    """Parse an ``xs:dateTime`` or ``xs:date``; a date without an offset is UTC."""
    if text is None:
        return None
    text = text.strip()
    if not text:
        return None
    match = _DATETIME_RE.match(text)
    if not match:
        raise ValueError(f"Text '{text}' could not be parsed as a date")

    microseconds = int((match.group("fraction") or "").ljust(6, "0")[:6])
    offset = match.group("offset")
    if offset is None or offset == "Z":
        tz = timezone.utc
    else:
        sign = -1 if offset[0] == "-" else 1
        hours, minutes = int(offset[1:3]), int(offset[4:6])
        tz = timezone(sign * timedelta(hours=hours, minutes=minutes))

    hour = int(match.group("hour") or 0)
    minute = int(match.group("minute") or 0)
    second = int(match.group("second") or 0)
    # 24:00:00 is midnight at the end of the day.
    end_of_day = hour == 24 and minute == second == microseconds == 0
    value = datetime(
        int(match.group("year")),
        int(match.group("month")),
        int(match.group("day")),
        0 if end_of_day else hour,
        minute,
        second,
        microseconds,
        tzinfo=tz,
    )
    if end_of_day:
        try:
            value += timedelta(days=1)
        except OverflowError as exc:
            raise ValueError(f"Text '{text}' is out of range") from exc
    return value


def to_text(value: datetime | None) -> str | None:
    """Format as ``yyyy-MM-ddTHH:mm:ss`` in UTC, or ``None``.

    A value whose UTC time is outside the ``datetime`` range keeps its own offset.
    """
    if value is None:
        return None
    with contextlib.suppress(OverflowError):
        value = value.astimezone(timezone.utc)
    return f"{value.year:04d}-{value.month:02d}-{value.day:02d}T{value:%H:%M:%S}"


def is_after(one: datetime | None, two: datetime | None) -> bool:
    """``one > two``; true when either is missing."""
    if one is None or two is None:
        return True
    return one > two


def is_before(one: datetime | None, two: datetime | None) -> bool:
    """``one < two``; true when either is missing."""
    if one is None or two is None:
        return True
    return one < two
