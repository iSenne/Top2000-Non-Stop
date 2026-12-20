"""Separate fade-out / fade-in durations for Sonos (spec §6)."""

import json
import logging
import os
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from app import config
from app.config import ConfigError, ConfigStore
from app.sonos_controller import SonosController
from app.stream_manager import RadioStreamManager


def make(tmp_path, saved=None):
    path = tmp_path / "config.json"
    if saved is not None:
        path.write_text(json.dumps(saved), encoding="utf-8")
    return ConfigStore(path, environ={}), path


def test_fade_defaults(tmp_path):
    store, _ = make(tmp_path)
    eff = store.effective()
    assert (eff["fade_out_seconds"], eff["fade_in_seconds"]) == (1.0, 1.0)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("fade_out_seconds", 11),
        ("fade_out_seconds", -1),
        ("fade_out_seconds", 30),
        ("fade_in_seconds", 11),
        ("fade_in_seconds", -1),
        ("force_radio_minute", 75),
    ],
)
def test_out_of_range_is_rejected_and_leaves_the_file_unchanged(tmp_path, key, value):
    store, path = make(tmp_path, {"delay_seconds": 6})
    before = path.read_bytes()
    with pytest.raises(ConfigError, match=key):
        store.apply({"delay_seconds": 7, key: value})
    assert path.read_bytes() == before


def test_old_crossfade_migrates_to_both_fades_and_keeps_them(tmp_path):
    store, path = make(tmp_path, {"crossfade_seconds": 4})
    eff = store.effective()
    assert (eff["fade_out_seconds"], eff["fade_in_seconds"]) == (2.0, 2.0)
    assert json.loads(path.read_text())["fade_out_seconds"] == 2.0

    store.apply({"fade_out_seconds": 1.0, "fade_in_seconds": 1.0})
    reloaded = ConfigStore(path, environ={})
    assert (reloaded.effective()["fade_out_seconds"], reloaded.effective()["fade_in_seconds"]) == (1.0, 1.0)
    saved = json.loads(path.read_text())
    assert saved["fade_out_seconds"] == 1.0 and saved["fade_in_seconds"] == 1.0


@pytest.mark.parametrize(("crossfade", "expected"), [(0.2, 0.3), (10, 2.5)])
def test_migration_is_clamped(tmp_path, crossfade, expected):
    store, _ = make(tmp_path, {"crossfade_seconds": crossfade})
    assert store.effective()["fade_out_seconds"] == expected


def test_no_migration_without_crossfade_or_with_fades_present(tmp_path):
    store, path = make(tmp_path, {"delay_seconds": 6})
    assert "fade_out_seconds" not in json.loads(path.read_text())
    store, path = make(tmp_path, {"crossfade_seconds": 4, "fade_out_seconds": 0.5})
    assert store.effective()["fade_out_seconds"] == 0.5
    assert "fade_in_seconds" not in json.loads(path.read_text())


@pytest.mark.parametrize(
    ("event_type", "given_ms", "expected_ms"),
    [("intro", 2000, 2500), ("outro", 3000, 2500)],
)
def test_sonos_fade_start_delay_for_detections(event_type, given_ms, expected_ms):
    config.STORE.apply({"output_mode": "sonos", "delay_seconds": 4.0, "fade_out_seconds": 1.5})
    manager = RadioStreamManager()
    manager.sonos_active = True
    with patch.object(manager, "_schedule_sonos_switch") as sched:
        manager._switch_mode("commercial", "test", event_type, fade_start_delay_ms=given_ms, detection=True)
    sched.assert_called_once_with("commercial", expected_ms, guarded=True)


def test_non_detection_switch_keeps_its_delay():
    config.STORE.apply({"output_mode": "sonos", "delay_seconds": 4.0, "fade_out_seconds": 1.5})
    manager = RadioStreamManager()
    manager.sonos_active = True
    with patch.object(manager, "_schedule_sonos_switch") as sched:
        manager._switch_mode("commercial", "test", "intro", fade_start_delay_ms=0)
    sched.assert_called_once_with("commercial", 0, guarded=True)


def test_sonos_delay_floors_at_zero():
    config.STORE.apply({"output_mode": "sonos", "delay_seconds": 1.0, "fade_out_seconds": 3.0})
    manager = RadioStreamManager()
    manager.sonos_active = True
    with patch.object(manager, "_schedule_sonos_switch") as sched:
        manager._switch_mode("radio", "test", "outro", fade_start_delay_ms=500, detection=True)
    sched.assert_called_once_with("radio", 0, guarded=True)


def test_crossfade_that_derives_the_default_writes_nothing_and_does_not_mask_env(tmp_path):
    path = tmp_path / "config.json"
    path.write_text('{"crossfade_seconds": 2.0}', encoding="utf-8")
    store = ConfigStore(path, environ={"NONSTOP_FADE_OUT_SECONDS": "1.5"})
    assert store.effective()["fade_out_seconds"] == 1.5
    assert path.read_text(encoding="utf-8") == '{"crossfade_seconds": 2.0}'


def test_simulated_intro_on_sonos_is_immediate():
    config.STORE.apply({"output_mode": "sonos", "delay_seconds": 4.0, "fade_out_seconds": 1.5})
    manager = RadioStreamManager()
    manager.sonos_active = True
    with patch.object(manager, "_schedule_sonos_switch") as sched:
        manager.simulate_detection("intro")
    sched.assert_called_once_with("commercial", 0, guarded=True)


