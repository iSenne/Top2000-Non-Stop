import asyncio
import json
import logging
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from aiomqtt import Message, MqttError

from app import config, mqtt_bridge
from app.config import APP_VERSION, ConfigError, ConfigStore
from app.mqtt_bridge import MqttBridge
from app.stream_manager import RadioStreamManager

ROOT = Path(__file__).resolve().parent.parent
PASSWORD = "s3cret-pw"
BASE = "t2k"
ENV = {
    "NONSTOP_MQTT_HOST": "broker.test",
    "NONSTOP_MQTT_USERNAME": "x",
    "NONSTOP_MQTT_PASSWORD": PASSWORD,
    "NONSTOP_MQTT_BASE_TOPIC": BASE,
    "NONSTOP_MQTT_INSTANCE_ID": "inst1",
    "NONSTOP_SONOS_SPEAKER_IP": "192.0.2.10",
}

# Spec §7 table: (component, name).
SPEC_ENTITIES = {
    ("switch", "Actief"),
    ("sensor", "Bron"),
    ("sensor", "Nu op de radio"),
    ("sensor", "Nu op Spotify"),
    ("sensor", "Blokken overgeslagen"),
    ("sensor", "Stream"),
    ("button", "Nu naar Spotify"),
    ("button", "Nu naar radio"),
    ("select", "Zender"),
    ("select", "Speaker"),
    ("select", "Playlist"),
    ("switch", "Nieuws overslaan"),
    ("number", "Voorsprong"),
    ("number", "Fade omlaag"),
    ("number", "Fade omhoog"),
    ("number", "Uiterlijk terug om minuut"),
}

SPEAKERS = [
    {"name": "Keuken", "ip": "192.0.2.10", "group_label": "Keuken"},
    {"name": "Woonkamer", "ip": "192.0.2.11", "group_label": "Woonkamer"},
]
FAVORITES = [{"title": "Lijst A", "uri": "x-a"}, {"title": "Lijst B", "uri": "x-b"}]


class FakeSonos:
    def __init__(self, discover_failures=0, failure="raise"):
        self.discover_calls: list[str] = []
        self.discover_failures = discover_failures
        self.failure = failure  # "raise", or "empty" as the real one returns when no speaker answers
        self.stop_calls: list[str] = []

    def discover_speakers(self, manual_ip=""):
        self.discover_calls.append(manual_ip)
        if self.discover_failures:
            self.discover_failures -= 1
            if self.failure == "empty":
                return []
            raise OSError("speaker unreachable")
        return list(SPEAKERS)

    def list_favorites(self, speaker_ip):
        return list(FAVORITES)

    def stop(self, speaker_ip):
        self.stop_calls.append(speaker_ip)


class FakeBroker:
    """Records what clients publish and subscribe; delivers retained messages on subscribe."""

    def __init__(self, retained=None, connect_errors=()):
        self.retained: dict[str, bytes] = dict(retained or {})
        self.connect_errors = list(connect_errors)
        self.publishes: list[tuple[str, str, bool]] = []
        self.subscriptions: list[str] = []
        self.client_kwargs: list[dict] = []
        self.incoming: asyncio.Queue = asyncio.Queue()
        self.connected = False
        self.fail_publish = False  # the connection is gone: publishing raises

    def factory(self, *args, **kwargs):
        self.client_kwargs.append(kwargs)
        return FakeClient(self)

    def send(self, topic, payload, retain=False):
        self.incoming.put_nowait(Message(topic, payload.encode(), 1, retain, 1, None))

    def state(self, topic):
        values = [p for t, p, _ in self.publishes if t == topic]
        return values[-1] if values else None

    def topics(self):
        return [t for t, _, _ in self.publishes]


