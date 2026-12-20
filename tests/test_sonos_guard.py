"""Leave the speaker alone after a user intervention; always start inactive (spec §5)."""

import asyncio
import time
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app import config, sonos_controller
from app.sonos_controller import SonosController
from app.sonos_guard import PlayerSnapshot, SonosGuard, Verdict
from app.stream_manager import RadioStreamManager
from tests.test_fades import fake_controller

OUR_STREAM = "x-rincon-mp3radio://10.0.0.5:8000/api/radio-stream?sonos=1"
DIRECT_STREAM = "x-rincon-mp3radio://icecast.omroep.nl/radio2-bb-mp3"
NOW = 1000.0
# Shapes read from real speakers (ids and addresses replaced).
PLAYLIST_TRACK = "x-sonos-spotify:spotify%3atrack%3aTRACKID?sid=9&flags=8232&sn=2"
PLAYLIST_QUEUE = "x-rincon-queue:RINCON_X#0"
OUR_STREAM_AS_REPORTED = "x-rincon-mp3radio://http://192.0.2.5:8001/api/radio-stream?sonos=1"
OUR_STREAM_MEDIA = "x-rincon-mp3radio://192.0.2.5:8001/api/radio-stream?sonos=1"
TV_INPUT = "x-sonos-htastream:RINCON_X:spdif"
DIRECT_STREAM_AS_REPORTED = "x-rincon-mp3radio://https://icecast.omroep.nl/radio2-bb-mp3"
FAVORITE_CONTAINER = "x-rincon-cpcontainer:1006206cspotify%3aplaylist%3aabc"


def snap(state, track="", media=None, reachable=True):
    """media defaults to the track URI, as for a radio stream or a line input."""
    return PlayerSnapshot(reachable=reachable, state=state, track_uri=track, media_uri=track if media is None else media)


@pytest.mark.parametrize(
    ("snapshot", "since_own_switch", "live", "own_uri", "expected"),
    [
        (snap("PAUSED_PLAYBACK", OUR_STREAM), 100.0, True, "", Verdict.USER_INTERVENED),
        (snap("PLAYING", "x-sonos-spotify:spotify%3atrack%3aabc"), 100.0, True, "", Verdict.USER_INTERVENED),
        (snap("PLAYING", OUR_STREAM), 100.0, True, "", Verdict.OK),
        (snap("PLAYING", "x-rincon-queue:RINCON_X#0"), 100.0, True, "", Verdict.OK),
        (snap("PLAYING", DIRECT_STREAM), 100.0, True, DIRECT_STREAM, Verdict.OK),
        (snap("PLAYING", DIRECT_STREAM), 100.0, True, "", Verdict.USER_INTERVENED),
        (snap("STOPPED"), 5.0, True, "", Verdict.OK),
        (snap("STOPPED"), 100.0, False, "", Verdict.OK),
        (snap("STOPPED"), 25.0, True, "", Verdict.USER_INTERVENED),
        (snap("STOPPED"), 20.0, True, "", Verdict.USER_INTERVENED),
        (snap("TRANSITIONING"), 100.0, True, "", Verdict.OK),
        (snap("", reachable=False), 100.0, True, "", Verdict.UNREACHABLE),
        (snap("PLAYING", PLAYLIST_TRACK, PLAYLIST_QUEUE), 100.0, True, "", Verdict.OK),
        (snap("PLAYING", PLAYLIST_TRACK, ""), 100.0, True, "", Verdict.USER_INTERVENED),
        (snap("PLAYING", PLAYLIST_TRACK, FAVORITE_CONTAINER), 100.0, True, FAVORITE_CONTAINER, Verdict.OK),
        (snap("PLAYING", OUR_STREAM_AS_REPORTED, OUR_STREAM_MEDIA), 100.0, True, "", Verdict.OK),
        (snap("PLAYING", TV_INPUT), 100.0, True, "", Verdict.USER_INTERVENED),
        (snap("PLAYING", TV_INPUT), 100.0, True, DIRECT_STREAM, Verdict.USER_INTERVENED),
        (snap("PLAYING", DIRECT_STREAM_AS_REPORTED), 100.0, True, DIRECT_STREAM, Verdict.OK),
        (snap("PLAYING", DIRECT_STREAM), 100.0, True, DIRECT_STREAM_AS_REPORTED, Verdict.OK),
        (snap("PLAYING", "", DIRECT_STREAM_AS_REPORTED), 100.0, True, DIRECT_STREAM, Verdict.OK),
    ],
)
def test_decide(snapshot, since_own_switch, live, own_uri, expected):
    verdict = SonosGuard().decide(
        snapshot, now=NOW, last_own_switch_at=NOW - since_own_switch, stream_live=live, own_uri=own_uri
    )
    assert verdict is expected


