"""Replay per-second detection logs through the state logic, without audio or a detector.

The log holds one peak value per second while the detector scores each audio chunk, so a replay
shows what the logic does with those scores, not what the detector hears.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

FIXTURES = Path(__file__).parent / "fixtures" / "replay"
SWITCH_EVENTS = ("intro", "outro", "safety", "force")


def load_lines(fixture: Path) -> list[dict[str, Any]]:
    with fixture.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def station_of(fixture: Path) -> str:
    return fixture.name.split("-", 1)[0]


def replay_config(fixture: Path) -> dict[str, Any]:
    return station_config(station_of(fixture))


def station_config(station: str) -> dict[str, Any]:
    """The thresholds the proef ran with on 2026-12-20."""
    return {
        "intro_threshold": 0.45,
        "outro_threshold": 0.48,
        "skip_news_and_traffic": True,
        "station": station,
        "output_mode": "browser",
    }


def to_result(line: dict[str, Any]) -> dict[str, Any]:
    return {
        "intro_score": line["intro"],
        "intro_full_score": line["intro_full"],
        "intro_core_score": line["intro_core"],
        "outro_score": line["outro"],
        "audio_level": line["audio"],
        "silence_ms": line["silence_ms"],
        "min_rms": line["min_rms"],
        "spectral_flux": line["flux"],
        "crest": line["crest"],
        "intro_name": "intro.mp4 (kern)",
        "outro_name": "outro.mp4",
    }


def replay(manager, fixture: Path) -> list[dict[str, Any]]:
    """Feed each fixture line as one detection result, then run the timers at that moment."""
    lines = load_lines(fixture)
    return feed(manager, lines, origin=datetime.fromisoformat(lines[0]["ts"]))


def feed(manager, lines: list[dict[str, Any]], origin: datetime) -> list[dict[str, Any]]:
    """Run log-shaped lines through the manager, with `t` in seconds since `origin`.

    Returns the intro/outro/safety events with the local time of the line that caused them and the
    mode and news stage right after each event.
    """
    events: list[dict[str, Any]] = []
    clock: dict[str, datetime] = {}
    original_add_event = manager._add_event

    def recording_add_event(event_type, message, score=None, jingle=None):
        entry = original_add_event(event_type, message, score=score, jingle=jingle)
        if event_type in SWITCH_EVENTS:
            events.append(
                {
                    "ts": clock["dt"],
                    "event": event_type,
                    "mode_after": manager.mode,
                    "news_stage_after": manager._news_stage,
                    "message": message,
                }
            )
        return entry

    manager._add_event = recording_add_event
    try:
        for line in lines:
            dt = datetime.fromisoformat(line["ts"])
            clock["dt"] = dt
            t = (dt - origin).total_seconds()
            manager._on_detection_result(to_result(line), now_override=t, dt_override=dt)
            manager.check_timers(t, dt)
    finally:
        del manager._add_event
    return events


def block_events(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The events from the first intro up to and including the first return to the radio."""
    out: list[dict[str, Any]] = []
    for ev in events:
        if not out and ev["event"] != "intro":
            continue
        out.append(ev)
        if ev["mode_after"] == "radio":
            break
    return out


def proef_events(fixture: Path) -> list[dict[str, Any]]:
    data = json.loads((FIXTURES / "proef-events.json").read_text(encoding="utf-8"))
    return [{**ev, "ts": datetime.fromisoformat(ev["ts"])} for ev in data[fixture.stem]]