class FakeClient:
    def __init__(self, broker):
        self.broker = broker

    async def __aenter__(self):
        if self.broker.connect_errors:
            raise self.broker.connect_errors.pop(0)
        self.broker.connected = True
        return self

    async def __aexit__(self, *exc):
        self.broker.connected = False

    async def publish(self, topic, payload=None, qos=0, retain=False, **kwargs):
        if self.broker.fail_publish:
            raise MqttError("connection lost")
        self.broker.publishes.append((topic, payload, retain))

    async def subscribe(self, topic, qos=0, **kwargs):
        self.broker.subscriptions.append(topic)
        prefix = topic.split("+")[0]
        for t, payload in self.broker.retained.items():
            if t.startswith(prefix) and t.endswith("/set"):
                self.broker.send(t, payload.decode(), retain=True)

    @property
    def messages(self):
        return self._iterate()

    async def _iterate(self):
        while True:
            msg = await self.broker.incoming.get()
            if isinstance(msg, Exception):
                raise msg
            yield msg


@pytest.fixture
def store(tmp_path, monkeypatch):
    s = ConfigStore(tmp_path / "data" / "config.json", environ=ENV)
    monkeypatch.setattr(config, "STORE", s)
    return s


@pytest.fixture
def manager(store):
    m = RadioStreamManager()
    m.sonos = FakeSonos()
    return m


async def until(cond, timeout=2.0):
    deadline = asyncio.get_running_loop().time() + timeout
    while not cond():
        if asyncio.get_running_loop().time() > deadline:
            raise AssertionError("condition not reached")
        await asyncio.sleep(0.005)


async def no_sleep(_delay):
    await asyncio.sleep(0)


async def connected_bridge(manager, broker):
    bridge = MqttBridge(manager, client_factory=broker.factory, sleep=no_sleep)
    await bridge.start()
    await until(lambda: broker.state(f"{BASE}/availability") == "online")
    await until(lambda: len(manager.sonos.discover_calls) >= 1 and broker.state(f"{BASE}/speaker/state") == "Keuken")
    return bridge


def discovery(broker):
    return {t: json.loads(p) for t, p, _ in broker.publishes if t.startswith("homeassistant/") and t.endswith("/config")}


def test_discovery_covers_the_spec_table_with_retained_configs_and_a_will(manager):
    broker = FakeBroker()

    async def scenario():
        bridge = await connected_bridge(manager, broker)
        await bridge.stop()

    asyncio.run(scenario())
    configs = discovery(broker)
    found = {(t.split("/")[1], c["name"]) for t, c in configs.items()}
    assert found == SPEC_ENTITIES
    unique_ids = [c["unique_id"] for c in configs.values()]
    assert len(set(unique_ids)) == len(SPEC_ENTITIES)
    assert all(u.startswith("inst1_") for u in unique_ids)
    device = {
        "identifiers": ["inst1"],
        "name": "Top 2000 Non-Stop",
        "manufacturer": "Top2000-Non-Stop",
        "model": "Headless",
        "sw_version": APP_VERSION,
    }
    assert all(c["device"] == device for c in configs.values())
    assert all(c["availability_topic"] == f"{BASE}/availability" for c in configs.values())
    assert all(retain for t, _, retain in broker.publishes if t.endswith("/config"))
    will = broker.client_kwargs[0]["will"]
    assert (will.topic, will.payload, will.retain) == (f"{BASE}/availability", "offline", True)
    assert broker.client_kwargs[0]["password"] == PASSWORD
    station = next(c for c in configs.values() if c["name"] == "Zender")
    assert station["options"] == ["NPO Radio 2", "NPO 3FM"]


def test_connect_publishes_active_off_and_ignores_a_retained_on(manager):
    broker = FakeBroker(retained={f"{BASE}/active/state": b"ON", f"{BASE}/active/set": b"ON"})
    manager.start_sonos_playback = AsyncMock()

    async def scenario():
        bridge = await connected_bridge(manager, broker)
        await asyncio.sleep(0.05)  # let the retained command arrive
        await bridge.stop()

    asyncio.run(scenario())
    assert (f"{BASE}/active/state", "OFF", True) in broker.publishes
    assert broker.state(f"{BASE}/active/state") == "OFF"
    manager.start_sonos_playback.assert_not_called()


