from __future__ import annotations

import asyncio
import json
import logging
import os
import queue
import subprocess
import threading
import time
from collections import deque
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, AsyncGenerator

import httpx
import numpy as np

from .clock import now_local, to_local
from .chromecast_controller import ChromecastController
from .config import LOGS_DIR, ConfigError, find_ffmpeg, load_config, public_config, save_config
from .stations import profile_for, resolve_stream_url
from .detector import JingleDetector, SAMPLE_RATE
from .sonos_controller import SonosController
from .sonos_guard import PlayerSnapshot, SonosGuard, Verdict
from .top2000_history import Top2000History

try:
    import av  # type: ignore
except ImportError:
    av = None

logger = logging.getLogger(__name__)
DETECTION_LOG_PATH = LOGS_DIR / "detection_log.jsonl"
# Switches the app makes on its own; only these first check whether the user took over the speaker.
AUTOMATIC_SWITCH_EVENTS = frozenset({"intro", "outro", "safety", "force"})
SONOS_GUARD_INTERVAL_S = 15.0
# A slower speaker read counts as unreachable, so it cannot hold up an automatic switch.
SONOS_GUARD_READ_TIMEOUT_S = 3.0
_SONOS_UNREACHABLE = PlayerSnapshot(reachable=False, state="", track_uri="", media_uri="")


class DelayedAudioBuffer:
    """Thread-safe/async-friendly timestamped ring buffer of raw MP3 chunks."""

    def __init__(self, max_seconds: float = 25.0) -> None:
        self.max_seconds = max_seconds
        self._chunks: deque[tuple[int, float, bytes]] = deque()
        self._seq = 0
        self._lock = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._notify_event: asyncio.Event | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop
        self._notify_event = asyncio.Event()

    def push(self, data: bytes) -> None:
        now = time.monotonic()
        with self._lock:
            self._seq += 1
            self._chunks.append((self._seq, now, data))
            cutoff = now - self.max_seconds
            while self._chunks and self._chunks[0][1] < cutoff:
                self._chunks.popleft()

        if self._loop and self._notify_event:
            def _wake() -> None:
                if self._notify_event is not None:
                    self._notify_event.set()
                    self._notify_event = asyncio.Event()
            try:
                self._loop.call_soon_threadsafe(_wake)
            except RuntimeError:
                pass

    def clear(self) -> None:
        with self._lock:
            self._chunks.clear()

    def buffered_seconds(self) -> float:
        with self._lock:
            if len(self._chunks) < 2:
                return 0.0
            return max(0.0, self._chunks[-1][1] - self._chunks[0][1])

    async def stream_delayed(self, get_delay_fn) -> AsyncGenerator[bytes, None]:
        """Yield raw MP3 bytes delayed by get_delay_fn() seconds behind live ingest."""
        next_seq: int | None = None

        while True:
            delay = max(0.0, min(15.0, float(get_delay_fn())))
            now = time.monotonic()
            target_time = now - delay

            to_send: list[bytes] = []
            wait_seconds = 0.08

            with self._lock:
                if self._chunks:
                    if next_seq is None:
                        # Start slightly earlier (0.5s pre-roll) so browser <audio> starts immediately
                        start_target = target_time - 0.5
                        chosen = self._chunks[0]
                        for item in self._chunks:
                            if item[1] <= start_target:
                                chosen = item
                            else:
                                break
                        # If stream just started and doesn't have `delay` seconds yet, wait until ready
                        if chosen[1] > target_time + 0.15:
                            wait_seconds = min(0.25, chosen[1] - target_time)
                        else:
                            next_seq = chosen[0]

                    if next_seq is not None:
                        # If we fell behind the ring buffer, jump forward cleanly
                        oldest_seq = self._chunks[0][0]
                        if next_seq < oldest_seq:
                            next_seq = oldest_seq

                        for seq, ts, chunk in self._chunks:
                            if seq < next_seq:
                                continue
                            if ts <= target_time:
                                to_send.append(chunk)
                                next_seq = seq + 1
                            else:
                                wait_seconds = min(0.2, max(0.02, ts - target_time))
                                break

            if to_send:
                yield b"".join(to_send)
            else:
                ev = self._notify_event
                if ev is not None:
                    try:
                        await asyncio.wait_for(ev.wait(), timeout=wait_seconds)
                    except asyncio.TimeoutError:
                        pass
                else:
                    await asyncio.sleep(wait_seconds)


def _server_port() -> int:
    """PORT from the environment (the port Sonos/Chromecast fetch the stream from); empty means 8000."""
    raw = os.environ.get("PORT", "").strip()
    if not raw:
        return 8000
    try:
        port = int(raw)
    except ValueError:
        port = 0
    if not 1 <= port <= 65535:
        raise ConfigError(f"Ongeldige waarde voor PORT: {raw!r} (verwacht een geheel getal tussen 1 en 65535)")
    return port


