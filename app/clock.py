from __future__ import annotations

import logging
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

logger = logging.getLogger(__name__)



def _load_amsterdam() -> ZoneInfo | None:
    try:
        return ZoneInfo("Europe/Amsterdam")
    except ZoneInfoNotFoundError:
        logger.warning("Tijdzonegegevens ontbreken (installeer tzdata); lokale tijd wordt gebruikt")
        return None


AMSTERDAM = _load_amsterdam()


def now_local() -> datetime:
    """Current time in Amsterdam, independent of the container's TZ."""
    return datetime.now(AMSTERDAM) if AMSTERDAM else datetime.now().astimezone()


def to_local(dt: datetime) -> datetime:
    """Convert an aware datetime to Amsterdam; a naive one is taken as already Amsterdam-local."""
    if AMSTERDAM is None:
        return dt.astimezone()
    if dt.tzinfo is None:
        return dt.replace(tzinfo=AMSTERDAM)
    return dt.astimezone(AMSTERDAM)