@pytest.mark.parametrize(
    ("entity", "payload", "expected"),
    [
        ("station", "3fm", {"station": "3fm"}),
        ("station", "NPO 3FM", {"station": "3fm"}),
        ("station", "radio3", None),
        ("fade_out_seconds", "2.5", {"fade_out_seconds": 2.5}),
        ("fade_out_seconds", "11", None),
        ("fade_out_seconds", "abc", None),
        ("force_radio_minute", "30", {"force_radio_minute": 30}),
        ("force_radio_minute", "60", None),
        ("skip_news", "OFF", {"skip_news_and_traffic": False}),
        ("speaker", "Woonkamer", {"sonos_speaker_ip": "192.0.2.11", "sonos_speaker_name": "Woonkamer", "output_mode": "sonos"}),
        ("speaker", "Zolder", None),
        ("playlist", "Lijst B", {"sonos_favorite_title": "Lijst B"}),
        ("playlist", "Onbekend", None),
    ],
)
def test_commands_pass_validation_or_change_nothing(manager, caplog, entity, payload, expected):
    calls = []
    real_update = manager.update_config

    def spy(updates):
        calls.append(dict(updates))
        return real_update(updates)

    manager.update_config = spy
    broker = FakeBroker()

    async def scenario():
        bridge = await connected_bridge(manager, broker)
        await until(lambda: "Lijst A" in json.dumps(discovery(broker)))
        broker.send(f"{BASE}/{entity}/set", payload)
        if expected is None:
            await until(lambda: any(r.levelno == logging.WARNING for r in caplog.records))
        else:
            await until(lambda: calls)
        await asyncio.sleep(0.02)
        await bridge.stop()

    with caplog.at_level(logging.INFO, logger="app.mqtt_bridge"):
        asyncio.run(scenario())
    if expected is None:
        assert calls == []
        assert any(r.levelno == logging.WARNING and r.name == "app.mqtt_bridge" for r in caplog.records)
    else:
        assert calls == [expected]


def test_buttons_and_active_switch_call_the_rest_functions(manager):
    async def start():
        manager.sonos_active = True

    manager.start_sonos_playback = AsyncMock(side_effect=start)
    manager.stop_sonos_playback = AsyncMock()
    modes = []
    manager.set_manual_mode = lambda mode, mid_break=False: modes.append(mode)
    broker = FakeBroker()

    async def scenario():
        bridge = await connected_bridge(manager, broker)
        broker.send(f"{BASE}/active/set", "ON")
        await until(lambda: manager.start_sonos_playback.await_count == 1)
        broker.send(f"{BASE}/active/set", "OFF")
        await until(lambda: manager.stop_sonos_playback.await_count == 1)
        broker.send(f"{BASE}/to_spotify/set", "PRESS")
        await until(lambda: modes == ["manual_spotify"])
        manager.mode = "manual_spotify"
        broker.send(f"{BASE}/to_radio/set", "PRESS")
        await until(lambda: modes == ["manual_spotify", "radio"])
        await bridge.stop()

    asyncio.run(scenario())


async def send_then_sync(broker, topic, payload):
    """Send a command, then one with a visible result; commands are handled in order."""
    broker.send(topic, payload)
    broker.send(f"{BASE}/skip_news/set", "OFF")
    await until(lambda: broker.state(f"{BASE}/skip_news/state") == "OFF")


@pytest.mark.parametrize(("active", "paused"), [(True, ["192.0.2.10"]), (False, [])])
def test_active_off_pauses_the_speaker_only_while_active(manager, active, paused):
    manager.sonos_active = active
    broker = FakeBroker()

    async def scenario():
        bridge = await connected_bridge(manager, broker)
        await send_then_sync(broker, f"{BASE}/active/set", "OFF")
        await bridge.stop()

    asyncio.run(scenario())
    assert manager.sonos.stop_calls == paused


def test_a_speaker_change_while_active_stops_the_old_speaker(manager):
    manager.sonos_active = True
    broker = FakeBroker()

    async def scenario():
        bridge = await connected_bridge(manager, broker)
        broker.send(f"{BASE}/speaker/set", "Woonkamer")
        await until(lambda: manager.config["sonos_speaker_ip"] == "192.0.2.11")
        await bridge.stop()

    asyncio.run(scenario())
    assert manager.sonos.stop_calls == ["192.0.2.10"]
    assert manager.sonos_active is False