class RadioStreamManager:
    """Manages live Radio 2 stream ingest, jingle detection, state machine, and WS clients."""

    def __init__(self) -> None:
        self.config: dict[str, Any] = load_config()
        self.detector = JingleDetector()
        self.audio_buffer = DelayedAudioBuffer(max_seconds=25.0)
        self.sonos = SonosController()
        self.chromecast = ChromecastController()
        self.top2000 = Top2000History()
        self.sonos_active: bool = False
        self.chromecast_active: bool = False
        self._sonos_switch_task: asyncio.Task | None = None
        self._chromecast_switch_task: asyncio.Task | None = None
        self.sonos_guard = SonosGuard()
        self._sonos_guard_task: asyncio.Task | None = None
        self._last_own_switch_at: float = float("-inf")
        self._last_own_uri: str = ""
        self._own_switches_running: int = 0
        self._last_not_stopped_at: float = float("-inf")
        self._guard_read: asyncio.Future[PlayerSnapshot] | None = None  # at most one snapshot thread
        self._guard_read_started: float = float("-inf")
        self._sonos_unreachable_logged: bool = False
        self.server_port: int = _server_port()
        self._oembed_cache: dict[str, str] = {}
        self.radio_now_playing: dict[str, Any] = {
            "source": profile_for(self.config).name,
            "title": "",
            "artist": "",
            "artwork_url": "",
            "top2000_peak": None,
        }
        self.sonos_now_playing: dict[str, Any] = {
            "source": "Sonos",
            "title": "",
            "artist": "",
            "artwork_url": "",
            "top2000_peak": None,
        }

        self.mode: str = "radio"  # "radio" | "commercial" | "manual_spotify"
        self._stream_status: str = "stopped"  # "stopped" | "connecting" | "live" | "reconnecting" | "error"
        self._stream_gap_at: float = time.monotonic()  # when the stream was last not live
        self.stream_error: str = ""

        self._running = False
        self._loop: asyncio.AbstractEventLoop | None = None
        self._ingest_task: asyncio.Task | None = None
        self._broadcast_task: asyncio.Task | None = None
        self._ws_clients: set[asyncio.Queue] = set()

        # Live detection telemetry
        self._last_intro_score: float = 0.0
        self._last_intro_full_score: float = 0.0
        self._last_intro_core_score: float = 0.0
        self._last_intro_name: str = ""
        self._last_outro_score: float = 0.0
        self._last_outro_name: str = ""
        self._audio_level: float = 0.0
        self._peak_intro_window: deque[tuple[float, float]] = deque()
        self._peak_outro_window: deque[tuple[float, float]] = deque()
        self.score_history: deque[dict[str, Any]] = deque(maxlen=150)

        # Persistent diagnostic logging (1 Hz bucket peaks + all events -> logs/detection_log.jsonl)
        self._log_lock = threading.Lock()
        self._log_bucket_intro: float = 0.0
        self._log_bucket_intro_full: float = 0.0
        self._log_bucket_intro_core: float = 0.0
        self._log_bucket_outro: float = 0.0
        self._log_bucket_silence_ms: int = 0
        self._log_bucket_min_rms: float = 1.0
        self._log_bucket_flux_sum: float = 0.0
        self._log_bucket_crest_sum: float = 0.0
        self._log_bucket_chunks: int = 0
        self._log_last_sample_at: float = 0.0
        self._log_last_near_intro_at: float = 0.0
        self._log_last_near_outro_at: float = 0.0
        self._current_radio_track: str = ""
        self._current_track_start: str = ""
        self._current_track_end: str = ""
        self._track_poll_task: asyncio.Task | None = None

        # Rolling 60-second micro-silence tracker (commercial spot-pause detector)
        self._pause_sec_start: float = 0.0
        self._pause_sec_sil_ms: int = 0
        self._pause_window_60s: deque[tuple[float, int]] = deque(maxlen=65)
        self._spot_pauses_60s: int = 0

        # State timing & safety net
        self._commercial_started_at: float | None = None
        self._phase_started_at: float | None = None
        self._last_switch_at: float = 0.0
        self._outros_heard_in_break: int = 0
        self._last_intro_heard_at: float = 0.0
        self._last_outro_heard_at: float = 0.0
        self._last_timer_dt: datetime | None = None
        self._news_stage: str = ""  # "" | "news_traffic" | "second_block"
        self._news_started_at: float | None = None
        self._started_mid_commercial: bool = False

        # Daily stats & event log
        self.blocks_skipped: int = 0
        self.total_commercial_seconds: float = 0.0
        self.events: deque[dict[str, Any]] = deque(maxlen=100)

    def load_jingles(self) -> dict[str, Any]:
        info = self.detector.reload_templates()
        self._add_event(
            "info",
            f"Jingles geladen: {len(info['intro'])} intro, {len(info['outro'])} outro.",
        )
        return info

    @property
    def station_name(self) -> str:
        return profile_for(self.config).name

    @property
    def news_stage(self) -> str:
        return self._news_stage

    @property
    def stream_status(self) -> str:
        return self._stream_status

    @stream_status.setter
    def stream_status(self, value: str) -> None:
        if value != "live" or self._stream_status != "live":
            self._stream_gap_at = time.monotonic()
        self._stream_status = value

    def update_config(self, updates: dict[str, Any]) -> dict[str, Any]:
        old_station = profile_for(self.config).key
        old_url = resolve_stream_url(self.config)
        self.config = save_config(updates)
        new_url = resolve_stream_url(self.config)
        if profile_for(self.config).key != old_station:
            self._apply_station_change()
        elif old_url != new_url and self._running:
            self._add_event("info", f"Radiostream gewijzigd naar {new_url}")
            asyncio.create_task(self.restart_stream())
        self._broadcast({"type": "config", "config": public_config(self.config)})
        return self.config

    def _apply_station_change(self) -> None:
        """Back to radio with the break state of a fresh start, then reconnect on the new station."""
        name = self.station_name
        for task in (self._sonos_switch_task, self._chromecast_switch_task):
            if task and not task.done():
                task.cancel()
        # While running, the restart below cancels switch tasks, so the output is re-pointed after it.
        self._switch_mode(
            "radio", f"Zender gewijzigd naar {name}", "info", fade_start_delay_ms=0, schedule_output=not self._running
        )
        self._commercial_started_at = None
        self._phase_started_at = None
        self._news_stage = ""
        self._news_started_at = None
        self._outros_heard_in_break = 0
        self._started_mid_commercial = False
        self._last_intro_heard_at = 0.0
        self._last_outro_heard_at = 0.0
        self._last_intro_score = self._last_outro_score = 0.0
        self._peak_intro_window.clear()
        self._peak_outro_window.clear()
        self.detector.reset_stream_state()
        self._pause_window_60s.clear()
        self._spot_pauses_60s = 0
        self._pause_sec_start = 0.0
        self._pause_sec_sil_ms = 0
        self._current_radio_track = ""
        self._current_track_start = ""
        self._current_track_end = ""
        self.radio_now_playing = {
            "source": name,
            "title": "",
            "artist": "",
            "artwork_url": "",
            "top2000_peak": None,
        }
        if self._running:
            asyncio.create_task(self._restart_for_station())

    async def _restart_for_station(self) -> None:
        await self.restart_stream()
        if self.config.get("output_mode") == "sonos" and self.sonos_active:
            self._schedule_sonos_switch("radio", 0)
        elif self.config.get("output_mode") == "chromecast" and self.chromecast_active:
            self._schedule_chromecast_switch("radio", 0)

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self.audio_buffer.bind_loop(self._loop)
        if not self.detector.intro_templates and not self.detector.outro_templates:
            try:
                await asyncio.to_thread(self.load_jingles)
            except Exception as exc:
                self._add_event("error", f"Kon jingles niet laden: {exc}")

        if self._running:
            return
        self._running = True
        self._write_diag_log(
            {
                "kind": "session_start",
                "intro_threshold": self.config.get("intro_threshold", 0.48),
                "outro_threshold": self.config.get("outro_threshold", 0.48),
                "skip_news_and_traffic": self.config.get("skip_news_and_traffic", False),
                "safety_timeout_minutes": self.config.get("safety_timeout_minutes", 8.0),
                "output_mode": self.config.get("output_mode", "browser"),
                "jingles": self.detector.list_jingles(),
            }
        )
        self._ingest_task = asyncio.create_task(self._ingest_loop())
        self._broadcast_task = asyncio.create_task(self._telemetry_loop())
        self._track_poll_task = asyncio.create_task(self._track_poll_loop())
        self._sonos_guard_task = asyncio.create_task(self._sonos_guard_loop())

    async def stop(self) -> None:
        self._running = False
        for task in (
            self._ingest_task,
            self._broadcast_task,
            self._sonos_switch_task,
            self._chromecast_switch_task,
            self._track_poll_task,
            self._sonos_guard_task,
        ):
            if task and not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        self._ingest_task = None
        self._broadcast_task = None
        self._sonos_switch_task = None
        self._chromecast_switch_task = None
        self._track_poll_task = None
        self._sonos_guard_task = None
        self.stream_status = "stopped"
        self.audio_buffer.clear()

    async def restart_stream(self) -> None:
        await self.stop()
        await self.start()

    def register_ws(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=50)
        self._ws_clients.add(q)
        return q

    def unregister_ws(self, q: asyncio.Queue) -> None:
        self._ws_clients.discard(q)

    def _broadcast(self, payload: dict[str, Any]) -> None:
        dead: list[asyncio.Queue] = []
        for q in list(self._ws_clients):
            try:
                q.put_nowait(payload)
            except asyncio.QueueFull:
                try:
                    q.get_nowait()
                    q.put_nowait(payload)
                except Exception:
                    dead.append(q)
        for q in dead:
            self._ws_clients.discard(q)

    def _write_diag_log(self, record: dict[str, Any]) -> None:
        """Append a compact JSON line to logs/detection_log.jsonl for offline accuracy analysis."""
        try:
            mode = self.config.get("diag_log", "full")
            if mode == "off" or (mode == "events" and record.get("kind") == "sample"):
                return
            ts = now_local().replace(tzinfo=None).isoformat(timespec="seconds")
            line = json.dumps({"ts": ts, **record}, ensure_ascii=False) + "\n"
            max_bytes = int(self.config.get("diag_log_max_mb", 50)) * 1024 * 1024
            with self._log_lock:
                path = DETECTION_LOG_PATH
                path.parent.mkdir(parents=True, exist_ok=True)
                try:
                    size = path.stat().st_size
                except FileNotFoundError:
                    size = 0
                if size and size + len(line.encode("utf-8")) > max_bytes:
                    os.replace(path, path.with_name(path.name + ".1"))
                with path.open("a", encoding="utf-8") as f:
                    f.write(line)
        except Exception:
            pass

    @staticmethod
    def _upgrade_artwork_url(url: str) -> str:
        u = (url or "").strip()
        if not u:
            return ""
        if "ab67616d00001e02" in u:
            return u.replace("ab67616d00001e02", "ab67616d0000b273")
        if "ab67616d00004851" in u:
            return u.replace("ab67616d00004851", "ab67616d0000b273")
        if "npo-artistdb.b-cdn.net" in u:
            return u.split("?")[0] + "?aspect_ratio=1%3A1&width=800&height=800"
        return u

    async def _fetch_spotify_hd_cover(self, client: httpx.AsyncClient, spotify_url: str) -> str:
        clean = (spotify_url or "").strip()
        if not clean.startswith("https://open.spotify.com/"):
            return ""
        if clean in self._oembed_cache:
            return self._oembed_cache[clean]
        try:
            r = await client.get(
                "https://open.spotify.com/oembed",
                params={"url": clean},
                timeout=5.0,
            )
            if r.status_code == 200:
                thumb = str(r.json().get("thumbnail_url") or "")
                hd = self._upgrade_artwork_url(thumb)
                if hd:
                    self._oembed_cache[clean] = hd
                    return hd
        except Exception:
            pass
        return ""

    async def poll_sonos_now_playing_once(self) -> dict[str, Any] | None:
        speaker_ip = str(self.config.get("sonos_speaker_ip", "")).strip()
        if not speaker_ip or self.config.get("output_mode") != "sonos":
            return None
        info = await asyncio.to_thread(self.sonos.get_now_playing, speaker_ip)
        if not info:
            return None
        info["top2000_peak"] = self.top2000.lookup(info.get("artist", ""), info.get("title", ""))
        if info != self.sonos_now_playing:
            self.sonos_now_playing = info
            self._broadcast(
                {
                    "type": "now_playing",
                    "radio_now_playing": self.radio_now_playing,
                    "sonos_now_playing": self.sonos_now_playing,
                }
            )
        return info

    async def _track_poll_loop(self) -> None:
        """Politely fetch the active station's current track (with HD cover + Top 2000 stats) and Sonos Now Playing."""
        headers = {"User-Agent": "Top2000NonStop/1.0", "Accept": "application/json"}
        tick = 0
        while self._running:
            try:
                if tick % 3 == 0:
                    async with httpx.AsyncClient(timeout=8.0) as client:
                        resp = await client.get(profile_for(self.config).tracks_api_url, headers=headers)
                        if resp.status_code == 200:
                            data = resp.json()
                            items = data.get("data") if isinstance(data, dict) else data
                            if isinstance(items, list) and items:
                                first = items[0]
                                song = first.get("song") if isinstance(first.get("song"), dict) else first
                                artist = str(song.get("artist") or first.get("artist") or "").strip()
                                title = str(song.get("title") or first.get("title") or "").strip()
                                start_dt = str(
                                    first.get("startdatetime")
                                    or first.get("start_time")
                                    or first.get("started_at")
                                    or ""
                                ).strip()
                                end_dt = str(
                                    first.get("enddatetime")
                                    or first.get("end_time")
                                    or first.get("ended_at")
                                    or ""
                                ).strip()
                                spotify_url = str(first.get("spotify_url") or song.get("spotify_url") or "").strip()
                                npo_art = str(
                                    first.get("image_url_400x400")
                                    or first.get("image_url_200x200")
                                    or ""
                                ).strip()
                                combined = f"{artist} - {title}".strip(" -")
                                if combined and (
                                    combined != self._current_radio_track
                                    or start_dt != self._current_track_start
                                    or not self.radio_now_playing.get("artwork_url")
                                ):
                                    hd_art = await self._fetch_spotify_hd_cover(client, spotify_url)
                                    if not hd_art:
                                        hd_art = self._upgrade_artwork_url(npo_art)
                                    self._current_radio_track = combined
                                    self._current_track_start = start_dt
                                    self._current_track_end = end_dt
                                    self.radio_now_playing = {
                                        "source": self.station_name,
                                        "title": title,
                                        "artist": artist,
                                        "artwork_url": hd_art,
                                        "top2000_peak": self.top2000.lookup(artist, title),
                                    }
                                    self._broadcast(
                                        {
                                            "type": "now_playing",
                                            "radio_now_playing": self.radio_now_playing,
                                            "sonos_now_playing": self.sonos_now_playing,
                                        }
                                    )
                                    self._write_diag_log(
                                        {
                                            "kind": "track",
                                            "track": combined,
                                            "track_start": start_dt,
                                            "track_end": end_dt,
                                            "mode": self.mode,
                                        }
                                    )

                if self.mode != "radio" and self.config.get("output_mode") == "sonos":
                    await self.poll_sonos_now_playing_once()
            except asyncio.CancelledError:
                break
            except Exception:
                pass
            tick += 1
            await asyncio.sleep(5.0)

    def _add_event(
        self,
        event_type: str,
        message: str,
        score: float | None = None,
        jingle: str | None = None,
    ) -> dict[str, Any]:
        entry = {
            "time": datetime.now().strftime("%H:%M:%S"),
            "type": event_type,
            "message": message,
            "score": round(score, 3) if score is not None else None,
            "jingle": jingle,
        }
        self.events.appendleft(entry)
        self._write_diag_log(
            {
                "kind": "event",
                "event_type": event_type,
                "mode": self.mode,
                "news_stage": self._news_stage,
                "score": entry["score"],
                "jingle": jingle,
                "message": message,
                "track": self._current_radio_track,
            }
        )
        return entry

    def get_snapshot(self) -> dict[str, Any]:
        now = time.monotonic()
        commercial_elapsed = 0.0
        safety_remaining = None
        if self.mode == "commercial" and self._commercial_started_at is not None:
            commercial_elapsed = max(0.0, now - self._commercial_started_at)
            safety_remaining = self._compute_safety_remaining(now)

        return {
            "type": "state",
            "mode": self.mode,
            "news_stage": self._news_stage,
            "outros_heard": self._outros_heard_in_break,
            "stream_status": self.stream_status,
            "stream_error": self.stream_error,
            "station": profile_for(self.config).key,
            "station_name": self.station_name,
            "buffered_seconds": round(self.audio_buffer.buffered_seconds(), 1),
            "sonos_active": self.sonos_active,
            "chromecast_active": self.chromecast_active,
            "intro_score": round(self._get_peak_score(self._peak_intro_window, self._last_intro_score), 3),
            "intro_name": self._last_intro_name,
            "outro_score": round(self._get_peak_score(self._peak_outro_window, self._last_outro_score), 3),
            "outro_name": self._last_outro_name,
            "audio_level": self._audio_level,
            "commercial_elapsed": round(commercial_elapsed, 1),
            "safety_remaining": round(safety_remaining, 1) if safety_remaining is not None else None,
            "stats": {
                "blocks_skipped": self.blocks_skipped,
                "total_commercial_seconds": round(
                    self.total_commercial_seconds + (commercial_elapsed if self.mode == "commercial" else 0.0),
                    1,
                ),
            },
            "config": public_config(self.config),
            "jingles": self.detector.list_jingles(),
            "events": list(self.events),
            "history": list(self.score_history),
            "radio_now_playing": self.radio_now_playing,
            "sonos_now_playing": self.sonos_now_playing,
        }

    def _get_peak_score(self, window: deque[tuple[float, float]], fallback: float) -> float:
        now = time.monotonic()
        while window and now - window[0][0] > 0.65:
            window.popleft()
        if not window:
            return fallback
        return max(v for _, v in window)

    def _switch_mode(
        self,
        new_mode: str,
        reason: str,
        event_type: str,
        fade_start_delay_ms: int = 0,
        score: float | None = None,
        jingle: str | None = None,
        now_override: float | None = None,
        dt_override: datetime | None = None,
        is_mid_break: bool = False,
        schedule_output: bool = True,
        detection: bool = False,
    ) -> None:
        now = time.monotonic() if now_override is None else now_override
        prev_mode = self.mode
        cur_min = (to_local(dt_override) if dt_override else now_local()).minute
        already_after_news = 2 <= cur_min <= 12

        if prev_mode == "commercial" and self._commercial_started_at is not None:
            self.total_commercial_seconds += max(0.0, now - self._commercial_started_at)
            self._commercial_started_at = None
            self._phase_started_at = None
            self._outros_heard_in_break = 0
            self._news_stage = ""
            self._news_started_at = None

        if new_mode == "manual_spotify":
            self._news_started_at = None
            self._started_mid_commercial = True
            if already_after_news:
                self._outros_heard_in_break = 1
                self._news_stage = "second_block"
            else:
                self._outros_heard_in_break = 0
                self._news_stage = ""

        if new_mode == "commercial":
            self._commercial_started_at = now
            self._phase_started_at = now
            self._started_mid_commercial = is_mid_break
            if not is_mid_break:
                self._last_intro_heard_at = now
            self._news_started_at = None
            if already_after_news:
                self._outros_heard_in_break = 1
                self._news_stage = "second_block"
            else:
                self._outros_heard_in_break = 0
                self._news_stage = ""
            self.blocks_skipped += 1

        if new_mode == "radio":
            self._started_mid_commercial = False

        self.mode = new_mode
        self._last_switch_at = now
        ev = self._add_event(event_type, reason, score=score, jingle=jingle)

        crossfade_ms = int(max(0.2, float(self.config.get("crossfade_seconds", 2.0))) * 1000)
        self._broadcast(
            {
                "type": "switch",
                "mode": new_mode,
                "previous_mode": prev_mode,
                "reason": reason,
                "fade_start_delay_ms": max(0, int(fade_start_delay_ms)),
                "crossfade_ms": crossfade_ms,
                "new_track": bool(self.config.get("new_track_each_break", False)),
                "event": ev,
            }
        )

        if not schedule_output:
            return
        if self.config.get("output_mode") == "sonos" and self.sonos_active:
            sonos_delay_ms = fade_start_delay_ms
            if detection:
                # Fade-out must finish when the tune reaches the speaker.
                delay_s = float(self.config.get("delay_seconds", 4.0))
                fade_out_s = float(self.config.get("fade_out_seconds", 1.0))
                sonos_delay_ms = int(max(0.0, delay_s - fade_out_s) * 1000)
            self._schedule_sonos_switch(new_mode, sonos_delay_ms, guarded=event_type in AUTOMATIC_SWITCH_EVENTS)
        elif self.config.get("output_mode") == "chromecast" and self.chromecast_active:
            self._schedule_chromecast_switch(new_mode, fade_start_delay_ms)

    def _schedule_chromecast_switch(self, target_mode: str, fade_start_delay_ms: int) -> None:
        if self._chromecast_switch_task and not self._chromecast_switch_task.done():
            self._chromecast_switch_task.cancel()

        async def _run() -> None:
            try:
                if fade_start_delay_ms > 0:
                    await asyncio.sleep(fade_start_delay_ms / 1000.0)
                if target_mode == "radio":
                    await self._execute_chromecast_radio()
                else:
                    # Stop Radio 2 on Chromecast cleanly; browser handles Spotify Connect transfer
                    host = str(self.config.get("chromecast_ip", "")).strip()
                    port = int(self.config.get("chromecast_port", 8009) or 8009)
                    fade_s = float(self.config.get("crossfade_seconds", 1.5))
                    if host:
                        await asyncio.to_thread(self.chromecast.fade_out_and_stop, host, port, fade_s)
            except asyncio.CancelledError:
                pass
            except Exception as exc:
                logger.warning("Chromecast omschakelfout: %s", exc)
                ev = self._add_event("error", f"Chromecast fout: {exc}")
                self._broadcast({"type": "event", "event": ev})

        try:
            loop = self._loop or asyncio.get_running_loop()
            self._chromecast_switch_task = loop.create_task(_run())
        except RuntimeError:
            pass

    async def _execute_chromecast_radio(self) -> dict[str, Any]:
        host = str(self.config.get("chromecast_ip", "")).strip()
        port = int(self.config.get("chromecast_port", 8009) or 8009)
        name = str(self.config.get("chromecast_name", "")).strip() or host
        if not host:
            raise ValueError("Kies eerst een Chromecast in Instellingen.")
        res = await asyncio.to_thread(
            self.chromecast.play_radio,
            host,
            port,
            self.server_port,
            bool(self.config.get("sonos_use_delayed_stream", True)),
            resolve_stream_url(self.config),
            name,
            self.station_name,
        )
        ev = self._add_event("info", f"Chromecast ({res['device']}) speelt {self.station_name} ({res['stream_label']})")
        self._broadcast({"type": "event", "event": ev})
        return res

    async def start_chromecast_playback(self) -> dict[str, Any]:
        self.chromecast_active = True
        try:
            if self.mode == "radio":
                return await self._execute_chromecast_radio()
            return {"ok": True, "mode": self.mode}
        except Exception:
            self.chromecast_active = False
            raise

    async def stop_chromecast_playback(self) -> None:
        self.chromecast_active = False
        if self._chromecast_switch_task and not self._chromecast_switch_task.done():
            self._chromecast_switch_task.cancel()
        host = str(self.config.get("chromecast_ip", "")).strip()
        port = int(self.config.get("chromecast_port", 8009) or 8009)
        if host:
            try:
                await asyncio.to_thread(self.chromecast.stop, host, port)
                ev = self._add_event("info", "Chromecast gestopt")
                self._broadcast({"type": "event", "event": ev})
            except Exception as exc:
                logger.warning("Kon Chromecast niet stoppen: %s", exc)

    def _schedule_sonos_switch(self, target_mode: str, fade_start_delay_ms: int, guarded: bool = False) -> None:
        if self._sonos_switch_task and not self._sonos_switch_task.done():
            self._sonos_switch_task.cancel()

        async def _run() -> None:
            try:
                if fade_start_delay_ms > 0:
                    await asyncio.sleep(fade_start_delay_ms / 1000.0)
                if guarded and not await self._sonos_left_to_app(join_read=True):
                    return
                await self._execute_sonos_mode(target_mode)
            except asyncio.CancelledError:
                pass
            except Exception as exc:
                logger.warning("Sonos omschakelfout: %s", exc)
                ev = self._add_event("error", f"Sonos fout: {exc}")
                self._broadcast({"type": "event", "event": ev})

        try:
            loop = self._loop or asyncio.get_running_loop()
            self._sonos_switch_task = loop.create_task(_run())
        except RuntimeError:
            pass

    async def _execute_sonos_mode(self, target_mode: str) -> dict[str, Any]:
        speaker_ip = str(self.config.get("sonos_speaker_ip", "")).strip()
        if not speaker_ip:
            raise ValueError("Kies eerst een Sonos-speaker in het Sonos-paneel.")

        self._own_switches_running += 1
        try:
            return await self._play_sonos_mode(speaker_ip, target_mode)
        finally:
            self._own_switches_running -= 1
            self._last_own_switch_at = time.monotonic()

    async def _play_sonos_mode(self, speaker_ip: str, target_mode: str) -> dict[str, Any]:
        fade_out_s = float(self.config.get("fade_out_seconds", 1.0))
        fade_in_s = float(self.config.get("fade_in_seconds", 1.0))
        if target_mode == "radio":
            res = await asyncio.to_thread(
                self.sonos.play_radio,
                speaker_ip,
                self.server_port,
                bool(self.config.get("sonos_use_delayed_stream", True)),
                resolve_stream_url(self.config),
                fade_out_s,
                fade_in_s,
                station_name=self.station_name,
            )
            self._last_own_uri = str(res.get("uri", ""))
            ev = self._add_event("info", f"Sonos ({res['speaker']}) speelt {self.station_name} ({res['stream_label']})")
            self._broadcast({"type": "event", "event": ev})
            return res
        else:
            fav_title = str(self.config.get("sonos_favorite_title", "")).strip()
            if not fav_title:
                raise ValueError("Kies eerst een Sonos Favoriet (Spotify-afspeellijst) in het Sonos-paneel.")
            res = await asyncio.to_thread(
                self.sonos.play_favorite,
                speaker_ip,
                fav_title,
                bool(self.config.get("new_track_each_break", False)),
                fade_out_s,
                fade_in_s,
            )
            self._last_own_uri = str(res.get("uri", ""))
            detail = res.get("detail", "op shuffle")
            ev = self._add_event("info", f"Sonos ({res['speaker']}) speelt '{res['favorite']}' ({detail})")
            self._broadcast({"type": "event", "event": ev})
            return res

    async def start_sonos_playback(self) -> dict[str, Any]:
        self.sonos_active = True
        try:
            return await self._execute_sonos_mode(self.mode)
        except Exception:
            self.sonos_active = False
            raise

    async def stop_sonos_playback(self) -> None:
        self.sonos_active = False
        if self._sonos_switch_task and not self._sonos_switch_task.done():
            self._sonos_switch_task.cancel()
        speaker_ip = str(self.config.get("sonos_speaker_ip", "")).strip()
        if speaker_ip:
            try:
                await asyncio.to_thread(self.sonos.stop, speaker_ip)
                ev = self._add_event("info", "Sonos gepauzeerd")
                self._broadcast({"type": "event", "event": ev})
            except Exception as exc:
                logger.warning("Kon Sonos niet pauzeren: %s", exc)
            finally:
                self._last_own_switch_at = time.monotonic()

    async def check_sonos_once(self) -> None:
        """Periodic check, so an intervention shows before the next break."""
        if not self.sonos_active or self.config.get("output_mode") != "sonos":
            return
        if self._sonos_switch_task and not self._sonos_switch_task.done():
            return  # a scheduled switch checks the speaker itself right before it plays
        await self._sonos_left_to_app()

    async def _sonos_left_to_app(self, join_read: bool = False) -> bool:
        """False when the app must not switch: it is inactive, or the user took over (it goes inactive now).

        join_read: wait for a read already in flight (before a switch) instead of counting it as unreachable.
        """
        speaker_ip = str(self.config.get("sonos_speaker_ip", "")).strip()
        if not speaker_ip:
            return True
        snap, started = await self._read_sonos_snapshot(speaker_ip, join_read)
        if not self.sonos_active:
            return False
        if self._own_switches_running or self._last_own_switch_at >= started:
            return True  # the app played or stopped meanwhile: this snapshot may show a half-done switch
        verdict = self.sonos_guard.decide(
            snap,
            now=time.monotonic(),
            last_own_switch_at=self._last_own_switch_at,
            stream_live=self.stream_status == "live",
            own_uri=self._last_own_uri,
            last_not_stopped_at=self._last_not_stopped_at,
            last_stream_gap_at=self._stream_gap_at,
            stream_delay_s=float(self.config.get("delay_seconds", 4.0)),
        )
        if snap.reachable and snap.state != "STOPPED":
            self._last_not_stopped_at = started
        if verdict is Verdict.UNREACHABLE:
            if not self._sonos_unreachable_logged:
                logger.warning("Sonos niet bereikbaar; app blijft actief en probeert het opnieuw")
                self._sonos_unreachable_logged = True
            return True
        self._sonos_unreachable_logged = False
        if verdict is Verdict.USER_INTERVENED:
            self.sonos_active = False
            ev = self._add_event("info", f"Sonos met rust gelaten: {SonosGuard.reason(snap)}")
            self._broadcast({"type": "event", "event": ev})
            return False
        return True

    async def _read_sonos_snapshot(self, speaker_ip: str, join_read: bool) -> tuple[PlayerSnapshot, float]:
        """The snapshot and when its read started. At most one read runs; each gets the same time bound
        from its start, after which it counts as unreachable."""
        read = self._guard_read
        if read is None or read.done():
            read = asyncio.ensure_future(asyncio.to_thread(self.sonos.get_transport_snapshot, speaker_ip))
            read.add_done_callback(lambda f: f.cancelled() or f.exception())  # no "never retrieved" warning
            self._guard_read, self._guard_read_started = read, time.monotonic()
        elif not join_read:
            return _SONOS_UNREACHABLE, self._guard_read_started
        started = self._guard_read_started
        remaining = SONOS_GUARD_READ_TIMEOUT_S - (time.monotonic() - started)
        if remaining <= 0:
            return _SONOS_UNREACHABLE, started
        try:
            # Shielded: a timeout must not drop the reference while the thread still runs.
            return await asyncio.wait_for(asyncio.shield(read), remaining), started
        except TimeoutError:
            return _SONOS_UNREACHABLE, started

    async def _sonos_guard_loop(self) -> None:
        while self._running:
            try:
                await asyncio.sleep(SONOS_GUARD_INTERVAL_S)
                await self.check_sonos_once()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.debug("Sonos-controle mislukt: %s", exc)

    def set_manual_mode(self, target_mode: str, mid_break: bool = False) -> dict[str, Any]:
        if target_mode not in ("radio", "manual_spotify", "commercial"):
            raise ValueError("Ongeldige modus")
        if target_mode == "commercial":
            self._switch_mode(
                "commercial",
                f"Direct naar Spotify (lopend reclameblok) — keert bij outro automatisch terug naar {self.station_name}",
                "manual",
                fade_start_delay_ms=0,
                is_mid_break=mid_break,
            )
        elif target_mode == "manual_spotify":
            self._switch_mode(
                "manual_spotify",
                "Handmatig overgeschakeld naar Spotify",
                "manual",
                fade_start_delay_ms=0,
                is_mid_break=True,
            )
        else:
            self._switch_mode(
                "radio",
                f"Handmatig teruggeschakeld naar {self.station_name}",
                "manual",
                fade_start_delay_ms=0,
            )
        return self.get_snapshot()

    def _compute_safety_remaining(self, now: float) -> float | None:
        if self.mode != "commercial" or self._commercial_started_at is None:
            return None
        if self._news_stage == "news_traffic" and self._news_started_at is not None:
            # Wait up to 5 min after Outro 1 for a 2nd commercial block (news+traffic is ~3 min)
            return max(0.0, 300.0 - (now - self._news_started_at))
        timeout_s = float(self.config.get("safety_timeout_minutes", 8.0)) * 60.0
        base = self._phase_started_at if self._phase_started_at is not None else self._commercial_started_at
        return max(0.0, timeout_s - (now - base))

    def _news_window_end_minute(self) -> int:
        configured = int(self.config.get("news_window_end_minute", -1))
        return configured if configured != -1 else profile_for(self.config).news_window_end_minute

    @staticmethod
    def _is_top_of_hour_news_window(dt: datetime | None = None, end_minute: int = 2) -> bool:
        """True around the top of the hour (:58 through :<end_minute>), when news & traffic start."""
        cur = to_local(dt) if dt else now_local()
        return cur.minute >= 58 or cur.minute <= end_minute

    @staticmethod
    def _is_commercial_window(dt: datetime | None = None) -> bool:
        """True during Radio 2's hourly commercial/news window (:54 through :12)."""
        cur = to_local(dt) if dt else now_local()
        return cur.minute >= 54 or cur.minute <= 12

    def _effective_intro_threshold(self, dt: datetime | None = None) -> float:
        """Adaptive intro threshold calibrated on 10 day+night NPO Radio 2 replays:
        - Daytime/evening (06:00-23:59) inside :54-:12: base - 8% (min 36%, default 37%)
        - Overnight (00:00-05:59) or mid-hour (:13-:53): base + 5% (max 65%, default 50%).
        """
        cur = to_local(dt) if dt else now_local()
        base = float(self.config.get("intro_threshold", 0.45))
        if cur.hour >= 6 and self._is_commercial_window(cur):
            return max(0.36, round(base - 0.08, 3))
        return min(0.65, round(base + 0.05, 3))

    def _update_spot_pause_tracker(self, now: float, silence_ms: int) -> int:
        """Track how many 1-second buckets in the last 60s had >= 160ms of micro-silence."""
        if self._pause_sec_start == 0.0:
            self._pause_sec_start = now
        self._pause_sec_sil_ms += max(0, int(silence_ms))
        if (now - self._pause_sec_start) >= 1.0:
            has_pause = 1 if self._pause_sec_sil_ms >= 160 else 0
            self._pause_window_60s.append((now, has_pause))
            self._pause_sec_start = now
            self._pause_sec_sil_ms = 0
            cutoff = now - 60.0
            while self._pause_window_60s and self._pause_window_60s[0][0] < cutoff:
                self._pause_window_60s.popleft()
            self._spot_pauses_60s = sum(v for _, v in self._pause_window_60s)
        return self._spot_pauses_60s

    def _handle_outro_during_commercial(
        self,
        now: float,
        score: float,
        jingle_name: str,
        fade_delay_ms: int,
        is_simulation: bool = False,
        current_dt: datetime | None = None,
    ) -> None:
        skip_news = bool(self.config.get("skip_news_and_traffic", False))
        prefix = "Test-simulatie: " if is_simulation else ""
        window_end = self._news_window_end_minute()
        in_news_window = True if is_simulation else self._is_top_of_hour_news_window(current_dt, window_end)

        if skip_news and self._outros_heard_in_break == 0 and in_news_window:
            self._outros_heard_in_break = 1
            self._last_outro_heard_at = now
            self._news_stage = "news_traffic"
            self._news_started_at = now
            self._phase_started_at = now
            ev = self._add_event(
                "outro",
                f"{prefix}Outro 1/2 rond heel uur herkend ({jingle_name}, {int(score * 100)}%) — nieuws & verkeer worden overgeslagen (wacht op 2e outro)",
                score=score,
                jingle=jingle_name,
            )
            self._broadcast({"type": "event", "event": ev})
            return

        if skip_news and self._outros_heard_in_break == 0 and not in_news_window:
            reason = f"Reclame-outro buiten nieuws-venster (:58-:{window_end:02d}) herkend ({jingle_name}, {int(score * 100)}%) -> {self.station_name}"
        else:
            label = "Outro 2/2" if (skip_news and self._outros_heard_in_break >= 1) else "Reclame-outro"
            reason = f"{prefix}{label} herkend ({jingle_name}, {int(score * 100)}%) -> {self.station_name}"

        self._switch_mode(
            "radio",
            reason,
            "outro",
            fade_start_delay_ms=fade_delay_ms,
            score=score,
            jingle=jingle_name,
            now_override=now,
            detection=not is_simulation,
        )

    def simulate_detection(self, kind: str) -> dict[str, Any]:
        """Simulate an intro or outro detection so the user can test crossfade & Spotify immediately."""
        now = time.monotonic()
        if kind == "intro":
            self._last_intro_score = 0.92
            self._peak_intro_window.append((now, 0.92))
            if self.mode == "commercial" and self._news_stage == "news_traffic":
                self._news_stage = "second_block"
                self._news_started_at = None
                self._phase_started_at = now
                ev = self._add_event(
                    "intro",
                    "Test-simulatie: 2e reclame-intro herkend (na nieuws/verkeer) — blijft op Spotify tot 2e outro",
                    score=0.92,
                    jingle="simulatie",
                )
                self._broadcast({"type": "event", "event": ev})
            else:
                self._switch_mode(
                    "commercial",
                    "Test-simulatie: reclame-intro herkend -> Spotify",
                    "intro",
                    fade_start_delay_ms=0,
                    score=0.92,
                    jingle="simulatie",
                )
        elif kind == "outro":
            self._last_outro_score = 0.91
            self._peak_outro_window.append((now, 0.91))
            if self.mode == "commercial":
                self._handle_outro_during_commercial(now, 0.91, "simulatie", 0, is_simulation=True)
            else:
                self._switch_mode(
                    "radio",
                    f"Test-simulatie: reclame-outro herkend -> {self.station_name}",
                    "outro",
                    fade_start_delay_ms=0,
                    score=0.91,
                    jingle="simulatie",
                )
        else:
            raise ValueError("Gebruik 'intro' of 'outro'")
        return self.get_snapshot()

    def _on_detection_result(
        self,
        res: dict[str, Any],
        now_override: float | None = None,
        dt_override: datetime | None = None,
    ) -> None:
        now = time.monotonic() if now_override is None else now_override
        intro_score = float(res["intro_score"])
        intro_full = float(res.get("intro_full_score", intro_score))
        intro_core = float(res.get("intro_core_score", 0.0))
        outro_score = float(res["outro_score"])
        self._last_intro_score = intro_score
        self._last_intro_full_score = intro_full
        self._last_intro_core_score = intro_core
        self._last_intro_name = str(res["intro_name"])
        self._last_outro_score = outro_score
        self._last_outro_name = str(res["outro_name"])
        self._audio_level = float(res["audio_level"])

        self._peak_intro_window.append((now, intro_score))
        self._peak_outro_window.append((now, outro_score))

        spot_pauses = self._update_spot_pause_tracker(now, int(res.get("silence_ms", 0)))

        # Track 1-second peak buckets & acoustic features for diagnostic log
        if intro_score > self._log_bucket_intro:
            self._log_bucket_intro = intro_score
        if intro_full > self._log_bucket_intro_full:
            self._log_bucket_intro_full = intro_full
        if intro_core > self._log_bucket_intro_core:
            self._log_bucket_intro_core = intro_core
        if outro_score > self._log_bucket_outro:
            self._log_bucket_outro = outro_score
        self._log_bucket_silence_ms += int(res.get("silence_ms", 0))
        chunk_min_rms = float(res.get("min_rms", 1.0))
        if chunk_min_rms < self._log_bucket_min_rms:
            self._log_bucket_min_rms = chunk_min_rms
        self._log_bucket_flux_sum += float(res.get("spectral_flux", 0.0))
        self._log_bucket_crest_sum += float(res.get("crest", 0.0))
        self._log_bucket_chunks += 1

        intro_thresh = self._effective_intro_threshold(dt_override)
        outro_thresh = float(self.config.get("outro_threshold", 0.55))
        cooldown = float(self.config.get("cooldown_seconds", 12.0))
        delay_s = float(self.config.get("delay_seconds", 4.0))
        crossfade_s = float(self.config.get("crossfade_seconds", 2.0))

        # Log notable peaks (>= 26%) that stayed below threshold so we can spot near-misses & false-alarm margin
        if 0.26 <= intro_score < intro_thresh and (now - self._log_last_near_intro_at) >= 10.0:
            self._log_last_near_intro_at = now
            self._write_diag_log(
                {
                    "kind": "near_miss",
                    "which": "intro",
                    "score": round(intro_score, 3),
                    "full": round(intro_full, 3),
                    "core": round(intro_core, 3),
                    "jingle": res["intro_name"],
                    "mode": self.mode,
                    "track": self._current_radio_track,
                }
            )
        if 0.30 <= outro_score < outro_thresh and (now - self._log_last_near_outro_at) >= 10.0:
            self._log_last_near_outro_at = now
            self._write_diag_log(
                {
                    "kind": "near_miss",
                    "which": "outro",
                    "score": round(outro_score, 3),
                    "jingle": res["outro_name"],
                    "mode": self.mode,
                    "track": self._current_radio_track,
                }
            )

        since_switch = now - self._last_switch_at

        if self.mode == "radio":
            base_intro = float(self.config.get("intro_threshold", 0.45))
            intro_dominates = (intro_score >= outro_score + 0.03) or (intro_score >= base_intro)
            if intro_score >= intro_thresh and intro_dominates and since_switch >= cooldown:
                fade_delay_ms = int(max(0.0, delay_s - crossfade_s) * 1000)
                self._switch_mode(
                    "commercial",
                    f"Reclame-intro herkend ({res['intro_name']}, {int(intro_score * 100)}%) -> Spotify",
                    "intro",
                    fade_start_delay_ms=fade_delay_ms,
                    score=intro_score,
                    jingle=res["intro_name"],
                    now_override=now,
                    dt_override=dt_override,
                    detection=True,
                )

        elif self.mode in ("commercial", "manual_spotify"):
            skip_news = bool(self.config.get("skip_news_and_traffic", False))
            cur_min = (to_local(dt_override) if dt_override else now_local()).minute
            # Detect Intro 2 after news/traffic.
            # If Outro 1 was missed, only allow fallback Intro 2 after :02 (minute 2..12) so an
            # Outro 1 at :59-:01 can never accidentally masquerade as Intro 2.
            can_detect_intro2 = (
                (self._news_stage == "news_traffic" and (now - self._last_outro_heard_at) >= 15.0)
                or (skip_news and self._news_stage == "" and since_switch >= 150.0 and 2 <= cur_min <= 12)
            )
            if can_detect_intro2 and intro_score >= intro_thresh and intro_score > outro_score + 0.05:
                self._outros_heard_in_break = max(1, self._outros_heard_in_break)
                self._news_stage = "second_block"
                self._news_started_at = None
                self._phase_started_at = now
                self._last_intro_heard_at = now
                ev = self._add_event(
                    "intro",
                    f"2e reclame-intro herkend ({res['intro_name']}, {int(intro_score * 100)}%) na nieuws/verkeer — blijft op Spotify tot 2e outro",
                    score=intro_score,
                    jingle=res["intro_name"],
                )
                self._broadcast({"type": "event", "event": ev})
            elif (
                self._news_stage == "news_traffic"
                and (now - self._last_outro_heard_at) >= 90.0
                and spot_pauses >= 7
            ):
                # Backup acoustic confirmation: >= 7 micro-silence spot breaks/min after news
                # proves commercial block 2 has started even if Radio 2 skipped/talked over Intro 2.
                self._outros_heard_in_break = max(1, self._outros_heard_in_break)
                self._news_stage = "second_block"
                self._news_started_at = None
                self._phase_started_at = now
                ev = self._add_event(
                    "intro",
                    f"2e reclameblok bevestigd via spot-pauzes ({spot_pauses} pauzes/min na nieuws) — blijft op Spotify tot 2e outro",
                    score=None,
                    jingle="spot-pauzes",
                )
                self._broadcast({"type": "event", "event": ev})

            # Require >= 20s in active commercial phase (Block 1 or Block 2) and >= 10s since
            # any intro match so an intro jingle tail (~50% outro score 1s later) never triggers Outro 2/2.
            elif outro_score >= outro_thresh and since_switch >= 5.0 and (now - self._last_outro_heard_at) >= 10.0:
                min_phase_s = 20.0 if (self.mode == "commercial" and not self._started_mid_commercial) else 5.0
                phase_base = self._phase_started_at if self._phase_started_at is not None else self._last_switch_at
                if (now - phase_base) >= min_phase_s and (now - self._last_intro_heard_at) >= 10.0:
                    fade_delay_ms = int(max(0.0, delay_s - crossfade_s * 0.6) * 1000)
                    self._handle_outro_during_commercial(
                        now,
                        outro_score,
                        res["outro_name"],
                        fade_delay_ms,
                        is_simulation=False,
                        current_dt=dt_override,
                    )

    @staticmethod
    def _boundary_passed(prev: datetime, cur: datetime, minute: int) -> bool:
        """True if a local xx:MM:00 lies in (prev, cur]. Compared in UTC, where it is unambiguous
        across DST changes (Amsterdam offsets are whole hours, so the UTC minute is the same)."""
        end = cur.astimezone(UTC)
        boundary = end.replace(minute=minute, second=0, microsecond=0)
        if boundary > end:
            boundary -= timedelta(hours=1)
        return prev.astimezone(UTC) < boundary <= end

    def check_timers(self, now: float, dt: datetime | None = None) -> None:
        """Safety net: fixed return minute, normal block timeout and 'no 2nd block after news' timeout."""
        cur = to_local(dt) if dt is not None else now_local()
        prev, self._last_timer_dt = self._last_timer_dt, cur
        if self.mode != "commercial" or self._commercial_started_at is None:
            return
        minute = int(self.config.get("force_radio_minute", -1))
        if minute >= 0 and prev is not None and self._boundary_passed(prev, cur, minute):
            self._switch_mode(
                "radio",
                f"Vast terugkeertijdstip (:{minute:02d}) -> automatisch terug naar {self.station_name}",
                "force",
                fade_start_delay_ms=0,
                now_override=now,
                dt_override=dt,
            )
            return
        if self._news_stage == "news_traffic" and self._news_started_at is not None:
            if (now - self._news_started_at) >= 300.0:
                self._switch_mode(
                    "radio",
                    f"Geen 2e reclameblok herkend binnen 5 min na outro 1 -> automatisch terug naar {self.station_name}",
                    "safety",
                    fade_start_delay_ms=0,
                    now_override=now,
                    dt_override=dt,
                )
        else:
            timeout_min = float(self.config.get("safety_timeout_minutes", 8.0))
            base = self._phase_started_at if self._phase_started_at is not None else self._commercial_started_at
            if timeout_min > 0 and (now - base) >= timeout_min * 60.0:
                self._switch_mode(
                    "radio",
                    f"Automatisch terugschakelen: na {timeout_min:g} min automatisch terug naar {self.station_name}",
                    "safety",
                    fade_start_delay_ms=0,
                    now_override=now,
                    dt_override=dt,
                )

    async def _telemetry_loop(self) -> None:
        """Broadcast live telemetry at 5 Hz and enforce the safety-net timeout."""
        while self._running:
            try:
                now = time.monotonic()
                self.check_timers(now)

                if self.stream_status == "live" and (now - self._log_last_sample_at) >= 1.0:
                    self._log_last_sample_at = now
                    chunks = max(1, self._log_bucket_chunks)
                    self._write_diag_log(
                        {
                            "kind": "sample",
                            "mode": self.mode,
                            "news_stage": self._news_stage,
                            "intro": round(self._log_bucket_intro, 3),
                            "intro_full": round(self._log_bucket_intro_full, 3),
                            "intro_core": round(self._log_bucket_intro_core, 3),
                            "outro": round(self._log_bucket_outro, 3),
                            "audio": round(self._audio_level, 3),
                            "min_rms": round(self._log_bucket_min_rms, 4) if self._log_bucket_chunks > 0 else 0.0,
                            "silence_ms": self._log_bucket_silence_ms,
                            "flux": round(self._log_bucket_flux_sum / chunks, 3),
                            "crest": round(self._log_bucket_crest_sum / chunks, 2),
                            "track": self._current_radio_track,
                            "track_start": self._current_track_start,
                        }
                    )
                    self._log_bucket_intro = 0.0
                    self._log_bucket_intro_full = 0.0
                    self._log_bucket_intro_core = 0.0
                    self._log_bucket_outro = 0.0
                    self._log_bucket_silence_ms = 0
                    self._log_bucket_min_rms = 1.0
                    self._log_bucket_flux_sum = 0.0
                    self._log_bucket_crest_sum = 0.0
                    self._log_bucket_chunks = 0

                intro_peak = round(self._get_peak_score(self._peak_intro_window, self._last_intro_score), 3)
                outro_peak = round(self._get_peak_score(self._peak_outro_window, self._last_outro_score), 3)

                point = {
                    "t": round(time.time(), 2),
                    "intro": intro_peak,
                    "outro": outro_peak,
                }
                self.score_history.append(point)

                commercial_elapsed = 0.0
                safety_remaining = None
                if self.mode == "commercial" and self._commercial_started_at is not None:
                    commercial_elapsed = max(0.0, now - self._commercial_started_at)
                    safety_remaining = self._compute_safety_remaining(now)

                self._broadcast(
                    {
                        "type": "tick",
                        "mode": self.mode,
                        "station": profile_for(self.config).key,
                        "station_name": self.station_name,
                        "news_stage": self._news_stage,
                        "outros_heard": self._outros_heard_in_break,
                        "stream_status": self.stream_status,
                        "stream_error": self.stream_error,
                        "buffered_seconds": round(self.audio_buffer.buffered_seconds(), 1),
                        "sonos_active": self.sonos_active,
                        "chromecast_active": self.chromecast_active,
                        "intro_score": intro_peak,
                        "intro_name": self._last_intro_name,
                        "outro_score": outro_peak,
                        "outro_name": self._last_outro_name,
                        "audio_level": self._audio_level,
                        "commercial_elapsed": round(commercial_elapsed, 1),
                        "safety_remaining": round(safety_remaining, 1) if safety_remaining is not None else None,
                        "stats": {
                            "blocks_skipped": self.blocks_skipped,
                            "total_commercial_seconds": round(
                                self.total_commercial_seconds
                                + (commercial_elapsed if self.mode == "commercial" else 0.0),
                                1,
                            ),
                        },
                        "point": point,
                    }
                )
            except Exception as exc:
                logger.exception("Telemetry loop error: %s", exc)
            await asyncio.sleep(0.2)

    async def _ingest_loop(self) -> None:
        """Continuously fetch Icecast MP3 stream, fill delayed buffer, and decode PCM (PyAV or FFmpeg)."""
        backoff = 1.0
        while self._running:
            url = resolve_stream_url(self.config)
            self.stream_status = "connecting"
            self.stream_error = ""
            self.detector.reset_stream_state()

            ffmpeg_proc: subprocess.Popen | None = None
            mp3_queue: queue.Queue[bytes | None] = queue.Queue(maxsize=120)
            stop_threads = threading.Event()
            writer_thread: threading.Thread | None = None
            reader_thread: threading.Thread | None = None

            try:
                use_pyav = av is not None
                ffmpeg_bin = None if use_pyav else find_ffmpeg()
                timeout = httpx.Timeout(connect=8.0, read=15.0, write=10.0, pool=10.0)
                headers = {"User-Agent": "Radio2ReclameVervanger/1.0"}

                async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
                    async with client.stream("GET", url, headers=headers) as resp:
                        resp.raise_for_status()

                        if use_pyav:
                            def _pyav_worker() -> None:
                                assert av is not None
                                codec = av.CodecContext.create("mp3", "r")
                                resampler = av.AudioResampler(format="flt", layout="mono", rate=SAMPLE_RATE)
                                target_samples = int(SAMPLE_RATE * 0.2)
                                buf_parts: list[np.ndarray] = []
                                buf_len = 0
                                try:
                                    while not stop_threads.is_set():
                                        item = mp3_queue.get()
                                        if item is None:
                                            break
                                        try:
                                            packets = codec.parse(item)
                                        except Exception:
                                            continue
                                        for pkt in packets:
                                            try:
                                                frames = codec.decode(pkt)
                                            except Exception:
                                                continue
                                            for frame in frames:
                                                for rframe in resampler.resample(frame):
                                                    arr = rframe.to_ndarray().reshape(-1).astype(np.float32, copy=False)
                                                    if len(arr):
                                                        buf_parts.append(arr.copy())
                                                        buf_len += len(arr)
                                        if buf_len >= target_samples:
                                            pcm = np.concatenate(buf_parts)
                                            buf_parts.clear()
                                            buf_len = 0
                                            res = self.detector.process_pcm(pcm)
                                            if self._loop:
                                                self._loop.call_soon_threadsafe(self._on_detection_result, res)
                                except Exception as exc:
                                    logger.warning("PyAV PCM worker error: %s", exc)

                            reader_thread = threading.Thread(target=_pyav_worker, daemon=True)
                            reader_thread.start()
                        else:
                            assert ffmpeg_bin is not None
                            ffmpeg_proc = subprocess.Popen(
                                [
                                    ffmpeg_bin,
                                    "-hide_banner",
                                    "-loglevel",
                                    "error",
                                    "-f",
                                    "mp3",
                                    "-i",
                                    "pipe:0",
                                    "-ac",
                                    "1",
                                    "-ar",
                                    str(SAMPLE_RATE),
                                    "-f",
                                    "f32le",
                                    "pipe:1",
                                ],
                                stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL,
                                bufsize=0,
                            )

                            def _stdin_writer() -> None:
                                assert ffmpeg_proc is not None and ffmpeg_proc.stdin is not None
                                try:
                                    while not stop_threads.is_set():
                                        item = mp3_queue.get()
                                        if item is None:
                                            break
                                        ffmpeg_proc.stdin.write(item)
                                        ffmpeg_proc.stdin.flush()
                                except Exception:
                                    pass
                                finally:
                                    try:
                                        ffmpeg_proc.stdin.close()
                                    except Exception:
                                        pass

                            def _stdout_reader() -> None:
                                assert ffmpeg_proc is not None and ffmpeg_proc.stdout is not None
                                chunk_bytes = int(SAMPLE_RATE * 0.2) * 4
                                remainder = b""
                                try:
                                    while not stop_threads.is_set():
                                        raw = ffmpeg_proc.stdout.read(chunk_bytes)
                                        if not raw:
                                            break
                                        data = remainder + raw
                                        aligned = (len(data) // 4) * 4
                                        remainder = data[aligned:]
                                        if aligned == 0:
                                            continue
                                        pcm = np.frombuffer(data[:aligned], dtype=np.float32).copy()
                                        res = self.detector.process_pcm(pcm)
                                        if self._loop:
                                            self._loop.call_soon_threadsafe(self._on_detection_result, res)
                                except Exception as exc:
                                    logger.warning("PCM reader error: %s", exc)

                            writer_thread = threading.Thread(target=_stdin_writer, daemon=True)
                            reader_thread = threading.Thread(target=_stdout_reader, daemon=True)
                            writer_thread.start()
                            reader_thread.start()

                        self.stream_status = "live"
                        self.stream_error = ""
                        backoff = 1.0
                        self._add_event("info", f"Verbonden met {self.station_name} live stream")

                        async for chunk in resp.aiter_bytes(chunk_size=4096):
                            if not self._running:
                                break
                            if not chunk:
                                continue
                            self.audio_buffer.push(chunk)
                            try:
                                mp3_queue.put_nowait(chunk)
                            except queue.Full:
                                pass

            except asyncio.CancelledError:
                break
            except Exception as exc:
                self.stream_status = "reconnecting"
                self.stream_error = str(exc)
                logger.warning("Stream verbinding verbroken (%s), herverbinden in %.1fs...", exc, backoff)
                self._add_event("warning", f"Stream onderbroken, opnieuw verbinden... ({exc})")
            finally:
                stop_threads.set()
                try:
                    mp3_queue.put_nowait(None)
                except Exception:
                    pass
                if ffmpeg_proc is not None:
                    try:
                        ffmpeg_proc.terminate()
                        ffmpeg_proc.wait(timeout=2)
                    except Exception:
                        try:
                            ffmpeg_proc.kill()
                        except Exception:
                            pass
                if writer_thread and writer_thread.is_alive():
                    writer_thread.join(timeout=1)
                if reader_thread and reader_thread.is_alive():
                    reader_thread.join(timeout=1)

            if self._running:
                await asyncio.sleep(backoff)
                backoff = min(10.0, backoff * 1.8)