def fake_controller():
    ctl = SonosController()
    coord = MagicMock()
    coord.ip_address = "192.0.2.1"
    coord.player_name = "Test"
    fades = []
    ctl._get_coordinator_and_group = lambda ip: (coord, MagicMock())
    ctl._get_volume = lambda c, g: 30
    ctl._capture_queue_resume_state = lambda c: None
    ctl._fade_volume = lambda c, g, start, end, dur: fades.append((start, end, dur))
    return ctl, fades


def test_play_radio_uses_separate_fade_durations():
    ctl, fades = fake_controller()
    with patch("app.sonos_controller.time.sleep"):
        ctl.play_radio("192.0.2.1", 8000, False, "https://example.invalid/s", fade_out_s=1.5, fade_in_s=0.8)
    assert fades == [(30, 0, 1.5), (0, 30, 0.8)]


def test_play_favorite_uses_separate_fade_durations():
    ctl, fades = fake_controller()
    coord = ctl._get_coordinator_and_group("x")[0]
    fav = MagicMock(title="Fav", resource_meta_data="")
    coord.music_library.get_sonos_favorites.return_value = [fav]
    with patch("app.sonos_controller.time.sleep"):
        ctl.play_favorite("192.0.2.1", "Fav", False, fade_out_s=1.5, fade_in_s=0.8)
    assert fades == [(30, 0, 1.5), (0, 30, 0.8)]


@pytest.mark.parametrize("saved", [None, '{"crossfade_seconds": 2.0}'])
def test_migration_runs_once_per_data_dir(tmp_path, saved):
    path = tmp_path / "config.json"
    if saved is not None:
        path.write_text(saved, encoding="utf-8")
    store = ConfigStore(path, environ={})
    assert (tmp_path / ".fade-migrated").exists()
    assert (path.read_text(encoding="utf-8") if path.exists() else None) == saved
    store.apply({"crossfade_seconds": 4})
    reloaded = ConfigStore(path, environ={}).effective()
    assert (reloaded["fade_out_seconds"], reloaded["fade_in_seconds"]) == (1.0, 1.0)


needs_non_root = pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() == 0, reason="needs POSIX file modes as non-root")


def read_only_start(tmp_path, saved, caplog):
    path = tmp_path / "config.json"
    if saved is not None:
        path.write_text(saved, encoding="utf-8")
    tmp_path.chmod(0o555)
    try:
        with caplog.at_level(logging.WARNING, logger="app.config"):
            store = ConfigStore(path, environ={})
    finally:
        tmp_path.chmod(0o755)
    return store, path


@needs_non_root
@pytest.mark.parametrize(
    ("saved", "expected", "warning"),
    [('{"crossfade_seconds": 4}', 2.0, "config.json"), (None, 1.0, "volgende start opnieuw")],
)
def test_migration_on_a_read_only_data_dir_warns_and_keeps_the_values_in_memory(tmp_path, caplog, saved, expected, warning):
    store, path = read_only_start(tmp_path, saved, caplog)
    assert (store.effective()["fade_out_seconds"], store.effective()["fade_in_seconds"]) == (expected, expected)
    assert (path.read_text(encoding="utf-8") if path.exists() else None) == saved
    assert not (tmp_path / ".fade-migrated").exists()
    assert [warning in r.getMessage() for r in caplog.records] == [True]


def test_failed_marker_write_warns_about_the_marker_only(tmp_path, caplog, monkeypatch):
    path = tmp_path / "config.json"
    path.write_text('{"crossfade_seconds": 4}', encoding="utf-8")

    def refuse(self, *args, **kwargs):
        raise OSError("read-only")

    monkeypatch.setattr(Path, "touch", refuse)
    with caplog.at_level(logging.WARNING, logger="app.config"):
        store = ConfigStore(path, environ={})
    assert json.loads(path.read_text(encoding="utf-8"))["fade_out_seconds"] == 2.0
    assert store.effective()["fade_out_seconds"] == 2.0
    (record,) = caplog.records
    assert "volgende start opnieuw" in record.getMessage()
    assert "config.json" not in record.getMessage()


@needs_non_root
def test_fades_held_in_memory_are_written_on_the_next_save(tmp_path, caplog):
    store, path = read_only_start(tmp_path, '{"crossfade_seconds": 4}', caplog)
    store.apply({"delay_seconds": 6})
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert (saved["fade_out_seconds"], saved["fade_in_seconds"]) == (2.0, 2.0)
    assert store.effective()["fade_out_seconds"] == 2.0


def test_migrated_fade_that_masks_env_warns_on_the_first_start(tmp_path, caplog):
    path = tmp_path / "config.json"
    path.write_text('{"crossfade_seconds": 4}', encoding="utf-8")
    with caplog.at_level(logging.WARNING, logger="app.config"):
        store = ConfigStore(path, environ={"NONSTOP_FADE_OUT_SECONDS": "0.5"})
    assert store.effective()["fade_out_seconds"] == 2.0
    assert len([r for r in caplog.records if "NONSTOP_FADE_OUT_SECONDS" in r.getMessage()]) == 1
