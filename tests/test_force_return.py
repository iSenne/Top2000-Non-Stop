"""Fixed return minute (force_radio_minute) and the safety timeouts of check_timers."""

from datetime import datetime, timedelta

import pytest

from app import config
from app.stream_manager import RadioStreamManager
from tests.replay import station_config
from tests.test_break_logic import BLOCK_INTRO, at, run_stream


def commercial_manager(start: datetime, **cfg) -> RadioStreamManager:
    config.STORE.apply({**station_config("radio2"), **cfg})
    manager = RadioStreamManager()
    manager._switch_mode("commercial", "test", "intro", now_override=0.0, dt_override=start)
    manager.check_timers(0.0, start)
    return manager


def tick(manager: RadioStreamManager, start: datetime, dt: datetime) -> None:
    manager.check_timers((dt - start).total_seconds(), dt)


def forces(events: list) -> list:
    return [e for e in events if e["event"] == "force"]


def test_forced_return_at_the_minute_with_a_dutch_reason():
    manager, events = run_stream("radio2", "14:54:30", "15:09:00", {"14:55:00": BLOCK_INTRO}, force_radio_minute=8, safety_timeout_minutes=0)

    assert manager.mode == "radio"
    (ev,) = forces(events)
    assert ev["ts"] == at("15:08:00")
    assert "Vast terugkeertijdstip (:08)" in ev["message"]


@pytest.mark.parametrize(
    ("cfg", "spikes", "expected_mode"),
    [
        ({"force_radio_minute": -1}, {"14:55:00": BLOCK_INTRO}, "commercial"),
        ({"force_radio_minute": 8, "safety_timeout_minutes": 0}, {"15:09:00": BLOCK_INTRO}, "commercial"),
    ],
)
def test_no_forced_return(cfg, spikes, expected_mode):
    manager, events = run_stream("radio2", "14:54:30", "15:10:00", spikes, **{"safety_timeout_minutes": 0, **cfg})

    assert manager.mode == expected_mode
    assert forces(events) == []


def test_manual_spotify_is_left_alone():
    start = at("15:00:00")
    manager = commercial_manager(start, force_radio_minute=8)
    manager._switch_mode("manual_spotify", "test", "manual", now_override=1.0, dt_override=start)
    for s in range(2, 600):
        tick(manager, start, start + timedelta(seconds=s))

    assert manager.mode == "manual_spotify"


def test_tick_gap_over_the_boundary_fires_once():
    start = at("15:07:00")
    manager = commercial_manager(start, force_radio_minute=8, safety_timeout_minutes=0)
    tick(manager, start, at("15:07:58"))
    assert manager.mode == "commercial"
    tick(manager, start, at("15:08:03"))
    assert manager.mode == "radio"
    # A new block started right after must not be hit by the old boundary.
    manager._switch_mode("commercial", "test", "intro", now_override=200.0, dt_override=at("15:08:04"))
    tick(manager, start, at("15:08:05"))
    assert manager.mode == "commercial"


def test_minute_59_fires_at_the_hour_edge_only_once():
    start = at("14:58:30")
    manager = commercial_manager(start, force_radio_minute=59, safety_timeout_minutes=0)
    modes = {}
    dt = start
    while dt <= at("15:00:30"):
        tick(manager, start, dt)
        modes[dt.strftime("%H:%M:%S")] = manager.mode
        dt += timedelta(seconds=1)

    assert modes["14:58:59"] == "commercial"
    assert modes["14:59:00"] == "radio"
    assert modes["15:00:00"] == "radio"
    assert sum(1 for e in manager.events if e["type"] == "force") == 1


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("2027-03-28T01:59:59+01:00", "2027-03-28T03:00:00+02:00"),
        ("2027-10-31T02:59:59+02:00", "2027-10-31T02:00:00+01:00"),
    ],
)
def test_dst_changeover_fires_once(before, after):
    start = datetime.fromisoformat(before) - timedelta(seconds=30)
    manager = commercial_manager(start, force_radio_minute=0, safety_timeout_minutes=0)
    tick(manager, start, datetime.fromisoformat(before))
    assert manager.mode == "commercial"
    tick(manager, start, datetime.fromisoformat(after))
    assert manager.mode == "radio"
    assert sum(1 for e in manager.events if e["type"] == "force") == 1


@pytest.mark.parametrize(
    ("block_seconds", "news", "expect_radio"),
    [(479, False, False), (480, False, True), (299, True, False), (300, True, True)],
)
def test_safety_timeouts_fire_on_the_second(block_seconds, news, expect_radio):
    start = at("15:20:00")
    manager = commercial_manager(start)
    if news:
        manager._news_stage = "news_traffic"
        manager._news_started_at = 0.0
    tick(manager, start, start + timedelta(seconds=block_seconds))

    assert (manager.mode == "radio") is expect_radio


def test_safety_timeout_zero_disables_the_block_timeout():
    start = at("15:20:00")
    manager = commercial_manager(start, safety_timeout_minutes=0)
    tick(manager, start, start + timedelta(seconds=3600))

    assert manager.mode == "commercial"
