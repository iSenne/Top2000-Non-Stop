from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

AMSTERDAM = ZoneInfo("Europe/Amsterdam")


def now_local() -> datetime:
    """Current time in Amsterdam, independent of the container's TZ."""
    return datetime.now(AMSTERDAM)


def to_local(dt: datetime) -> datetime:
    """Convert an aware datetime to Amsterdam; a naive one is taken as already Amsterdam-local."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=AMSTERDAM)
    return dt.astimezone(AMSTERDAM)