def test_an_oversized_payload_is_dropped_before_decoding(manager, caplog):
    broker = FakeBroker()

    async def scenario():
        bridge = await connected_bridge(manager, broker)
        await send_then_sync(broker, f"{BASE}/station/set", "3fm" + " " * 300)  # strip() would accept it
        await bridge.stop()

    with caplog.at_level(logging.WARNING, logger="app.mqtt_bridge"):
        asyncio.run(scenario())
    assert manager.config["station"] == "radio2"
    assert [r.getMessage() for r in caplog.records] == ["MQTT: commando voor Zender genegeerd: langer dan 256 bytes"]
    assert broker.client_kwargs[0]["max_queued_incoming_messages"] == 100


@pytest.mark.parametrize(
    ("status", "shown"), [("live", "live"), ("connecting", "connecting"), ("reconnecting", "error"), ("stopped", "connecting")]
)
def test_stream_sensor_shows_a_failed_stream_as_error(manager, status, shown):
    manager.stream_status = status
    assert MqttBridge(manager)._states()["stream"] == shown


def test_states_are_published_only_on_change(manager):
    broker = FakeBroker()

    async def scenario():
        bridge = await connected_bridge(manager, broker)
        await asyncio.sleep(0.02)
        broker.publishes.clear()
        tick = {"type": "tick", "mode": "radio"}
        manager._broadcast(tick)
        manager._broadcast(tick)
        await asyncio.sleep(0.05)
        assert broker.publishes == []
        manager.blocks_skipped = 3
        manager._broadcast(tick)
        manager._broadcast(tick)
        await until(lambda: broker.publishes)
        await asyncio.sleep(0.05)
        await bridge.stop()

    asyncio.run(scenario())
    state_publishes = [(t, p) for t, p, _ in broker.publishes if t != f"{BASE}/availability"]
    assert state_publishes == [(f"{BASE}/blocks_skipped/state", "3")]


def test_a_rest_config_change_reaches_mqtt(manager):
    broker = FakeBroker()

    async def scenario():
        bridge = await connected_bridge(manager, broker)
        manager.update_config({"delay_seconds": 7.5})
        await until(lambda: broker.state(f"{BASE}/delay_seconds/state") == "7.5")
        await bridge.stop()

    asyncio.run(scenario())


def test_options_refresh_on_connect_and_on_speaker_change_only(manager):
    broker = FakeBroker()

    async def scenario():
        bridge = await connected_bridge(manager, broker)
        for _ in range(5):
            manager._broadcast({"type": "tick"})
        await asyncio.sleep(0.05)
        assert len(manager.sonos.discover_calls) == 1
        manager.update_config({"sonos_speaker_ip": "192.0.2.11"})
        await until(lambda: len(manager.sonos.discover_calls) == 2)
        await bridge.stop()

    asyncio.run(scenario())
    assert manager.sonos.discover_calls == ["192.0.2.10", "192.0.2.11"]


@pytest.mark.parametrize("failure", ["raise", "empty"])
def test_a_failed_options_fetch_is_retried_while_the_list_is_empty(manager, monkeypatch, failure):
    manager.sonos = FakeSonos(discover_failures=1, failure=failure)
    monkeypatch.setattr(mqtt_bridge, "OPTIONS_RETRY_S", 0.02)  # the follower's timeout, in real time
    now = [0.0]
    broker = FakeBroker()

    async def scenario():
        bridge = MqttBridge(manager, client_factory=broker.factory, sleep=no_sleep, clock=lambda: now[0])
        await bridge.start()
        await until(lambda: len(manager.sonos.discover_calls) == 1)
        for _ in range(5):
            manager._broadcast({"type": "tick"})
        await asyncio.sleep(0.1)  # triggers and timeouts, but the retry time has not come
        assert len(manager.sonos.discover_calls) == 1
        now[0] += 1  # no trigger: the follower's timeout retries on its own
        await until(lambda: broker.state(f"{BASE}/speaker/state") == "Keuken")
        await asyncio.sleep(0.1)
        await bridge.stop()

    asyncio.run(scenario())
    assert len(manager.sonos.discover_calls) == 2  # the list is known now: no more retries
    assert "Woonkamer" in discovery(broker)["homeassistant/select/inst1/speaker/config"]["options"]


