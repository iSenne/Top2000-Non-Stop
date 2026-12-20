import json
import logging
import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.config import ConfigError, ConfigStore

ROOT = Path(__file__).resolve().parent.parent


def make(tmp_path, environ=None, saved=None):
    path = tmp_path / "config.json"
    if saved is not None:
        path.write_text(json.dumps(saved), encoding="utf-8")
    return ConfigStore(path, environ=environ or {}), path


def test_precedence_default_env_override(tmp_path):
    store, path = make(tmp_path)
    assert store.effective()["delay_seconds"] == 4.0

    store, path = make(tmp_path, {"NONSTOP_DELAY_SECONDS": "6"})
    assert store.effective()["delay_seconds"] == 6.0
    assert store.apply({"delay_seconds": 8})["delay_seconds"] == 8.0
    assert json.loads(path.read_text()) == {"delay_seconds": 8.0}

    # Setting the value back to the env value removes the override.
    store.apply({"delay_seconds": 6.0})
    assert "delay_seconds" not in json.loads(path.read_text())
    assert store.effective()["delay_seconds"] == 6.0


@pytest.mark.parametrize(
    ("key", "raw", "expected"),
    [
        ("NONSTOP_SKIP_NEWS_AND_TRAFFIC", "off", False),
        ("NONSTOP_SKIP_NEWS_AND_TRAFFIC", "YES", True),
        ("NONSTOP_CHROMECAST_PORT", "9000", 9000),
        ("NONSTOP_DELAY_SECONDS", "", 4.0),
        ("NONSTOP_NEWS_WINDOW_END_MINUTE", "0", 0),
    ],
)
def test_env_coercion(tmp_path, key, raw, expected):
    store, _ = make(tmp_path, {key: raw})
    value = store.effective()[key.removeprefix("NONSTOP_").lower()]
    assert value == expected
    assert type(value) is type(expected)


@pytest.mark.parametrize(
    ("key", "raw"),
    [
        ("NONSTOP_DELAY_SECONDS", "abc"),
        ("NONSTOP_OUTPUT_MODE", "radio"),
        ("NONSTOP_INTRO_THRESHOLD", "1.5"),
        ("NONSTOP_SKIP_NEWS_AND_TRAFFIC", "maybe"),
        ("NONSTOP_CHROMECAST_PORT", "80.5"),
        ("NONSTOP_NEWS_WINDOW_END_MINUTE", "-2"),
        ("NONSTOP_NEWS_WINDOW_END_MINUTE", "13"),
        ("NONSTOP_FADE_OUT_SECONDS", "30"),
        ("NONSTOP_FORCE_RADIO_MINUTE", "75"),
    ],
)
def test_invalid_env_raises_naming_the_variable(tmp_path, key, raw):
    with pytest.raises(ConfigError, match=key):
        make(tmp_path, {key: raw})


def test_unknown_env_warns_but_data_dir_and_port_do_not(tmp_path, caplog):
    with caplog.at_level(logging.WARNING, logger="app.config"):
        make(tmp_path, {"NONSTOP_DELAY_SECOND": "3", "NONSTOP_DATA_DIR": "/x", "PORT": "8000"})
    messages = [r.getMessage() for r in caplog.records]
    assert len(messages) == 1
    assert "NONSTOP_DELAY_SECOND" in messages[0]


# Upstream v1.5.4 DEFAULT_CONFIG: no `station`, and the Radio 2 URL as the stream.
UPSTREAM_V154 = {
    "stream_url": "https://icecast.omroep.nl/radio2-bb-mp3",
    "intro_threshold": 0.45,
    "outro_threshold": 0.44,
    "delay_seconds": 4.0,
    "crossfade_seconds": 2.0,
    "safety_timeout_minutes": 8.0,
    "cooldown_seconds": 12.0,
    "skip_news_and_traffic": True,
    "new_track_each_break": False,
    "spotify_client_id": "",
    "spotify_playlist_uri": "spotify:playlist:3nHt0eHClQi5TXfNTMonAu",
    "spotify_playlist_name": "Verdwenen uit de Top 2000 (2026)",
    "volume_radio": 0.85,
    "volume_spotify": 0.80,
    "output_mode": "browser",
    "sonos_speaker_ip": "",
    "sonos_speaker_name": "",
    "sonos_favorite_title": "Verdwenen uit de Top 2000 (2026)",
    "sonos_use_delayed_stream": True,
    "chromecast_ip": "",
    "chromecast_port": 8009,
    "chromecast_name": "",
    "chromecast_model": "",
    "chromecast_spotify_device_id": "",
    "chromecast_spotify_device_name": "",
}


def test_old_full_file_is_read_and_reduced_to_overrides(tmp_path):
    store, path = make(tmp_path, saved={**UPSTREAM_V154, "delay_seconds": 5})
    effective = store.effective()
    assert effective["delay_seconds"] == 5
    assert effective["station"] == "radio2"
    assert effective["stream_url"] == ""
    store.apply({"volume_radio": 0.5})
    assert json.loads(path.read_text()) == {"delay_seconds": 5.0, "volume_radio": 0.5}