def test_snapshot_reads_the_group_coordinator(monkeypatch):
    coordinator = SimpleNamespace(
        get_current_transport_info=lambda: {"current_transport_state": "PAUSED_PLAYBACK"},
        get_current_track_info=lambda: {"uri": PLAYLIST_TRACK},
        get_current_media_info=lambda: {"uri": PLAYLIST_QUEUE},
    )

    def member_must_not_be_read():
        raise AssertionError("read the group member instead of its coordinator")

    member = SimpleNamespace(
        group=SimpleNamespace(coordinator=coordinator),
        get_current_transport_info=member_must_not_be_read,
        get_current_track_info=member_must_not_be_read,
    )
    monkeypatch.setattr(sonos_controller.soco, "SoCo", lambda ip: member)
    assert SonosController().get_transport_snapshot("192.0.2.2") == PlayerSnapshot(
        True, "PAUSED_PLAYBACK", track_uri=PLAYLIST_TRACK, media_uri=PLAYLIST_QUEUE
    )


def test_our_playlist_read_from_the_speaker_is_ours(monkeypatch):
    coordinator = SimpleNamespace(
        get_current_transport_info=lambda: {"current_transport_state": "PLAYING"},
        get_current_track_info=lambda: {"uri": PLAYLIST_TRACK},
        get_current_media_info=lambda: {"uri": PLAYLIST_QUEUE},
    )
    monkeypatch.setattr(sonos_controller.soco, "SoCo", lambda ip: SimpleNamespace(group=SimpleNamespace(coordinator=coordinator)))
    snapshot = SonosController().get_transport_snapshot("192.0.2.2")
    assert SonosGuard().decide(snapshot, now=NOW, last_own_switch_at=0.0, stream_live=True) is Verdict.OK


def _refuse(*args):
    raise OSError("no route to host")


@pytest.mark.parametrize("failing", ["SoCo", "get_current_track_info", "get_current_media_info"])
def test_snapshot_is_unreachable_on_any_error(monkeypatch, failing):
    reads = {
        "get_current_transport_info": lambda: {"current_transport_state": "PLAYING"},
        "get_current_track_info": lambda: {"uri": PLAYLIST_TRACK},
        "get_current_media_info": lambda: {"uri": PLAYLIST_QUEUE},
    }
    if failing in reads:
        reads[failing] = _refuse
    coordinator = SimpleNamespace(**reads)
    member = SimpleNamespace(group=SimpleNamespace(coordinator=coordinator))
    monkeypatch.setattr(sonos_controller.soco, "SoCo", _refuse if failing == "SoCo" else lambda ip: member)
    assert SonosController().get_transport_snapshot("192.0.2.2") == PlayerSnapshot(False, "", "", "")


def test_new_manager_starts_inactive():
    config.STORE.apply({"output_mode": "sonos", "sonos_speaker_ip": "192.0.2.10"})
    assert RadioStreamManager().sonos_active is False


class FakeSonos:
    def __init__(self, snapshot):
        self.snapshot = snapshot
        self.calls = []

    def get_transport_snapshot(self, speaker_ip):
        return self.snapshot

    def play_favorite(self, *args, **kwargs):
        self.calls.append("play_favorite")
        return {"ok": True, "speaker": "Kamer", "favorite": "Lijst", "detail": "op shuffle"}

    def play_radio(self, *args, **kwargs):
        self.calls.append("play_radio")
        return {"ok": True, "speaker": "Kamer", "uri": DIRECT_STREAM, "stream_label": "Directe stream"}


def active_manager(snapshot):
    config.STORE.apply({"output_mode": "sonos", "sonos_speaker_ip": "192.0.2.10", "sonos_favorite_title": "Lijst"})
    manager = RadioStreamManager()
    manager.sonos = FakeSonos(snapshot)
    manager.sonos_active = True
    manager.stream_status = "live"
    return manager


async def run_switch(manager, action):
    action()
    await manager._sonos_switch_task


def test_paused_speaker_at_intro_is_left_alone():
    manager = active_manager(snap("PAUSED_PLAYBACK", OUR_STREAM))
    asyncio.run(run_switch(manager, lambda: manager.simulate_detection("intro")))
    assert manager.sonos.calls == []
    assert manager.sonos_active is False
    assert manager.events[0]["message"] == "Sonos met rust gelaten: speaker gepauzeerd"


