from __future__ import annotations

import json
import logging
import math
import os
import re
import shutil
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .stations import PROFILES

logger = logging.getLogger(__name__)

IS_FROZEN = bool(getattr(sys, "frozen", False))
if IS_FROZEN:
    BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    BASE_DIR = Path(os.environ.get("LOCALAPPDATA") or str(Path.home())) / "Top2000NonStop"
    STATIC_DIR = BUNDLE_DIR / "app" / "static"
    BUNDLED_JINGLES_DIR: Path | None = BUNDLE_DIR / "jingles"
else:
    BUNDLE_DIR = Path(__file__).resolve().parent.parent
    BASE_DIR = BUNDLE_DIR
    STATIC_DIR = Path(__file__).resolve().parent / "static"
    BUNDLED_JINGLES_DIR = None

JINGLES_DIR = BASE_DIR / "jingles"
INTRO_DIR = JINGLES_DIR / "intro"
OUTRO_DIR = JINGLES_DIR / "outro"
# NONSTOP_DATA_DIR moves config.json and logs/ (a container volume); jingles stay under BASE_DIR.
DATA_DIR = Path(os.environ.get("NONSTOP_DATA_DIR") or BASE_DIR)
LOGS_DIR = DATA_DIR / "logs"
CONFIG_PATH = DATA_DIR / "config.json"

AUDIO_EXTENSIONS = {".mp4", ".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac", ".webm"}

DEFAULT_CONFIG: dict[str, Any] = {
    "station": "radio2",  # "radio2" or "3fm"; see app/stations.py
    "stream_url": "",  # empty follows the station; a custom URL overrides it
    "intro_threshold": 0.45,
    "outro_threshold": 0.44,
    "delay_seconds": 4.0,
    "crossfade_seconds": 2.0,
    "fade_out_seconds": 1.0,  # Sonos: volume down before the switch
    "fade_in_seconds": 1.0,  # Sonos: volume up after the switch
    "safety_timeout_minutes": 8.0,
    "force_radio_minute": -1,  # return to the radio at xx:MM:00 while in a block; -1 = off
    "cooldown_seconds": 12.0,
    "diag_log": "full",  # detection log: "full", "events" (no 1 Hz samples) or "off"
    "diag_log_max_mb": 50,  # rotate detection_log.jsonl to .1 above this size
    "skip_news_and_traffic": True,
    "news_window_end_minute": -1,  # last minute of the :58 news window; -1 follows the station
    "new_track_each_break": False,
    "spotify_client_id": "",
    "spotify_playlist_uri": "spotify:playlist:3nHt0eHClQi5TXfNTMonAu",
    "spotify_playlist_name": "Verdwenen uit de Top 2000 (2026)",
    "volume_radio": 0.85,
    "volume_spotify": 0.80,
    "output_mode": "browser",  # "browser", "sonos", or "chromecast"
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
    "mqtt_host": "",  # empty: no MQTT bridge
    "mqtt_port": 1883,
    "mqtt_username": "",
    "mqtt_password": "",
    "mqtt_base_topic": "top2000-nonstop",
    "mqtt_discovery_prefix": "homeassistant",
    "mqtt_instance_id": "top2000-nonstop",
}

SECRET_MASK = "********"
TOPIC_PATTERN = r"[A-Za-z0-9_-]+(/[A-Za-z0-9_-]+)*"
# One topic level: HA discovery reads <prefix>/<component>/<node_id>/<object_id>/config.
SEGMENT_PATTERN = r"[A-Za-z0-9_-]+"


@dataclass(frozen=True)
class KeySpec:
    """Constraints on top of the type that DEFAULT_CONFIG implies."""

    choices: tuple | None = None
    min: float | None = None
    max: float | None = None
    pattern: str | None = None  # full match for str values
    writable: bool = True  # False: env only, never from REST/MQTT or config.json
    secret: bool = False  # never leaves the process, not even in an error message


