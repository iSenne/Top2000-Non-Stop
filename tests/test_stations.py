import asyncio

import pytest

from app import config
from app.config import ConfigError
from app.stations import PROFILES, profile_for, resolve_stream_url
from app.stream_manager import RadioStreamManager

RADIO2 = "https://icecast.omroep.nl/radio2-bb-mp3"
THREE_FM = "https://icecast.omroep.nl/3fm-bb-mp3"


@pytest.mark.parametrize(
    ("cfg", "expected"),
    [
        ({"station": "3fm", "stream_url": ""}, THREE_FM),
        ({"station": "3fm", "stream_url": RADIO2}, THREE_FM),
        ({"station": "radio2", "stream_url": THREE_FM}, RADIO2),
        ({"station": "3fm", "stream_url": "https://example.test/s.mp3"}, "https://example.test/s.mp3"),
    ],
)
def test_resolve_stream_url(cfg, expected):
    assert resolve_stream_url(cfg) == expected


def test_profile_for_defaults_to_radio2():
    assert profile_for({}) is PROFILES["radio2"]
    assert profile_for({"station": "3fm"}).name == "NPO 3FM"


def test_unknown_station_is_rejected_by_the_store():
    with pytest.raises(ConfigError):
        config.STORE.apply({"station": "qmusic"})


class FakeSonos:
    def __init__(self):
        self.calls = []

    def play_radio(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return {"ok": True, "speaker": "Kamer", "stream_label": "Vertraagde stream"}


async def _drain():
    others = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
    await asyncio.gather(*others, return_exceptions=True)


def test_station_switch_during_commercial_resets_break_and_plays_sonos_once(monkeypatch):
    async def scenario():
        manager = RadioStreamManager()
        manager._running = True
        manager.sonos = FakeSonos()
        manager.sonos_active = True
        manager.update_config({"output_mode": "sonos", "sonos_speaker_ip": "192.0.2.10"})
        restarts = []

        async def fake_restart():
            restarts.append(1)

        monkeypatch.setattr(manager, "restart_stream", fake_restart)

        manager.simulate_detection("intro")
        stale = manager._sonos_switch_task
        assert manager.mode == "commercial"
        manager._news_stage = "news_traffic"
        manager._outros_heard_in_break = 1
        skipped = manager.blocks_skipped

        manager.update_config({"station": "3fm"})
        await _drain()

        assert manager.mode == "radio"
        assert manager._news_stage == ""
        assert manager._outros_heard_in_break == 0
        assert manager.blocks_skipped == skipped
        assert stale.cancelled()
        assert len(restarts) == 1
        assert len(manager.sonos.calls) == 1
        assert manager.sonos.calls[0][1]["station_name"] == "NPO 3FM"
        assert manager.sonos.calls[0][0][3] == THREE_FM
        assert any(e["message"] == "Zender gewijzigd naar NPO 3FM" for e in manager.events)
        snap = manager.get_snapshot()
        assert (snap["station"], snap["station_name"]) == ("3fm", "NPO 3FM")
        assert manager.radio_now_playing["source"] == "NPO 3FM"

    asyncio.run(scenario())


def test_unchanged_station_does_not_restart(monkeypatch):
    async def scenario():
        manager = RadioStreamManager()
        manager._running = True
        restarts = []

        async def fake_restart():
            restarts.append(1)

        monkeypatch.setattr(manager, "restart_stream", fake_restart)
        manager.update_config({"delay_seconds": 5.0})
        await _drain()
        assert restarts == []

    asyncio.run(scenario())


def test_outro_message_names_the_active_station():
    config.STORE.apply({"station": "3fm"})
    manager = RadioStreamManager()
    manager.simulate_detection("intro")
    manager.simulate_detection("outro")  # news window: first of two outros
    manager.simulate_detection("outro")
    messages = [e["message"] for e in manager.events]
    assert any("NPO 3FM" in m for m in messages)
    assert not any("Radio 2" in m for m in messages)


def test_station_switch_clears_the_spot_pause_tracker(monkeypatch):
    async def scenario():
        manager = RadioStreamManager()
        manager._pause_window_60s.append((1.0, 1))
        manager._spot_pauses_60s = 3
        manager._pause_sec_start = 5.0
        manager._pause_sec_sil_ms = 400
        manager.update_config({"station": "3fm"})
        assert len(manager._pause_window_60s) == 0
        assert (manager._spot_pauses_60s, manager._pause_sec_start, manager._pause_sec_sil_ms) == (0, 0.0, 0)

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("first", "second", "restarts"),
    [("", "https://example.test/s.mp3", 1), ("https://example.test/a.mp3", "https://example.test/b.mp3", 1), ("", RADIO2, 0)],
)
def test_custom_stream_url_change_restarts_the_stream(monkeypatch, first, second, restarts):
    async def scenario():
        manager = RadioStreamManager()
        manager._running = True
        calls = []

        async def fake_restart():
            calls.append(1)

        monkeypatch.setattr(manager, "restart_stream", fake_restart)
        manager.update_config({"stream_url": first})
        await _drain()
        calls.clear()
        manager.update_config({"stream_url": second})
        await _drain()
        assert len(calls) == restarts

    asyncio.run(scenario())
