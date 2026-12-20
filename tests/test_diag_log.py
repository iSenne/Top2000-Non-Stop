from __future__ import annotations

import json
from datetime import datetime

import pytest

from app import clock, stream_manager
from app.stream_manager import RadioStreamManager


def make(**config) -> RadioStreamManager:
    manager = RadioStreamManager()
    manager.config.update(config)
    return manager


def log_path():
    return stream_manager.DETECTION_LOG_PATH


def test_full_writes_every_kind():
    manager = make(diag_log="full")
    manager._write_diag_log({"kind": "sample"})
    manager._write_diag_log({"kind": "event"})
    kinds = [json.loads(line)["kind"] for line in log_path().read_text().splitlines()]
    assert kinds == ["sample", "event"]


def test_off_writes_no_file():
    manager = make(diag_log="off")
    manager._write_diag_log({"kind": "event"})
    assert not log_path().exists()


def test_events_skips_only_samples():
    manager = make(diag_log="events")
    manager._write_diag_log({"kind": "sample"})
    manager._write_diag_log({"kind": "event"})
    manager._write_diag_log({"kind": "near_miss"})
    kinds = [json.loads(line)["kind"] for line in log_path().read_text().splitlines()]
    assert kinds == ["event", "near_miss"]


def test_mode_change_applies_without_restart():
    manager = make(diag_log="off")
    manager._write_diag_log({"kind": "event"})
    manager.config["diag_log"] = "full"
    manager._write_diag_log({"kind": "event"})
    assert len(log_path().read_text().splitlines()) == 1


def test_rotation_keeps_one_old_file():
    manager = make(diag_log="full", diag_log_max_mb=1)
    chunk = "x" * 10_000
    for _ in range(120):  # ~1.2 MB
        manager._write_diag_log({"kind": "event", "pad": chunk})
    old = log_path().with_name("detection_log.jsonl.1")
    assert old.exists()
    assert log_path().stat().st_size < 1024 * 1024
    assert not log_path().with_name("detection_log.jsonl.2").exists()
    for _ in range(120):  # a second rotation replaces the old file
        manager._write_diag_log({"kind": "event", "pad": chunk})
    assert not log_path().with_name("detection_log.jsonl.2").exists()
    assert log_path().stat().st_size < 1024 * 1024


def test_ts_uses_amsterdam_wall_time(monkeypatch):
    fixed = datetime(2026, 12, 20, 14, 5, 9, tzinfo=clock.AMSTERDAM)
    monkeypatch.setattr(stream_manager, "now_local", lambda: fixed)
    make(diag_log="full")._write_diag_log({"kind": "event"})
    assert json.loads(log_path().read_text())["ts"] == "2026-12-20T14:05:09"


@pytest.mark.parametrize("key,value", [("diag_log", "verbose"), ("diag_log_max_mb", 0)])
def test_config_rejects_bad_values(key, value):
    from app import config

    with pytest.raises(config.ConfigError):
        config.save_config({key: value})
