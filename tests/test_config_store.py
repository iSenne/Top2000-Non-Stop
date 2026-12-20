import json
import logging

import pytest

from app.config import DEFAULT_CONFIG, ConfigError, ConfigStore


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


def test_old_full_file_is_read_and_reduced_to_overrides(tmp_path):
    saved = {**DEFAULT_CONFIG, "delay_seconds": 5}
    store, path = make(tmp_path, saved=saved)
    assert store.effective()["delay_seconds"] == 5
    store.apply({"volume_radio": 0.5})
    assert json.loads(path.read_text()) == {"delay_seconds": 5.0, "volume_radio": 0.5}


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
