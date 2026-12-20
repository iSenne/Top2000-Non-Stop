import time
from datetime import UTC, datetime
from zoneinfo import ZoneInfoNotFoundError

import pytest

from app import clock
from app.config import ConfigError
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
def test_commercial_window_boundaries_follow_amsterdam_minutes(instant, expected):
    assert RadioStreamManager._is_commercial_window(utc(instant)) is expected


@pytest.mark.parametrize(
    ("instant", "expected"),
    [("10:57:59", False), ("10:58:00", True), ("11:02:59", True), ("11:03:00", False)],
)
def test_news_window_boundaries_follow_amsterdam_minutes(instant, expected):
    assert RadioStreamManager._is_top_of_hour_news_window(utc(instant)) is expected


@pytest.mark.parametrize(("instant", "expected"), [("04:59:30", 0.5), ("05:00:00", 0.37)])
def test_threshold_switches_at_0600_amsterdam(monkeypatch, instant, expected):
    monkeypatch.setenv("PORT", "8000")
    manager = RadioStreamManager()
    manager.config["intro_threshold"] = 0.45
    assert manager._effective_intro_threshold(utc(instant)) == pytest.approx(expected)


def test_to_local_takes_a_naive_datetime_as_amsterdam():
    result = clock.to_local(datetime(2026, 12, 20, 10, 58, 0))
    assert result.utcoffset().total_seconds() == 3600
    assert (result.hour, result.minute) == (10, 58)
    assert clock.to_local(utc("09:58:00")).hour == 10


def test_now_local_is_amsterdam_whatever_the_container_tz():
    now = clock.now_local()
    assert now.tzinfo is clock.AMSTERDAM
    assert now.utcoffset() == now.astimezone(clock.AMSTERDAM).utcoffset()


def test_missing_tzdata_falls_back_to_local_time_with_one_warning(monkeypatch, caplog):
    def missing(_name):
        raise ZoneInfoNotFoundError("Europe/Amsterdam")

    monkeypatch.setattr(clock, "ZoneInfo", missing)
    with caplog.at_level("WARNING", logger="app.clock"):
        assert clock._load_amsterdam() is None
    assert [r.getMessage() for r in caplog.records] == [
        "Tijdzonegegevens ontbreken (installeer tzdata); lokale tijd wordt gebruikt"
    ]
    monkeypatch.setattr(clock, "AMSTERDAM", None)
    assert clock.now_local().tzinfo is not None
    assert clock.to_local(utc("09:58:00")).utcoffset() is not None
    assert clock.to_local(datetime(2026, 12, 20, 10, 58)).tzinfo is not None


@pytest.mark.parametrize(
    ("env", "expected"), [("8001", 8001), (None, 8000), ("", 8000), ("  ", 8000)]
)
def test_server_port_reads_port_env(monkeypatch, env, expected):
    if env is None:
        monkeypatch.delenv("PORT", raising=False)
    else:
        monkeypatch.setenv("PORT", env)
    assert RadioStreamManager().server_port == expected


@pytest.mark.parametrize("env", ["abc", "80.5", "0", "70000"])
def test_invalid_port_is_a_config_error(monkeypatch, env):
    monkeypatch.setenv("PORT", env)
    with pytest.raises(ConfigError, match="Ongeldige waarde voor PORT"):
        RadioStreamManager()