def test_unreachable_speaker_keeps_the_app_active_and_still_switches():
    manager = active_manager(snap("", reachable=False))
    asyncio.run(run_switch(manager, lambda: manager.simulate_detection("intro")))
    assert manager.sonos_active is True
    assert manager.sonos.calls == ["play_favorite"]


def test_manual_switch_is_not_guarded():
    manager = active_manager(snap("PAUSED_PLAYBACK", OUR_STREAM))
    asyncio.run(run_switch(manager, lambda: manager.set_manual_mode("manual_spotify")))
    assert manager.sonos.calls == ["play_favorite"]
    assert manager.sonos_active is True


def test_periodic_check_turns_the_app_off_on_another_source():
    manager = active_manager(snap("PLAYING", "x-sonos-spotify:spotify%3atrack%3aabc"))
    asyncio.run(manager.check_sonos_once())
    assert manager.sonos_active is False
    assert manager.events[0]["message"] == "Sonos met rust gelaten: speaker speelt iets anders"


def test_stop_shortly_after_own_switch_and_direct_stream_count_as_ours():
    manager = active_manager(snap("PLAYING", DIRECT_STREAM))

    async def scenario():
        await manager._execute_sonos_mode("radio")
        await manager.check_sonos_once()
        assert manager.sonos_active is True
        manager.sonos.snapshot = snap("STOPPED")
        await manager.check_sonos_once()

    asyncio.run(scenario())
    assert manager.sonos_active is True


def test_periodic_check_discards_a_snapshot_taken_across_an_own_switch():
    manager = active_manager(snap("PAUSED_PLAYBACK", OUR_STREAM))

    def snapshot_while_the_app_switches(speaker_ip):
        manager._last_own_switch_at = time.monotonic()
        return manager.sonos.snapshot

    manager.sonos.get_transport_snapshot = snapshot_while_the_app_switches
    asyncio.run(manager.check_sonos_once())
    assert manager.sonos_active is True


def test_periodic_check_skips_while_a_switch_is_pending():
    manager = active_manager(snap("PAUSED_PLAYBACK", OUR_STREAM))

    async def scenario():
        manager._schedule_sonos_switch("commercial", 60_000, guarded=True)
        await manager.check_sonos_once()
        assert manager.sonos_active is True
        manager._sonos_switch_task.cancel()

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("event_type", "guarded"),
    [("intro", True), ("outro", True), ("safety", True), ("force", True), ("manual", False), ("info", False)],
)
def test_only_automatic_switches_are_guarded(event_type, guarded):
    manager = active_manager(snap("PLAYING", OUR_STREAM))
    with patch.object(manager, "_schedule_sonos_switch") as sched:
        manager._switch_mode("radio", "test", event_type)
    assert sched.call_args.kwargs["guarded"] is guarded


def test_favorite_played_through_the_uri_fallback_counts_as_ours():
    favorite_uri = FAVORITE_CONTAINER
    manager = active_manager(snap("PLAYING", PLAYLIST_TRACK, favorite_uri))
    manager.sonos.play_favorite = lambda *a, **k: {
        "ok": True, "speaker": "Kamer", "favorite": "Lijst", "detail": "op shuffle", "uri": favorite_uri,
    }

    async def scenario():
        await manager._execute_sonos_mode("commercial")
        await manager.check_sonos_once()

    asyncio.run(scenario())
    assert manager.sonos_active is True


def test_play_favorite_reports_the_uri_it_played():
    ctl, _ = fake_controller()
    coord = ctl._get_coordinator_and_group("x")[0]
    fav = MagicMock(title="Lijst", resource_meta_data="")
    fav.get_uri.return_value = "x-rincon-cpcontainer:abc"
    coord.music_library.get_sonos_favorites.return_value = [fav]
    coord.avTransport.AddURIToQueue.side_effect = RuntimeError("queue not supported")
    with patch("app.sonos_controller.time.sleep"):
        assert ctl.play_favorite("192.0.2.1", "Lijst")["uri"] == "x-rincon-cpcontainer:abc"
    coord.avTransport.AddURIToQueue.side_effect = None
    coord.queue_size = 3
    with patch("app.sonos_controller.time.sleep"):
        assert ctl.play_favorite("192.0.2.1", "Lijst")["uri"] == ""
