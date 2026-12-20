import time
from datetime import UTC, datetime

import pytest

from app.stream_manager import RadioStreamManager


@pytest.fixture(autouse=True)
def utc_container(monkeypatch):
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def utc(hms: str) -> datetime:
    h, m, s = (int(x) for x in hms.split(":"))
    return datetime(2026, 12, 20, h, m, s, tzinfo=UTC)


@pytest.mark.parametrize(
    ("instant", "expected"),
    [("09:53:59", False), ("09:54:00", True), ("11:12:59", True), ("11:13:00", False)],
)
def test_commercial_window_follows_amsterdam_minutes(instant, expected):
    assert RadioStreamManager._is_commercial_window(utc(instant)) is expected


@pytest.mark.parametrize(
    ("instant", "expected"),
    [("10:57:59", False), ("10:58:00", True), ("11:02:59", True), ("11:03:00", False)],
)
def test_news_window_follows_amsterdam_minutes(instant, expected):
    assert RadioStreamManager._is_top_of_hour_news_window(utc(instant)) is expected


@pytest.mark.parametrize(("instant", "expected"), [("04:59:30", 0.5), ("05:00:00", 0.37)])
def test_threshold_switches_at_0600_amsterdam(monkeypatch, instant, expected):
    monkeypatch.setenv("PORT", "8000")
    manager = RadioStreamManager()
    manager.config["intro_threshold"] = 0.45
    assert manager._effective_intro_threshold(utc(instant)) == pytest.approx(expected)


@pytest.mark.parametrize(("env", "expected"), [("8001", 8001), (None, 8000)])
def test_server_port_reads_port_env(monkeypatch, env, expected):
    if env is None:
        monkeypatch.delenv("PORT", raising=False)
    else:
        monkeypatch.setenv("PORT", env)
    assert RadioStreamManager().server_port == expected