def backoff_bridge(manager, broker, delays, now):
    async def recording_sleep(delay):
        delays.append(delay)
        await asyncio.sleep(0)

    return MqttBridge(manager, client_factory=broker.factory, sleep=recording_sleep, clock=lambda: now[0])


def test_connect_failures_retry_with_backoff_and_never_log_the_password(manager, caplog):
    errors = [MqttError(f"auth failed for user x password {PASSWORD}") for _ in range(8)]
    broker = FakeBroker(connect_errors=errors)
    delays, now = [], [0.0]

    async def scenario():
        bridge = backoff_bridge(manager, broker, delays, now)
        await bridge.start()
        await until(lambda: broker.state(f"{BASE}/availability") == "online")
        now[0] += 60  # a session that lasted a minute resets the backoff
        broker.incoming.put_nowait(MqttError(f"lost: {PASSWORD}"))
        await until(lambda: len(delays) == 9)
        await bridge.stop()

    with caplog.at_level(logging.DEBUG):
        asyncio.run(scenario())
    assert delays == [1, 2, 4, 8, 16, 32, 60, 60, 1]
    warnings = [r for r in caplog.records if r.name == "app.mqtt_bridge" and r.levelno == logging.WARNING]
    assert len(warnings) == 9
    for record in caplog.records:
        text = record.getMessage() + (logging.Formatter().formatException(record.exc_info) if record.exc_info else "")
        assert PASSWORD not in text


def test_a_connection_that_drops_at_once_keeps_doubling_the_backoff(manager):
    broker = FakeBroker()
    delays, now = [], [0.0]

    async def scenario():
        bridge = backoff_bridge(manager, broker, delays, now)
        await bridge.start()
        await until(lambda: broker.state(f"{BASE}/availability") == "online")
        for _ in range(4):  # e.g. a second client with the same id kicks the bridge off each time
            broker.incoming.put_nowait(MqttError("session taken over"))
        await until(lambda: len(delays) == 4)
        await bridge.stop()

    asyncio.run(scenario())
    assert delays == [1, 2, 4, 8]


def other_tasks():
    return [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]


def test_stop_during_the_backoff_returns_at_once_and_leaves_no_task(manager):
    broker = FakeBroker(connect_errors=[MqttError("refused")])

    async def scenario():
        bridge = MqttBridge(manager, client_factory=broker.factory)  # real sleep: 1 s backoff
        await bridge.start()
        task = bridge._task
        await until(lambda: broker.client_kwargs)
        await asyncio.sleep(0.02)
        assert not broker.connected and len(broker.client_kwargs) == 1  # in the backoff sleep
        loop = asyncio.get_running_loop()
        began = loop.time()
        await asyncio.wait_for(bridge.stop(), 0.5)  # a safety net only: stop() swallows the cancel
        return task, other_tasks(), loop.time() - began

    task, others, took = asyncio.run(scenario())
    assert took < 0.2
    assert task.done()
    assert others == []
    assert manager._ws_clients == set()


def test_a_command_running_when_the_session_drops_completes(manager):
    broker = FakeBroker()

    async def scenario():
        started, release, reconnect = asyncio.Event(), asyncio.Event(), asyncio.Event()
        done, sleeps = [], []

        async def slow_start():
            started.set()
            await release.wait()
            manager.sonos_active = True
            done.append(True)

        async def gated_sleep(delay):
            sleeps.append(delay)
            await reconnect.wait()

        manager.start_sonos_playback = slow_start
        bridge = MqttBridge(manager, client_factory=broker.factory, sleep=gated_sleep)
        await bridge.start()
        await until(lambda: broker.state(f"{BASE}/speaker/state") == "Keuken")
        broker.send(f"{BASE}/active/set", "ON")
        await asyncio.wait_for(started.wait(), 2)
        broker.fail_publish = True  # the broker is gone: the next state publish ends the session
        manager.blocks_skipped = 5
        manager._broadcast({"type": "tick"})
        await until(lambda: sleeps)
        release.set()
        await until(lambda: done)
        broker.fail_publish = False
        reconnect.set()
        await until(lambda: broker.state(f"{BASE}/active/state") == "ON")
        await bridge.stop()

    asyncio.run(scenario())


