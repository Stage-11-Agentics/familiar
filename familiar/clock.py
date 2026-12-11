"""The server's clock for timed cards (w14): the real local time, or, for checks, a simulated one.

FAMILIAR_CLOCK (unset: the real clock) is the clock at the process's start, ISO 8601 with its offset or unix seconds,
moving on in real time from there (the app's FAMILIAR_CLOCK, read the same way). It decides only when timed cards fall
due and which local day it is for them; every time written to a file or a message stays the real one (`now_local`).
"""
from __future__ import annotations

import datetime as dt
import os
import time

_ORIGIN: tuple[float, float] | None = None   # (the simulated clock at start, the monotonic clock at start)
_READ: str | None = None


def _parse(raw: str) -> float:
    try:
        value = float(raw)
    except ValueError:
        moment = dt.datetime.fromisoformat(raw)
        if moment.tzinfo is None:
            raise ValueError(f"FAMILIAR_CLOCK must carry its UTC offset: {raw!r}") from None
        return moment.timestamp()
    try:                                              # nan, inf and seconds past any date read as numbers, not times
        dt.datetime.fromtimestamp(value)
    except (ValueError, OverflowError, OSError):
        raise ValueError(f"FAMILIAR_CLOCK is not a time: {raw!r}") from None
    return value


def _origin() -> tuple[float, float] | None:
    global _ORIGIN, _READ
    raw = (os.environ.get("FAMILIAR_CLOCK") or "").strip()
    if raw != _READ:                                  # read once per value, so the clock moves on from its first read
        origin = (_parse(raw), time.monotonic()) if raw else None   # a bad value raises again at every read
        _READ, _ORIGIN = raw, origin
    return _ORIGIN


def check() -> None:
    """Raises ValueError when FAMILIAR_CLOCK is set but cannot be read (`serve` refuses to start)."""
    _origin()


def now() -> dt.datetime:
    """The clock's local time, with its offset."""
    origin = _origin()
    if origin is None:
        return dt.datetime.now().astimezone()
    return dt.datetime.fromtimestamp(origin[0] + time.monotonic() - origin[1]).astimezone()


def today() -> str:
    """The clock's local date, YYYY-MM-DD."""
    return now().date().isoformat()


# --- the morning (w14: W14 Night's Morning Star and W14 Day's Threshold share it) -------------------------------------

MORNING = dt.time(4, 0)   # a day's morning starts here: before it, a local time is still the evening before


def day_of(at: dt.datetime) -> dt.date:
    """The day a time belongs to, in its own zone: before 04:00, the day before (the party runs late)."""
    return (at - dt.timedelta(hours=MORNING.hour, minutes=MORNING.minute)).date()


def morning(day: dt.date | str, tz: dt.tzinfo | None = None) -> dt.datetime:
    """`day` at 04:00, aware: in `tz`, else the system's local zone. A Start or resume from then on is that day's
    morning."""
    day = dt.date.fromisoformat(day) if isinstance(day, str) else day
    at = dt.datetime.combine(day, MORNING)
    return at.replace(tzinfo=tz) if tz is not None else at.astimezone()