KEY_SPECS: dict[str, KeySpec] = {
    "station": KeySpec(choices=("radio2", "3fm")),
    "output_mode": KeySpec(choices=("browser", "sonos", "chromecast")),
    "intro_threshold": KeySpec(min=0, max=1),
    "outro_threshold": KeySpec(min=0, max=1),
    "volume_radio": KeySpec(min=0, max=1),
    "volume_spotify": KeySpec(min=0, max=1),
    "delay_seconds": KeySpec(min=0, max=20),
    "crossfade_seconds": KeySpec(min=0, max=10),
    "fade_out_seconds": KeySpec(min=0, max=10),
    "fade_in_seconds": KeySpec(min=0, max=10),
    "safety_timeout_minutes": KeySpec(min=0, max=60),
    "force_radio_minute": KeySpec(min=-1, max=59),
    "cooldown_seconds": KeySpec(min=0, max=120),
    "diag_log": KeySpec(choices=("full", "events", "off")),
    "diag_log_max_mb": KeySpec(min=1, max=10000),
    "news_window_end_minute": KeySpec(min=-1, max=12),
    "chromecast_port": KeySpec(min=1, max=65535),
    # Env only: a REST-writable broker host would send the broker login to any host on the LAN.
    "mqtt_host": KeySpec(writable=False),
    "mqtt_port": KeySpec(min=1, max=65535, writable=False),
    "mqtt_username": KeySpec(writable=False),
    "mqtt_password": KeySpec(writable=False, secret=True),
    "mqtt_base_topic": KeySpec(pattern=TOPIC_PATTERN, writable=False),
    "mqtt_discovery_prefix": KeySpec(pattern=TOPIC_PATTERN, writable=False),
    "mqtt_instance_id": KeySpec(pattern=SEGMENT_PATTERN, writable=False),
}
_NO_SPEC = KeySpec()

# Once in config.json these stay there, also at their default value.
STICKY_KEYS = frozenset({"fade_out_seconds", "fade_in_seconds"})
# Next to config.json: the crossfade migration ran for this data dir (config.json holds overrides only).
FADE_MIGRATION_MARKER = ".fade-migrated"

ENV_PREFIX = "NONSTOP_"
_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off"}


class ConfigError(ValueError):
    """An invalid configuration value; the (Dutch) message names the key."""


def public_config(cfg: Mapping[str, Any]) -> dict[str, Any]:
    """The config as it may leave the process: without the env-only keys, which the UI never reads."""
    return {
        key: value
        for key, value in cfg.items()
        if KEY_SPECS.get(key, _NO_SPEC).writable and not KEY_SPECS.get(key, _NO_SPEC).secret
    }


def _expectation(default: Any, spec: KeySpec | None) -> str:
    if spec is not None and spec.choices is not None:
        return "verwacht een van: " + ", ".join(str(c) for c in spec.choices)
    if spec is not None and spec.pattern == SEGMENT_PATTERN:
        return "verwacht letters, cijfers, _ en -, zonder /"
    if spec is not None and spec.pattern is not None:
        return "verwacht letters, cijfers, _ en -, delen gescheiden door /"
    if isinstance(default, bool):
        return "verwacht ja/nee (true/false)"
    if isinstance(default, int | float):
        kind = "een geheel getal" if isinstance(default, int) else "een getal"
        if spec is not None and spec.min is not None and spec.max is not None:
            return f"verwacht {kind} tussen {spec.min:g} en {spec.max:g}"
        return f"verwacht {kind}"
    return "verwacht tekst"