def test_a_hung_command_from_a_dropped_session_is_cancelled_after_a_bound(manager, monkeypatch, caplog):
    monkeypatch.setattr(mqtt_bridge, "LEFTOVER_COMMAND_TIMEOUT_S", 0.1)
    broker = FakeBroker()
    seen = []

    async def scenario():
        started, reconnect = asyncio.Event(), asyncio.Event()

        async def hung_start():
            started.set()
            try:
                await asyncio.Event().wait()  # never set
            except asyncio.CancelledError:
                seen.append("cancelled")
                raise

        async def gated_sleep(delay):
            await reconnect.wait()

        manager.start_sonos_playback = hung_start
        bridge = MqttBridge(manager, client_factory=broker.factory, sleep=gated_sleep)
        await bridge.start()
        await until(lambda: broker.state(f"{BASE}/speaker/state") == "Keuken")
        broker.send(f"{BASE}/active/set", "ON")
        await asyncio.wait_for(started.wait(), 2)
        broker.fail_publish = True
        manager.blocks_skipped = 5
        manager._broadcast({"type": "tick"})
        await until(lambda: not broker.connected)
        broker.fail_publish = False
        reconnect.set()
        await until(lambda: broker.connected)
        broker.send(f"{BASE}/skip_news/set", "OFF")  # the new session's first command
        await until(lambda: broker.state(f"{BASE}/skip_news/state") == "OFF")
        await bridge.stop()

    with caplog.at_level(logging.WARNING, logger="app.mqtt_bridge"):
        asyncio.run(scenario())
    assert seen == ["cancelled"]
    assert [r.getMessage() for r in caplog.records if "afgebroken" in r.getMessage()] == ["MQTT: vorig commando na 0.1 s afgebroken"]


@pytest.mark.parametrize(("finishes", "outcome"), [(True, ["done"]), (False, ["cancelled"])])
def test_stop_waits_a_bounded_time_for_a_running_command(manager, monkeypatch, finishes, outcome):
    monkeypatch.setattr(mqtt_bridge, "COMMAND_DRAIN_TIMEOUT_S", 0.2)
    broker = FakeBroker()
    seen = []

    async def scenario():
        started = asyncio.Event()

        async def slow_start():
            started.set()
            try:
                await asyncio.sleep(0.05 if finishes else 10)
            except asyncio.CancelledError:
                seen.append("cancelled")
                raise
            seen.append("done")

        manager.start_sonos_playback = slow_start
        bridge = await connected_bridge(manager, broker)
        broker.send(f"{BASE}/active/set", "ON")
        await asyncio.wait_for(started.wait(), 2)
        await asyncio.wait_for(bridge.stop(), 1)
        return other_tasks()

    assert asyncio.run(scenario()) == []
    assert seen == outcome


def test_stop_publishes_offline_and_keeps_retained_states(manager):
    broker = FakeBroker()

    async def scenario():
        bridge = await connected_bridge(manager, broker)
        before = len(broker.publishes)
        await bridge.stop()
        return broker.publishes[before:]

    after = asyncio.run(scenario())
    assert after == [(f"{BASE}/availability", "offline", True)]
    assert not broker.connected


def test_no_host_starts_nothing(store, monkeypatch):
    monkeypatch.setattr(config, "STORE", ConfigStore(store.path, environ={}))
    manager = RadioStreamManager()
    broker = FakeBroker()

    async def scenario():
        bridge = MqttBridge(manager, client_factory=broker.factory)
        await bridge.start()
        await asyncio.sleep(0.02)
        await bridge.stop()

    asyncio.run(scenario())
    assert broker.client_kwargs == []
    assert manager._ws_clients == set()


def test_app_without_mqtt_host_does_not_import_aiomqtt(tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.startswith("NONSTOP_")}
    env["NONSTOP_DATA_DIR"] = str(tmp_path)
    code = "import sys, app.main; print('aiomqtt' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], env=env, cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    assert out == "False"


# -- config: env-only and secret keys ---------------------------------------------------------