def test_profile_stream_url_in_file_does_not_mask_env(tmp_path):
    store, path = make(tmp_path, {"NONSTOP_STREAM_URL": "https://example.test/s.mp3"}, saved=UPSTREAM_V154)
    assert store.effective()["stream_url"] == "https://example.test/s.mp3"
    store.apply({"volume_radio": 0.5})
    assert json.loads(path.read_text()) == {"volume_radio": 0.5}


def test_profile_stream_url_from_the_ui_is_stored_as_following_the_station(tmp_path):
    store, path = make(tmp_path)
    store.apply({"stream_url": "https://icecast.omroep.nl/3fm-bb-mp3"})
    assert not path.exists() or "stream_url" not in json.loads(path.read_text())


def test_huge_int_is_a_config_error_not_an_overflow(tmp_path):
    store, _ = make(tmp_path)
    for key in ("delay_seconds", "chromecast_port"):
        with pytest.raises(ConfigError, match=key):
            store.apply({key: 10**400})


def test_huge_int_in_file_is_ignored_with_a_warning(tmp_path, caplog):
    with caplog.at_level(logging.WARNING, logger="app.config"):
        store, _ = make(tmp_path, saved={"delay_seconds": 10**400})
    assert store.effective()["delay_seconds"] == 4.0
    assert any("delay_seconds" in r.getMessage() for r in caplog.records)


def test_invalid_file_value_warns_once_per_store(tmp_path, caplog):
    with caplog.at_level(logging.WARNING, logger="app.config"):
        store, _ = make(tmp_path, saved={"delay_seconds": 99})
        for _ in range(3):
            store.effective()
    assert len([r for r in caplog.records if "delay_seconds" in r.getMessage()]) == 1


def test_data_dir_moves_config_and_logs(tmp_path):
    code = "from app import config; print(config.CONFIG_PATH); print(config.LOGS_DIR)"
    env = {**os.environ, "NONSTOP_DATA_DIR": str(tmp_path)}
    out = subprocess.run(
        [sys.executable, "-c", code], env=env, cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.split("\n")
    assert out[:2] == [str(tmp_path / "config.json"), str(tmp_path / "logs")]


def test_invalid_env_at_import_exits_with_one_clear_line(tmp_path):
    env = {**os.environ, "NONSTOP_DELAY_SECONDS": "abc"}
    result = subprocess.run(
        [sys.executable, "-c", "import app.config"], check=False, env=env, cwd=ROOT, capture_output=True, text=True
    )
    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    assert result.stderr.count("NONSTOP_DELAY_SECONDS") == 1


def test_write_leaves_no_temp_file_and_is_gitignored(tmp_path):
    store, _ = make(tmp_path)
    store.apply({"delay_seconds": 8})
    assert sorted(p.name for p in tmp_path.iterdir() if p.is_file()) == [".fade-migrated", "config.json"]
    ignored = (ROOT / ".gitignore").read_text().splitlines()
    assert "config.json.tmp" in ignored and ".fade-migrated" in ignored


def test_file_overriding_set_env_warns_by_name(tmp_path, caplog):
    with caplog.at_level(logging.WARNING, logger="app.config"):
        store, _ = make(tmp_path, {"NONSTOP_DELAY_SECONDS": "6"}, saved={"delay_seconds": 5})
    assert store.effective()["delay_seconds"] == 5
    named = [r for r in caplog.records if "NONSTOP_DELAY_SECONDS" in r.getMessage()]
    assert len(named) == 1


def test_invalid_update_changes_nothing(tmp_path):
    store, path = make(tmp_path, saved={"delay_seconds": 7})
    before_file = path.read_text()
    before = store.effective()
    with pytest.raises(ConfigError, match="output_mode"):
        store.apply({"delay_seconds": 5, "output_mode": "x"})
    assert path.read_text() == before_file
    assert store.effective() == before


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("skip_news_and_traffic", "yes"),
        ("skip_news_and_traffic", 1),
        ("delay_seconds", True),
        ("delay_seconds", "4"),
        ("delay_seconds", 25),
        ("chromecast_port", 8009.5),
        ("stream_url", 5),
    ],
)
def test_rest_values_are_strictly_typed(tmp_path, key, value):
    store, _ = make(tmp_path)
    with pytest.raises(ConfigError, match=key):
        store.validate(key, value)


def test_rest_int_is_accepted_for_float_keys(tmp_path):
    store, _ = make(tmp_path)
    value = store.validate("delay_seconds", 8)
    assert value == 8.0
    assert isinstance(value, float)


def test_password_values_never_appear_in_messages(tmp_path):
    store = ConfigStore(tmp_path / "c.json", environ={}, defaults={"mqtt_password": ""})
    with pytest.raises(ConfigError) as exc:
        store.validate("mqtt_password", 12345)
    assert "12345" not in str(exc.value)
    assert "mqtt_password" in str(exc.value)


def test_post_config_with_invalid_value_returns_400():
    from fastapi.testclient import TestClient

    from app import main

    # No `with`: the lifespan (background tasks) is not started.
    client = TestClient(main.app)
    response = client.post("/api/config", json={"output_mode": "x"})
    assert response.status_code == 400
    assert "output_mode" in response.json()["detail"]
    assert client.post("/api/config", json={"delay_seconds": 5}).status_code == 200