class ConfigStore:
    """Effective config = DEFAULT_CONFIG, then NONSTOP_* env, then the overrides in config.json."""

    def __init__(
        self,
        path: Path = CONFIG_PATH,
        environ: Mapping[str, str] | None = None,
        defaults: Mapping[str, Any] | None = None,
    ) -> None:
        self.path = Path(path)
        self._defaults = dict(DEFAULT_CONFIG if defaults is None else defaults)
        self._environ = os.environ if environ is None else environ
        self._warned: set[str] = set()
        self._unsaved: dict[str, Any] = {}  # migrated values that could not be written
        self._base = self._build_base()
        self._warn_unknown_env()
        self._warn_masked_env(self._read_overrides())
        self._migrate_crossfade()

    # -- public API ---------------------------------------------------------------------------

    def base(self) -> dict[str, Any]:
        return dict(self._base)

    def effective(self) -> dict[str, Any]:
        return {**self._base, **self._unsaved, **self._read_overrides()}

    def validate(self, key: str, value: Any) -> Any:
        return self._coerce(key, value, label=key)

    def apply(self, updates: dict[str, Any]) -> dict[str, Any]:
        for key in updates:
            if key in self._defaults and not KEY_SPECS.get(key, _NO_SPEC).writable:
                raise ConfigError(f"{key} is alleen in te stellen met omgevingsvariabele {self._env_name(key)}")
        checked = {key: self.validate(key, val) for key, val in updates.items() if key in self._defaults}
        overrides = {**self._unsaved, **self._read_overrides(), **checked}
        overrides = {
            k: v
            for k, v in overrides.items()
            if k in STICKY_KEYS or self._canonical(k, v) != self._canonical(k, self._base[k])
        }
        self._write(overrides)
        self._unsaved = {}
        return {**self._base, **overrides}

    # -- internals ----------------------------------------------------------------------------

    @staticmethod
    def _canonical(key: str, value: Any) -> Any:
        """A profile's own stream URL means "follow the station", the same as empty."""
        if key == "stream_url" and value in {p.stream_url for p in PROFILES.values()}:
            return ""
        return value

    def _warn_once(self, message: str, *args: Any) -> None:
        if (text := message % args) not in self._warned:
            self._warned.add(text)
            logger.warning("%s", text)

    def _env_name(self, key: str) -> str:
        return ENV_PREFIX + key.upper()

    def _build_base(self) -> dict[str, Any]:
        base = dict(self._defaults)
        for key, default in self._defaults.items():
            name = self._env_name(key)
            raw = self._environ.get(name, "")
            if raw == "":
                continue
            base[key] = self._coerce(key, self._parse_env(key, default, raw, name), label=name)
        return base

    def _parse_env(self, key: str, default: Any, raw: str, name: str) -> Any:
        try:
            if isinstance(default, bool):
                lowered = raw.strip().lower()
                if lowered in _TRUE:
                    return True
                if lowered in _FALSE:
                    return False
                raise ValueError(raw)
            if isinstance(default, int):
                return int(raw.strip())
            if isinstance(default, float):
                return float(raw.strip())
        except ValueError:
            raise self._error(key, name, raw, _expectation(default, KEY_SPECS.get(key))) from None
        return raw

    def _error(self, key: str, label: str, value: Any, expectation: str) -> ConfigError:
        shown = "" if KEY_SPECS.get(key, _NO_SPEC).secret or "password" in key.lower() else f": {value!r}"
        return ConfigError(f"Ongeldige waarde voor {label}{shown} ({expectation})")

    def _coerce(self, key: str, value: Any, label: str) -> Any:
        default = self._defaults[key]
        spec = KEY_SPECS.get(key)
        expectation = _expectation(default, spec)
        ok = False
        if isinstance(default, bool):
            ok = isinstance(value, bool)
        elif isinstance(default, int):
            ok = isinstance(value, int) and not isinstance(value, bool)
        elif isinstance(default, float):
            ok = isinstance(value, int | float) and not isinstance(value, bool)
            if ok:
                try:
                    value = float(value)
                except OverflowError:  # an int beyond float range
                    ok = False
                else:
                    ok = math.isfinite(value)
        else:
            ok = isinstance(value, str)
        if ok and spec is not None:
            if spec.choices is not None and value not in spec.choices:
                ok = False
            if spec.min is not None and value < spec.min:
                ok = False
            if spec.max is not None and value > spec.max:
                ok = False
            if spec.pattern is not None and not re.fullmatch(spec.pattern, value):
                ok = False
        if not ok:
            raise self._error(key, label, value, expectation)
        return value

    def _warn_unknown_env(self) -> None:
        known = {self._env_name(key) for key in self._defaults} | {ENV_PREFIX + "DATA_DIR"}
        for name in self._environ:
            if name.startswith(ENV_PREFIX) and name not in known:
                logger.warning("Onbekende omgevingsvariabele %s wordt genegeerd", name)

    def _warn_masked_env(self, overrides: dict[str, Any]) -> None:
        for key, value in overrides.items():
            name = self._env_name(key)
            if self._environ.get(name, "") == "" or self._canonical(key, value) == self._canonical(key, self._base[key]):
                continue
            logger.warning(
                "Instelling %s uit config.json (via de webinterface) overschrijft omgevingsvariabele %s",
                key,
                name,
            )

    def _read_overrides(self) -> dict[str, Any]:
        """Valid, known keys of config.json; an old full upstream file reads as overrides too."""
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            self._warn_once("config.json kon niet worden gelezen en wordt genegeerd")
            return {}
        if not isinstance(saved, dict):
            return {}
        overrides: dict[str, Any] = {}
        for key, value in saved.items():
            if key not in self._defaults:
                continue
            if not KEY_SPECS.get(key, _NO_SPEC).writable:
                self._warn_once(
                    "config.json: %s is alleen in te stellen met omgevingsvariabele %s; waarde genegeerd",
                    key,
                    self._env_name(key),
                )
                continue
            try:
                checked = self.validate(key, value)
            except ConfigError as exc:
                self._warn_once("config.json: %s; waarde genegeerd", exc)
                continue
            # A profile URL in an old full file is not an override: it must not mask NONSTOP_STREAM_URL.
            if key == "stream_url" and checked and self._canonical(key, checked) == "":
                continue
            overrides[key] = checked
        return overrides

    def _migrate_crossfade(self) -> None:
        """Upstream derived both Sonos fades from crossfade_seconds; keep that sound for old files.

        Runs once per data dir. Only a derived value that differs from the default is written.
        """
        marker = self.path.with_name(FADE_MIGRATION_MARKER)
        if marker.exists():
            return
        overrides = self._read_overrides()
        changed: dict[str, Any] = {}
        if "crossfade_seconds" in overrides and not STICKY_KEYS & overrides.keys():
            fade = min(2.5, max(0.3, overrides["crossfade_seconds"] * 0.5))
            changed = {k: fade for k in STICKY_KEYS if fade != self._defaults[k]}
        try:
            if changed:
                self._write({**overrides, **changed})
        except OSError as exc:
            logger.warning(
                "Fade-instellingen (overgenomen van crossfade) konden niet in config.json worden opgeslagen (%s); "
                "de app gaat verder met de waarden in het geheugen",
                exc,
            )
            self._unsaved = changed  # no marker either: the next start tries again
        else:
            try:
                marker.parent.mkdir(parents=True, exist_ok=True)
                marker.touch()
            except OSError as exc:
                logger.warning("Fade-overname niet gemarkeerd (%s); hij draait bij de volgende start opnieuw", exc)
        if changed:
            self._warn_masked_env(changed)

    def _write(self, overrides: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(overrides, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(self.path)


def _build_store() -> ConfigStore:
    try:
        return ConfigStore(CONFIG_PATH, os.environ)
    except ConfigError as exc:
        logger.critical("%s", exc)
        raise SystemExit(1) from None


STORE = _build_store()


def load_config() -> dict[str, Any]:
    return STORE.effective()


def ensure_bundled_jingles() -> None:
    """When running as a standalone .exe, copy bundled intro/outro jingles into user data dir if empty."""
    INTRO_DIR.mkdir(parents=True, exist_ok=True)
    OUTRO_DIR.mkdir(parents=True, exist_ok=True)
    if BUNDLED_JINGLES_DIR is None or not BUNDLED_JINGLES_DIR.exists():
        return
    for sub, dst in (("intro", INTRO_DIR), ("outro", OUTRO_DIR)):
        src = BUNDLED_JINGLES_DIR / sub
        if not src.exists():
            continue
        existing = [p for p in dst.iterdir() if p.is_file() and p.suffix.lower() in AUDIO_EXTENSIONS]
        if not existing:
            for item in src.iterdir():
                if item.is_file() and item.suffix.lower() in AUDIO_EXTENSIONS:
                    shutil.copy2(item, dst / item.name)


def save_config(updates: dict[str, Any]) -> dict[str, Any]:
    return STORE.apply(updates)


def find_ffmpeg() -> str:
    """Locate ffmpeg executable even if winget installed it after shell startup."""
    found = shutil.which("ffmpeg")
    if found:
        return found

    candidates: list[Path] = []
    local_app = os.environ.get("LOCALAPPDATA", "")
    if local_app:
        winget_links = Path(local_app) / "Microsoft" / "WinGet" / "Links" / "ffmpeg.exe"
        candidates.append(winget_links)
        packages_dir = Path(local_app) / "Microsoft" / "WinGet" / "Packages"
        if packages_dir.exists():
            candidates.extend(packages_dir.glob("Gyan.FFmpeg*/*/bin/ffmpeg.exe"))
            candidates.extend(packages_dir.glob("Gyan.FFmpeg*/*/*/bin/ffmpeg.exe"))

    for extra in (
        Path(r"C:\ffmpeg\bin\ffmpeg.exe"),
        Path(r"C:\Program Files\ffmpeg\bin\ffmpeg.exe"),
    ):
        candidates.append(extra)

    for c in candidates:
        if c.exists():
            return str(c)

    raise FileNotFoundError(
        "FFmpeg kon niet worden gevonden. Installeer FFmpeg of voeg het toe aan PATH."
    )