def _config_exits(manager):
    from fastapi.testclient import TestClient

    from app import main

    client = TestClient(main.app)
    queue = manager.register_ws()
    manager.update_config({"delay_seconds": 6.0})
    with client.websocket_connect("/ws") as ws:
        ws_snapshot = ws.receive_json()["config"]
    return {
        "GET /api/config": client.get("/api/config").json(),
        "POST /api/config": client.post("/api/config", json={"delay_seconds": 5}).json()["config"],
        "GET /api/state": client.get("/api/state").json()["config"],
        "websocket snapshot": ws_snapshot,
        "config broadcast": queue.get_nowait()["config"],
    }


@pytest.mark.parametrize("exit_name", ["GET /api/config", "POST /api/config", "GET /api/state", "websocket snapshot", "config broadcast"])
def test_env_only_keys_never_leave_the_process(manager, monkeypatch, exit_name):
    from app import main

    monkeypatch.setattr(main, "manager", manager)
    seen = _config_exits(manager)[exit_name]
    env_only = {key for key, spec in config.KEY_SPECS.items() if not spec.writable}
    assert len(env_only) == 7
    assert env_only.isdisjoint(seen)
    assert seen["delay_seconds"] in (5.0, 6.0)  # the exit does carry the config
    assert PASSWORD not in json.dumps(seen)
    assert "broker.test" not in json.dumps(seen)


def test_mqtt_publishes_never_carry_the_password(manager):
    broker = FakeBroker()

    async def scenario():
        bridge = await connected_bridge(manager, broker)
        manager.update_config({"delay_seconds": 6.0})
        await asyncio.sleep(0.05)
        await bridge.stop()

    asyncio.run(scenario())
    assert broker.publishes
    assert all(PASSWORD not in str(p) for _, p, _ in broker.publishes)


@pytest.mark.parametrize("payload", [{"mqtt_host": "evil"}, {"mqtt_password": "********"}, {"mqtt_port": 1884}, {"mqtt_base_topic": "x"}])
def test_rest_refuses_env_only_keys(manager, store, monkeypatch, payload):
    from fastapi.testclient import TestClient

    from app import main

    monkeypatch.setattr(main, "manager", manager)
    store.apply({"delay_seconds": 6.0})
    before = store.path.read_bytes()
    response = TestClient(main.app).post("/api/config", json={"delay_seconds": 5, **payload})
    assert response.status_code == 400
    assert next(iter(payload)) in response.json()["detail"]
    assert store.path.read_bytes() == before
    assert manager.config["mqtt_host"] == "broker.test"


def test_env_only_key_in_config_json_is_ignored_with_one_warning(tmp_path, caplog):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"mqtt_host": "evil", "delay_seconds": 6}), encoding="utf-8")
    with caplog.at_level(logging.WARNING):
        s = ConfigStore(path, environ={"NONSTOP_MQTT_HOST": "broker.test"})
        s.effective()
        s.effective()
    assert s.effective()["mqtt_host"] == "broker.test"
    assert s.effective()["delay_seconds"] == 6
    assert len([r for r in caplog.records if "mqtt_host" in r.getMessage()]) == 1


@pytest.mark.parametrize(
    ("name", "raw", "ok"),
    [
        ("NONSTOP_MQTT_BASE_TOPIC", "a", True),
        ("NONSTOP_MQTT_BASE_TOPIC", "a/b_c-1", True),
        ("NONSTOP_MQTT_BASE_TOPIC", "a/#", False),
        ("NONSTOP_MQTT_BASE_TOPIC", "a/+", False),
        ("NONSTOP_MQTT_BASE_TOPIC", "/a", False),
        ("NONSTOP_MQTT_BASE_TOPIC", "a/", False),
        ("NONSTOP_MQTT_BASE_TOPIC", "", True),
        ("NONSTOP_MQTT_INSTANCE_ID", "huis_top-2000", True),
        ("NONSTOP_MQTT_INSTANCE_ID", "huis/top2000", False),  # HA discovery would find no entity
    ],
)
def test_topic_keys_follow_the_segment_pattern(tmp_path, name, raw, ok):
    environ = {name: raw}
    if ok:
        ConfigStore(tmp_path / "c.json", environ=environ)
    else:
        with pytest.raises(ConfigError, match=name):
            ConfigStore(tmp_path / "c.json", environ=environ)
