from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class StationProfile:
    key: str
    name: str
    stream_url: str
    tracks_api_url: str
    news_window_end_minute: int


PROFILES: dict[str, StationProfile] = {
    "radio2": StationProfile(
        key="radio2",
        name="NPO Radio 2",
        stream_url="https://icecast.omroep.nl/radio2-bb-mp3",
        tracks_api_url="https://www.nporadio2.nl/api/tracks",
        news_window_end_minute=2,
    ),
    "3fm": StationProfile(
        key="3fm",
        name="NPO 3FM",
        stream_url="https://icecast.omroep.nl/3fm-bb-mp3",
        tracks_api_url="https://www.npo3fm.nl/api/tracks",
        news_window_end_minute=4,
    ),
}

DEFAULT_STATION = "radio2"


def profile_for(cfg: Mapping[str, Any]) -> StationProfile:
    return PROFILES.get(str(cfg.get("station") or DEFAULT_STATION), PROFILES[DEFAULT_STATION])


def resolve_stream_url(cfg: Mapping[str, Any]) -> str:
    """A stream URL that is empty or one of the profiles' own follows the active station."""
    configured = str(cfg.get("stream_url") or "").strip()
    if not configured or configured in {p.stream_url for p in PROFILES.values()}:
        return profile_for(cfg).stream_url
    return configured
