"""Break logic on synthetic 1 Hz score streams: the news window per station (A)."""

from datetime import datetime, timedelta

import pytest

from app import config
from app.stream_manager import RadioStreamManager
from tests.replay import feed, station_config

BACKGROUND = {
    "intro": 0.05,
    "intro_full": 0.05,
    "intro_core": 0.0,
    "outro": 0.05,
    "audio": 0.5,
    "min_rms": 0.05,
    "silence_ms": 0,
    "flux": 8.0,
    "crest": 3.0,
}
BLOCK_INTRO = {"intro": 0.6, "intro_full": 0.6}


def at(hms: str) -> datetime:
    return datetime.fromisoformat(f"2026-12-20T{hms}+01:00")


def run_stream(station: str, start: str, end: str, spikes: dict[str, dict], **cfg) -> tuple[RadioStreamManager, list]:
    """Feed a 1 Hz background stream with score spikes at the given local times."""
    config.STORE.apply({**station_config(station), **cfg})
    manager = RadioStreamManager()
    lines = []
    dt = at(start)
    while dt <= at(end):
        lines.append({**BACKGROUND, "ts": dt.isoformat(), **spikes.get(dt.strftime("%H:%M:%S"), {})})
        dt += timedelta(seconds=1)
    # The origin lies a minute before the stream, so the first line is past the intro cooldown.
    events = feed(manager, lines, origin=at(start) - timedelta(minutes=1))
    return manager, events


@pytest.mark.parametrize(
    ("station", "cfg", "outro_at", "expected_state"),
    [
        ("3fm", {}, "14:03:30", ("commercial", "news_traffic")),
        ("radio2", {}, "14:03:30", ("radio", "")),
        ("3fm", {"news_window_end_minute": 3}, "14:03:30", ("commercial", "news_traffic")),
        ("3fm", {"news_window_end_minute": 3}, "14:04:01", ("radio", "")),
    ],
)
def test_news_window_end_follows_profile_or_config(station, cfg, outro_at, expected_state):
    manager, events = run_stream(
        station, "13:56:30", "14:04:10", {"13:57:00": BLOCK_INTRO, outro_at: {"outro": 0.6}}, **cfg
    )

    assert (manager.mode, manager._news_stage) == expected_state
    assert (events[-1]["ts"], events[-1]["event"]) == (at(outro_at), "outro")


def test_outro_outside_the_window_names_the_effective_window_end():
    manager, events = run_stream("3fm", "13:56:30", "14:05:10", {"13:57:00": BLOCK_INTRO, "14:05:00": {"outro": 0.6}})

    assert manager.mode == "radio"
    assert "buiten nieuws-venster (:58-:04)" in events[-1]["message"]
