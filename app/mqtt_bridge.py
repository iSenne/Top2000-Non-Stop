"""Home Assistant device over MQTT: discovery, states, commands and availability (spec §7)."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from . import config as config_module
from .config import APP_VERSION, KEY_SPECS, SECRET_MASK, ConfigError
from .stations import PROFILES, profile_for

if TYPE_CHECKING:
    from .stream_manager import RadioStreamManager

logger = logging.getLogger(__name__)

DEVICE_NAME = "Top 2000 Non-Stop"
BACKOFF_START_S = 1.0
BACKOFF_MAX_S = 60.0
# Only a session that lasted this long resets the backoff; one that drops at once (a duplicate
# client id, a refused subscribe) keeps doubling it.
BACKOFF_RESET_AFTER_S = 60.0
STOP_PUBLISH_TIMEOUT_S = 2.0
COMMAND_DRAIN_TIMEOUT_S = 5.0
LEFTOVER_COMMAND_TIMEOUT_S = 30.0  # SoCo calls time out after 20 s; a start makes several
# A broker client could otherwise fill memory: the longest valid value is a favourite title.
MAX_PAYLOAD_BYTES = 256
MAX_QUEUED_MESSAGES = 100
# While the speaker list is unknown (speaker off, fetch failed), retry at most this often.
OPTIONS_RETRY_S = 60.0
# Home Assistant wants a select's state among its options; this stands in for "nothing chosen".
SELECT_PLACEHOLDER = "-"
STATION_LABELS = {key: profile.name for key, profile in PROFILES.items()}


@dataclass(frozen=True)
class Entity:
    key: str  # topic segment and unique-id suffix
    component: str
    name: str


ENTITIES: tuple[Entity, ...] = (
    Entity("active", "switch", "Actief"),
    Entity("source", "sensor", "Bron"),
    Entity("radio_now_playing", "sensor", "Nu op de radio"),
    Entity("spotify_now_playing", "sensor", "Nu op Spotify"),
    Entity("blocks_skipped", "sensor", "Blokken overgeslagen"),
    Entity("stream", "sensor", "Stream"),
    Entity("to_spotify", "button", "Nu naar Spotify"),
    Entity("to_radio", "button", "Nu naar radio"),
    Entity("station", "select", "Zender"),
    Entity("speaker", "select", "Speaker"),
    Entity("playlist", "select", "Playlist"),
    Entity("skip_news", "switch", "Nieuws overslaan"),
    Entity("delay_seconds", "number", "Voorsprong"),
    Entity("fade_out_seconds", "number", "Fade omlaag"),
    Entity("fade_in_seconds", "number", "Fade omhoog"),
    Entity("force_radio_minute", "number", "Uiterlijk terug om minuut"),
)
ENTITY_BY_KEY = {entity.key: entity for entity in ENTITIES}
NUMBER_KEYS = frozenset(e.key for e in ENTITIES if e.component == "number")  # entity key = config key


class CommandRejected(ValueError):
    """An MQTT command value that is not applied; the message says why."""


def _track(now_playing: dict[str, Any]) -> str:
    parts = (str(now_playing.get("artist") or ""), str(now_playing.get("title") or ""))
    return " – ".join(p for p in parts if p)


def _number_text(value: Any) -> str:
    return str(value) if isinstance(value, int) else f"{float(value):g}"


class MqttBridge:
    """Publishes the manager's state to MQTT and turns Home Assistant commands into manager calls."""

    def __init__(
        self,
        manager: RadioStreamManager,
        client_factory: Callable[..., Any] | None = None,
        *,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._manager = manager
        self._factory = client_factory
        self._sleep = sleep
        self._clock = clock
        self._task: asyncio.Task | None = None
        self._client: Any = None
        self._queue: asyncio.Queue | None = None
        self._published: dict[str, str] = {}
        self._publish_lock = asyncio.Lock()
        self._speakers: dict[str, str] = {}  # label -> ip, from the last discovery
        self._favorites: list[str] = []
        self._options_ip: str | None = None  # speaker ip the options were fetched for
        self._options_failed = False
        self._options_retry_at = 0.0
        self._refresh_task: asyncio.Task | None = None
        self._commands: set[asyncio.Task] = set()
        self._password = ""

    # -- lifecycle ----------------------------------------------------------------------------

    async def start(self) -> None:
        cfg = self._manager.config
        if not str(cfg.get("mqtt_host", "")).strip() or self._task is not None:
            return
        import aiomqtt  # lazy: only with a broker set

        self._password = str(cfg.get("mqtt_password", ""))
        self._base = cfg["mqtt_base_topic"]
        self._prefix = cfg["mqtt_discovery_prefix"]
        self._instance = cfg["mqtt_instance_id"]
        self._availability = f"{self._base}/availability"
        self._client_kwargs = {
            "hostname": str(cfg["mqtt_host"]).strip(),
            "port": int(cfg["mqtt_port"]),
            "username": str(cfg.get("mqtt_username", "")) or None,
            "password": self._password or None,
            "identifier": self._instance,
            "will": aiomqtt.Will(self._availability, "offline", qos=1, retain=True),
            "max_queued_incoming_messages": MAX_QUEUED_MESSAGES,  # aiomqtt drops the overflow
        }
        self._queue = self._manager.register_ws()
        self._task = asyncio.create_task(self._run(self._factory or aiomqtt.Client))

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is None:
            return
        client = self._client
        if client is not None:
            # A clean disconnect sends no will, so say "offline" ourselves; other retained states stay.
            try:
                await asyncio.wait_for(client.publish(self._availability, "offline", qos=1, retain=True), STOP_PUBLISH_TIMEOUT_S)
            except Exception as exc:  # noqa: BLE001 - shutting down: nothing to recover
                logger.info("MQTT: offline-melding niet verstuurd (%s)", type(exc).__name__)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        await self._drain_commands(COMMAND_DRAIN_TIMEOUT_S)  # a running Sonos start/stop finishes
        if self._queue is not None:
            self._manager.unregister_ws(self._queue)
            self._queue = None

    async def _drain_commands(self, timeout: float) -> bool:
        """Wait for running commands up to timeout, then cancel the rest; True if any was cancelled."""
        if not self._commands:
            return False
        _, pending = await asyncio.wait(set(self._commands), timeout=timeout)
        for command in pending:
            command.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        return bool(pending)

    # -- connection ---------------------------------------------------------------------------

    def _scrub(self, text: str) -> str:
        return text.replace(self._password, SECRET_MASK) if self._password else text

    async def _run(self, factory: Callable[..., Any]) -> None:
        host, port = self._client_kwargs["hostname"], self._client_kwargs["port"]
        delay = BACKOFF_START_S
        while True:
            connected_at: float | None = None
            try:
                async with factory(**self._client_kwargs) as client:
                    self._client = client
                    connected_at = self._clock()
                    logger.info("MQTT verbonden met %s:%s", host, port)
                    await self._session(client)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - any failure means: wait, then reconnect
                if connected_at is not None and self._clock() - connected_at >= BACKOFF_RESET_AFTER_S:
                    delay = BACKOFF_START_S
                logger.warning(
                    "MQTT-verbinding met %s:%s %s (%s: %s); nieuwe poging over %g s",
                    host,
                    port,
                    "mislukt" if connected_at is None else "verbroken",
                    type(exc).__name__,
                    self._scrub(str(exc)),
                    delay,
                )
            finally:
                self._client = None
            await self._sleep(delay)
            delay = min(delay * 2, BACKOFF_MAX_S)

    async def _session(self, client: Any) -> None:
        assert self._queue is not None
        self._published.clear()
        self._options_ip = None
        while not self._queue.empty():  # queued while offline: the states below are newer
            self._queue.get_nowait()
        await client.subscribe(f"{self._base}/+/set", qos=1)
        await self._publish_discovery(client)
        await self._publish(client, self._availability, "online")
        await self._publish_states(client)  # "Actief" is OFF after a start (spec §5)
        self._maybe_refresh_options(client)
        listener = asyncio.create_task(self._listen(client))
        follower = asyncio.create_task(self._follow(client))
        try:
            done, _ = await asyncio.wait({listener, follower}, return_when=asyncio.FIRST_COMPLETED)
            for finished in done:
                finished.result()
            raise ConnectionError("berichtenstroom gestopt")
        finally:
            for task in (listener, follower, self._refresh_task):
                if task is not None and not task.done():
                    task.cancel()
                    with contextlib.suppress(asyncio.CancelledError, Exception):
                        await task

    async def _follow(self, client: Any) -> None:
        assert self._queue is not None
        while True:
            # The timeout lets a failed options fetch retry even when no state changes.
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._queue.get(), OPTIONS_RETRY_S)
            while not self._queue.empty():
                self._queue.get_nowait()
            self._maybe_refresh_options(client)
            await self._publish_states(client)

    async def _listen(self, client: Any) -> None:
        async for message in client.messages:
            await self._handle(client, message)

    # -- publishing ---------------------------------------------------------------------------

    def _topic(self, entity: Entity, kind: str) -> str:
        return f"{self._base}/{entity.key}/{kind}"

    async def _publish(self, client: Any, topic: str, payload: str) -> None:
        if self._published.get(topic) == payload:
            return
        await client.publish(topic, payload, qos=1, retain=True)
        self._published[topic] = payload

    def _discovery_payload(self, entity: Entity, states: dict[str, str]) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "name": entity.name,
            "unique_id": f"{self._instance}_{entity.key}",
            "device": {
                "identifiers": [self._instance],
                "name": DEVICE_NAME,
                "manufacturer": "Top2000-Non-Stop",
                "model": "Headless",
                "sw_version": APP_VERSION,
            },
            "availability_topic": self._availability,
        }
        if entity.component != "button":
            payload["state_topic"] = self._topic(entity, "state")
        if entity.component != "sensor":
            payload["command_topic"] = self._topic(entity, "set")
        if entity.component == "select":
            payload["options"] = self._options(entity.key, states[entity.key])
        if entity.component == "number":
            spec = KEY_SPECS[entity.key]
            is_int = isinstance(config_module.DEFAULT_CONFIG[entity.key], int)
            payload.update(min=spec.min, max=spec.max, step=1 if is_int else 0.1, mode="box")
            if not is_int:
                payload["unit_of_measurement"] = "s"
        if entity.key == "blocks_skipped":
            payload["state_class"] = "total_increasing"
        return payload

    def _options(self, key: str, state: str) -> list[str]:
        if key == "station":
            return list(STATION_LABELS.values())
        options = list(self._speakers) if key == "speaker" else list(self._favorites)
        return options if state in options else [*options, state]

    async def _publish_discovery(self, client: Any) -> None:
        async with self._publish_lock:
            states = self._states()
            for entity in ENTITIES:
                topic = f"{self._prefix}/{entity.component}/{self._instance}/{entity.key}/config"
                payload = json.dumps(self._discovery_payload(entity, states), ensure_ascii=False)
                await self._publish(client, topic, payload)

    async def _publish_states(self, client: Any) -> None:
        async with self._publish_lock:
            for key, value in self._states().items():
                await self._publish(client, self._topic(ENTITY_BY_KEY[key], "state"), value)

    def _states(self) -> dict[str, str]:
        m = self._manager
        cfg = m.config
        source = m.mode
        if m.mode == "commercial" and m.news_stage == "news_traffic":
            source = "news"
        speaker_ip = str(cfg.get("sonos_speaker_ip", ""))
        speaker = next((label for label, ip in self._speakers.items() if ip == speaker_ip), "")
        states = {
            "active": "ON" if m.sonos_active else "OFF",
            "source": source,
            "radio_now_playing": _track(m.radio_now_playing),
            "spotify_now_playing": "" if m.mode == "radio" else _track(m.sonos_now_playing),
            "blocks_skipped": str(m.blocks_skipped),
            # The manager sets "reconnecting" after a stream failure, together with stream_error.
            "stream": {"live": "live", "reconnecting": "error", "error": "error"}.get(m.stream_status, "connecting"),
            "station": STATION_LABELS[profile_for(cfg).key],
            "speaker": speaker or str(cfg.get("sonos_speaker_name") or "") or SELECT_PLACEHOLDER,
            "playlist": str(cfg.get("sonos_favorite_title") or "") or SELECT_PLACEHOLDER,
            "skip_news": "ON" if cfg.get("skip_news_and_traffic") else "OFF",
        }
        states.update({key: _number_text(cfg[key]) for key in sorted(NUMBER_KEYS)})
        return states

    # -- speaker and playlist options ---------------------------------------------------------

    def _maybe_refresh_options(self, client: Any) -> None:
        if self._refresh_task is not None and not self._refresh_task.done():
            return
        ip = str(self._manager.config.get("sonos_speaker_ip", "")).strip()
        retry = self._options_failed and self._clock() >= self._options_retry_at
        if ip == self._options_ip and not retry:
            return
        self._options_ip = ip
        self._refresh_task = asyncio.create_task(self._refresh_options(client, ip))

    async def _refresh_options(self, client: Any, ip: str) -> None:
        sonos = self._manager.sonos
        failed = False
        try:
            speakers = await asyncio.to_thread(sonos.discover_speakers, ip)
        except Exception as exc:  # noqa: BLE001 - SoCo raises many types; the old list stays
            failed = True
            self._log_options_failure("spelers", exc)
        else:
            found = {str(s["group_label"]): str(s["ip"]) for s in speakers if s.get("group_label") and s.get("ip")}
            if found:
                self._speakers = found
            else:  # discover_speakers swallows its errors: no speaker found is a failure too
                failed = True
        if not ip:
            self._favorites = []
        else:
            try:
                favorites = await asyncio.to_thread(sonos.list_favorites, ip)
            except Exception as exc:  # noqa: BLE001 - as above; a good speaker list is kept
                failed = True
                self._log_options_failure("favorieten", exc)
            else:
                self._favorites = list(dict.fromkeys(str(f["title"]) for f in favorites if f.get("title")))
        self._options_failed = failed
        self._options_retry_at = self._clock() + OPTIONS_RETRY_S
        await self._publish_discovery(client)
        await self._publish_states(client)

    def _log_options_failure(self, what: str, exc: Exception) -> None:
        # Warn once per run of failures: a speaker that is off would otherwise warn every minute.
        level = logging.DEBUG if self._options_failed else logging.WARNING
        logger.log(level, "MQTT: Sonos-%s niet op te halen (%s); later nieuwe poging", what, type(exc).__name__)

    # -- commands -----------------------------------------------------------------------------

    async def _handle(self, client: Any, message: Any) -> None:
        parts = str(message.topic).split("/")
        entity = ENTITY_BY_KEY.get(parts[-2]) if len(parts) >= 2 and parts[-1] == "set" else None
        if entity is None or entity.component == "sensor":
            return
        if message.retain:
            # A retained command replays on every reconnect, e.g. Sonos on after a restart.
            logger.info("MQTT: bewaard commando voor %s genegeerd", entity.name)
            return
        raw = message.payload
        if isinstance(raw, bytes | bytearray | str) and len(raw) > MAX_PAYLOAD_BYTES:
            logger.warning("MQTT: commando voor %s genegeerd: langer dan %d bytes", entity.name, MAX_PAYLOAD_BYTES)
            return
        payload = (raw.decode("utf-8", "replace") if isinstance(raw, bytes | bytearray) else str(raw)).strip()
        # One left over from a dropped session runs first, but a hung one must not block every session.
        if await self._drain_commands(LEFTOVER_COMMAND_TIMEOUT_S):
            logger.warning("MQTT: vorig commando na %g s afgebroken", LEFTOVER_COMMAND_TIMEOUT_S)
        # Shielded: a session drop cancels the listener, not a Sonos start halfway through.
        command = asyncio.create_task(self._run_command(entity, payload))
        self._commands.add(command)
        command.add_done_callback(self._commands.discard)
        await asyncio.shield(command)
        await self._publish_states(client)

    async def _run_command(self, entity: Entity, payload: str) -> None:
        try:
            await self._command(entity, payload)
        except (CommandRejected, ConfigError) as exc:
            logger.warning("MQTT: waarde %r voor %s geweigerd (%s)", payload[:60], entity.name, exc)
        except Exception as exc:  # noqa: BLE001 - a failing command must not end the session
            logger.warning("MQTT: commando voor %s mislukt (%s: %s)", entity.name, type(exc).__name__, self._scrub(str(exc)))

    async def _command(self, entity: Entity, payload: str) -> None:
        m = self._manager
        key = entity.key
        if key == "active":
            if payload == "ON":
                if not m.sonos_active:
                    await m.start_sonos_playback()
            elif payload == "OFF":
                if m.sonos_active:  # inactive: the speaker is the user's, leave it alone (spec §5)
                    await m.stop_sonos_playback()
            else:
                raise CommandRejected("verwacht ON of OFF")
        elif key == "to_spotify":
            if m.mode == "radio":  # as the UI button: only from the radio
                m.set_manual_mode("manual_spotify")
        elif key == "to_radio":
            if m.mode != "radio":
                m.set_manual_mode("radio")
        elif key == "station":
            by_label = {label: k for k, label in STATION_LABELS.items()}
            self._apply({"station": by_label.get(payload, payload)})
        elif key == "skip_news":
            if payload not in ("ON", "OFF"):
                raise CommandRejected("verwacht ON of OFF")
            self._apply({"skip_news_and_traffic": payload == "ON"})
        elif key in NUMBER_KEYS:
            self._apply({key: self._parse_number(key, payload)})
        elif key == "speaker":
            if payload not in self._speakers:
                raise CommandRejected("geen speaker in het huishouden")
            ip = self._speakers[payload]
            if m.sonos_active and ip != str(m.config.get("sonos_speaker_ip", "")):
                await m.stop_sonos_playback()  # as the UI: the old speaker stops before the switch
            # As the UI: picking a speaker also selects Sonos output.
            self._apply({"sonos_speaker_ip": ip, "sonos_speaker_name": payload, "output_mode": "sonos"})
        elif key == "playlist":
            if payload not in self._favorites:
                raise CommandRejected("geen Sonos-favoriet")
            self._apply({"sonos_favorite_title": payload})

    @staticmethod
    def _parse_number(key: str, payload: str) -> int | float:
        try:
            value = float(payload)
        except ValueError:
            raise CommandRejected("geen getal") from None
        if isinstance(config_module.DEFAULT_CONFIG[key], int):
            if not value.is_integer():
                raise CommandRejected("verwacht een geheel getal")
            return int(value)
        return value

    def _apply(self, updates: dict[str, Any]) -> None:
        for key, value in updates.items():
            config_module.STORE.validate(key, value)
        self._manager.update_config(updates)
