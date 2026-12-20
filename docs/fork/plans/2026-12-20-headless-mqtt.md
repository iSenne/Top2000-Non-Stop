# Headless + MQTT fork Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Run Top 2000 Non-Stop headless in a container, configured by env, with station profiles
(Radio 2 / 3FM), more reliable return-to-radio logic, a "leave the speaker alone" rule, separate
fades, a bounded detection log, a Home Assistant device over MQTT, and a production container built
by GitHub Actions.

**Architecture:** Changes stay inside the existing `app/` package and its `RadioStreamManager`; new
responsibilities get their own small modules (`clock.py`, `stations.py`, `sonos_guard.py`,
`mqtt_bridge.py`), and `config.py` grows a `ConfigStore` class behind the existing
`load_config()` / `save_config()` functions so upstream callers keep working. Tests are new
(`tests/`, pytest); upstream has no Python tests.

**Tech Stack:** Python 3.12, FastAPI, SoCo, httpx, numpy/scipy (existing); new: `tzdata`,
`aiomqtt` (MQTT), pytest + ruff (dev). pip + `requirements.txt` (no uv in the repo).

**Spec:** `docs/fork/specs/2026-12-20-headless-mqtt-design.md` (Dutch). Section numbers below
(§1–§12) refer to it.

## Global Constraints

- Python 3.12 (the Docker base). Dependencies in `requirements.txt` (runtime) and
  `requirements-dev.txt` (pytest, ruff); no `pyproject.toml`-based packaging, no uv in repo files.
- Code, comments, identifiers in English; user-facing messages (events, logs meant for the user, UI
  text) in Dutch, matching upstream's tone.
- Upstream behaviour must not change for a user who sets nothing new (§ Anti-doelen): every new key's
  default reproduces upstream v1.5.4.
- Commit messages: upstream style, one English subject line, no body, **no trailers**
  (no `Co-Authored-By`, no `Claude-Session`): `<area>: <change> (<details>)`. Areas used:
  `ci`, `config`, `engine` (state logic in `stream_manager.py`), `sonos`, `mqtt`, `docker`, `docs`,
  `web`. The repo-local git identity is already set; do not change it.
- Never add files under `docs/fork/` or `.github/` in the same commit as app code (upstream branches
  are cherry-picked without them, §11).
- Env keys: `NONSTOP_<KEY_UPPER>` for every `DEFAULT_CONFIG` key; `NONSTOP_DATA_DIR`; `PORT`.
- Time logic in `Europe/Amsterdam` regardless of container TZ (§3).
- No secrets in logs or in `GET /api/config` (`mqtt_password`).
- No personal data in test fixtures: replay fixtures hold only time, scores and mode.

## Execution layout (controller)

Three bundles, each one branch from fork `main`, one PR with green CI, merged with "rebase and
merge", end review (`reviewer` + `security`) per bundle:

- **Bundle 1** (`fork/b1-foundation`): Tasks 1–4.
- **Bundle 2** (`fork/b2-engine-sonos`): Tasks 5–8.
- **Bundle 3** (`fork/b3-mqtt-container`): Tasks 9–11.

Test command (in the worktree, venv created once with uv — uv is only the local tool, repo files stay
pip-compatible):

```bash
uv venv --python 3.12 .venv && uv pip install --python .venv -r requirements.txt -r requirements-dev.txt
.venv/bin/pytest -q            # full suite
.venv/bin/pytest -q tests/test_x.py   # focused
.venv/bin/ruff check app tests
```

## Review Focus

1. **Empty env values** (`NONSTOP_SONOS_SPEAKER_IP=` as Kubernetes renders an unset template value):
   treated as "not set" (falls back to default), never a fail-fast on a numeric key. → Task 3 test.
2. **Station switch while a Sonos fade/switch task is pending**: the pending task is cancelled, the
   speaker ends on the new station's delayed stream once, no double `play_uri`. → Task 4 test.
3. **Clock edge cases for the fixed return minute**: a tick gap that skips xx:MM:00, the hour
   boundary (MM=59 → next tick at :00), and the DST change night fire at most once per hour. → Task 6
   test.
4. **MQTT broker down at start or wrong password**: app starts, detection and Sonos keep working,
   reconnect with backoff (cap 60 s), the password never appears in a log line or exception text the
   app logs. → Task 10 test.
5. **Configured speaker is a group member, not the coordinator**: every guard check reads the
   coordinator's transport state, not the member's. → Task 8 test.

---

## Bundle 1 — foundation

### Task 1: Test scaffolding and CI

**Files:**
- Create: `requirements-dev.txt`, `ruff.toml`, `tests/__init__.py` (empty), `tests/conftest.py`,
  `tests/test_smoke.py`, `.github/workflows/ci.yml`

**Interfaces:**
- Produces: pytest runs from repo root with `app` importable; CI jobs `lint`, `test`, `image`.

- [ ] **Step 1:** `requirements-dev.txt`: `-r requirements.txt`, `pytest==<latest 8.x/9.x>`,
  `ruff==<latest>` (pin exact versions you install).
- [ ] **Step 2:** `ruff.toml`: `target-version = "py312"`, `line-length = 140`, default rule set.
  Run `ruff check app tests launcher.py` on the untouched upstream code; for every existing violation
  add a `per-file-ignores` entry for that file and rule rather than editing upstream code.
- [ ] **Step 3:** `tests/test_smoke.py::test_default_config_keys_are_lowercase_identifiers` —
  every key of `app.config.DEFAULT_CONFIG` matches `^[a-z][a-z0-9_]*$` (env mapping relies on it).
  Run it: PASS.
- [ ] **Step 4:** `.github/workflows/ci.yml`: on `push` (all branches), `pull_request`, and tags
  `v*-fork.*`. Jobs: `lint` (ruff), `test` (pytest, Python 3.12, pip cache), `image`
  (docker/build-push-action with GHA layer cache; builds on every run; pushes to
  `ghcr.io/isenne/top2000-non-stop` only on `main` and on `v*-fork.*` tags, tags
  `sha-<short>` and on a tag also the tag name; never `latest`). `permissions: contents: read`,
  plus `packages: write` only on the image job. Pin every action to a full commit SHA with the
  version in a comment.
- [ ] **Step 5:** Commit: `ci: add pytest/ruff scaffolding and GitHub Actions (lint, test, ghcr image)`
  — workflow file in its own commit (`ci:`), scaffolding (`requirements-dev.txt`, `ruff.toml`,
  `tests/`) in another (`config: add pytest and ruff dev tooling`).

### Task 2: Amsterdam clock and server port (§3)

**Files:**
- Create: `app/clock.py`, `tests/test_clock_windows.py`
- Modify: `app/stream_manager.py` (lines using `datetime.now()` for minute/hour logic: `_switch_mode`
  `cur_min`, `_is_top_of_hour_news_window`, `_is_commercial_window`, `_effective_intro_threshold`,
  `_on_detection_result` `cur_min`; `server_port`), `requirements.txt` (+`tzdata`)

**Interfaces:**
- Produces: `app.clock.AMSTERDAM: ZoneInfo`, `app.clock.now_local() -> datetime` (aware, Amsterdam),
  `app.clock.to_local(dt: datetime) -> datetime` (aware input converted; naive input is taken as
  already Amsterdam-local). All `dt_override` parameters keep working and go through `to_local`.
- `RadioStreamManager.server_port` = `int(os.environ.get("PORT", "8000"))`.

- [ ] **Step 1: Failing tests** (`tests/test_clock_windows.py`), parametrized over UTC instants,
  container TZ forced to UTC (`monkeypatch.setenv("TZ","UTC"); time.tzset()`):
  - `2026-12-20T09:53:59Z` (10:53:59 NL) → `_is_commercial_window` False; `09:54:00Z` → True;
    `11:12:59Z` → True; `11:13:00Z` → False.
  - `_is_top_of_hour_news_window`: `10:57:59Z` False, `10:58:00Z` True, `11:02:59Z` True,
    `11:03:00Z` False.
  - `_effective_intro_threshold` with `intro_threshold` 0.45: `04:59:30Z` (05:59:30 NL, minute 59 in
    window) → 0.5 (overnight); `05:00:00Z` → no, minute 0 at 06:00 NL → 0.37. (Pins the 06:00 edge in
    Amsterdam time; with UTC logic these two would both give 0.5.)
  - `server_port` reads `PORT=8001` → 8001; unset → 8000.
- [ ] **Step 2:** Run: FAIL (threshold case and port).
- [ ] **Step 3:** Implement `app/clock.py`; replace the five `datetime.now()` uses for window logic
  with `now_local()` / `to_local(dt)`. Leave log timestamps (`_write_diag_log`, `_add_event`) as they
  are. Add `tzdata` to `requirements.txt` (Windows has no system tz database).
- [ ] **Step 4:** Run: PASS.
- [ ] **Step 5:** Commit: `engine: compute hourly windows in Europe/Amsterdam and take server port from PORT`

### Task 3: Config store — defaults, env, overrides, validation, data dir (§1)

**Files:**
- Modify: `app/config.py`, `app/main.py` (`POST /api/config` → 400 on invalid), `app/stream_manager.py`
  (`update_config` uses the store; `LOGS_DIR` import keeps working)
- Create: `tests/test_config_store.py`

**Interfaces:**
- Produces in `app/config.py`:
  - `DATA_DIR: Path` = `Path(os.environ["NONSTOP_DATA_DIR"])` if set and non-empty, else `BASE_DIR`.
    `CONFIG_PATH = DATA_DIR / "config.json"`, `LOGS_DIR = DATA_DIR / "logs"`. `BASE_DIR`,
    `JINGLES_DIR` unchanged.
  - `@dataclass(frozen=True) class KeySpec: choices: tuple | None = None; min: float | None = None; max: float | None = None`
  - `KEY_SPECS: dict[str, KeySpec]` — constraints per key (type always comes from `DEFAULT_CONFIG`).
    Initial entries: `output_mode` choices `("browser","sonos","chromecast")`; `intro_threshold`,
    `outro_threshold`, `volume_radio`, `volume_spotify` 0–1; `delay_seconds` 0–20;
    `crossfade_seconds` 0–10; `safety_timeout_minutes` 0–60; `cooldown_seconds` 0–120;
    `chromecast_port` 1–65535. Later tasks add their keys here.
  - `class ConfigError(ValueError)` — message names the key (and env var when from env).
  - `class ConfigStore` with `__init__(self, path: Path = CONFIG_PATH, environ: Mapping[str,str] | None = None)`,
    `effective() -> dict[str, Any]`, `base() -> dict[str, Any]` (defaults + env),
    `apply(updates: dict[str, Any]) -> dict[str, Any]` (validate all, then persist; raises
    `ConfigError` and changes nothing if any value is invalid; unknown keys ignored as upstream),
    `validate(key: str, value: Any) -> Any` (coerced value).
  - `load_config()` / `save_config(updates)` keep their signatures and delegate to a module-level store.
- Env parsing: bool `1/true/yes/on` / `0/false/no/off` (case-insensitive); int; float; str.
  **Empty env value = not set.** Invalid or out-of-spec env value → `ConfigError` at startup (the app
  exits with the message). Unknown `NONSTOP_*` (other than `NONSTOP_DATA_DIR`) → one warning log line.
- Persisted file holds only overrides: on every save, keys equal to `base()` are dropped; an old full
  upstream file is read as overrides. At load, for each key where the file overrides a **set** env
  var, log a warning naming the env var (not its value if the key name contains `password`).
- REST: `POST /api/config` with an invalid value → HTTP 400 `{"detail": <Dutch message>}`, config
  unchanged. JSON ints are accepted for float keys; bool keys accept only JSON booleans.

- [ ] **Step 1: Failing tests** (`tests/test_config_store.py`, `tmp_path` for the file, explicit
  `environ` dict):
  - precedence: default `delay_seconds` 4.0; env `NONSTOP_DELAY_SECONDS=6` → 6.0; `apply({"delay_seconds": 8})` → 8.0 and file contains only `{"delay_seconds": 8.0}`.
  - reset removes: after the above, `apply({"delay_seconds": 6.0})` → file has no `delay_seconds`.
  - parametrized coercion: `NONSTOP_SKIP_NEWS_AND_TRAFFIC=off` → False; `=YES` → True;
    `NONSTOP_DELAY_SECONDS=abc` → `ConfigError` mentioning `NONSTOP_DELAY_SECONDS`;
    `NONSTOP_OUTPUT_MODE=radio` → `ConfigError`; `NONSTOP_INTRO_THRESHOLD=1.5` → `ConfigError`.
  - empty env: `NONSTOP_DELAY_SECONDS=""` → 4.0, no error (Review Focus 1).
  - unknown env `NONSTOP_DELAY_SECOND=3` → warning logged (caplog), no error.
  - old full file: write upstream `DEFAULT_CONFIG` with `delay_seconds` 5 → effective 5; after any
    `apply`, file holds only keys differing from base.
  - masked env warning: file `{"delay_seconds": 5}` + env `NONSTOP_DELAY_SECONDS=6` → effective 5
    and one warning naming `NONSTOP_DELAY_SECONDS`.
  - `apply({"delay_seconds": 5, "output_mode": "x"})` → `ConfigError`, file and effective unchanged
    (no half-apply).
  - REST: FastAPI `TestClient` (`httpx` is already a dependency) on `POST /api/config`
    `{"output_mode": "x"}` → 400. Build the app without starting the manager's background tasks
    (override the lifespan or patch `manager.start`/`stop` to no-ops).
- [ ] **Step 2:** Run: FAIL.
- [ ] **Step 3:** Implement. `RadioStreamManager.update_config` calls the store's `apply` and keeps
  its stream-restart behaviour.
- [ ] **Step 4:** Run the focused test, then the full suite: PASS.
- [ ] **Step 5:** Commit: `config: env overrides (NONSTOP_*), validation, overrides-only config.json and NONSTOP_DATA_DIR`

### Task 4: Station profiles (§2)

**Files:**
- Create: `app/stations.py`, `tests/test_stations.py`
- Modify: `app/config.py` (`station` key, `stream_url` default `""`), `app/stream_manager.py`
  (stream URL, track API, messages "Radio 2" → profile name, snapshot field, station switch),
  `app/static/app.js` / `index.html` (only the source switch label and status line text from the
  snapshot; no station control in the UI)

**Interfaces:**
- Produces in `app/stations.py`:
  - `@dataclass(frozen=True) class StationProfile: key: str; name: str; stream_url: str; tracks_api_url: str; news_window_end_minute: int`
  - `PROFILES: dict[str, StationProfile]` = `radio2`: `NPO Radio 2`,
    `https://icecast.omroep.nl/radio2-bb-mp3`, `https://www.nporadio2.nl/api/tracks`, 2;
    `3fm`: `NPO 3FM`, `https://icecast.omroep.nl/3fm-bb-mp3`, `https://www.npo3fm.nl/api/tracks`, 4.
  - `profile_for(cfg: Mapping[str, Any]) -> StationProfile`
  - `resolve_stream_url(cfg: Mapping[str, Any]) -> str` — empty `stream_url` or one equal to any
    profile's stream → the active profile's stream; otherwise the configured URL.
- `KEY_SPECS["station"] = KeySpec(choices=("radio2","3fm"))`; `DEFAULT_CONFIG["station"] = "radio2"`.
- `get_snapshot()` gains `"station": key` and `"station_name": name`; `radio_now_playing["source"]`
  uses the profile name.
- Station change via `update_config({"station": ...})` (REST/MQTT; env at start):
  `restart_stream()`, detector/break state reset (mode `radio`, `_news_stage ""`, counters as after
  start), an event `"Zender gewijzigd naar <naam>"`, and if `sonos_active` the speaker gets the
  new delayed stream once.
- `news_window_end_minute` is consumed by Task 5.

- [ ] **Step 1: Failing tests:**
  - `resolve_stream_url`: `{"station":"3fm","stream_url":""}` → 3fm stream; `{"station":"3fm","stream_url":"https://icecast.omroep.nl/radio2-bb-mp3"}` → 3fm stream; custom `https://example.test/s.mp3` → custom.
  - unknown station via store → `ConfigError`.
  - switch while in `commercial` with a pending Sonos switch task: after `update_config({"station":"3fm"})`
    mode is `radio`, `_news_stage` is `""`, the pending task is cancelled, and a fake Sonos
    controller recorded exactly one `play_radio` (Review Focus 2). Use a fake `SonosController`
    object assigned to `manager.sonos` and patch `restart_stream` to an async no-op recorder.
  - messages: after a simulated outro on profile `3fm`, the event text contains `NPO 3FM` and not
    `Radio 2`.
- [ ] **Step 2:** Run: FAIL.
- [ ] **Step 3:** Implement. `_track_poll_loop` uses `profile_for(self.config).tracks_api_url`.
  Replace hard-coded "Radio 2"/"NPO Radio 2" in `stream_manager.py` messages and in
  `sonos_controller.play_radio` (`title=` and stream label: pass the name in) with the profile name.
- [ ] **Step 4:** Run: PASS (focused, then full suite).
- [ ] **Step 5:** Commit: `engine: station profiles for NPO Radio 2 and NPO 3FM (stream, now-playing API, names)`
  and, separately, `web: show the active station name in the source switch and status line`.

**Bundle 1 end:** full suite + ruff, end review, PR `fork/b1-foundation` → `main`, CI green,
rebase-merge.

---

## Bundle 2 — engine and Sonos

### Task 5: Replay harness, news window per profile (A), confirmed second intro (B) (§4)

> **Changed 2026-12-20:** B was dropped from the spec (owner) after the replay showed it returns to radio mid-block in two good Radio 2 blocks; only the harness, `check_timers` and A were built. Fixture `radio2-2026-12-20-1059` is a strict `xfail` (1 Hz bucket merges intro and outro peaks).

**Files:**
- Create: `tests/replay.py`, `tests/test_replay_blocks.py`, `tests/test_break_logic.py`,
  `tests/fixtures/replay/*.jsonl` and `tests/fixtures/replay/proef-events.json` (provided by the
  controller; copy as-is)
- Modify: `app/stream_manager.py`, `app/config.py` (`news_window_end_minute`)

**Interfaces:**
- Consumes: `app.clock.to_local`, `app.stations.profile_for` (`news_window_end_minute`).
- Produces:
  - `RadioStreamManager.check_timers(now: float, dt: datetime | None = None) -> None` — the safety
    checks moved out of `_telemetry_loop` (which now calls it); Task 6 adds the fixed return here.
  - `RadioStreamManager._news_window_end_minute() -> int` — config value if not `-1`, else profile.
  - `tests/replay.py`: `def replay(manager, fixture: Path) -> list[dict]` feeding one
    `_on_detection_result(res, now_override=t, dt_override=local_dt)` per fixture line, then
    `check_timers(t, local_dt)`; returns the manager's events of type intro/outro/safety with their
    local time, mode after and `_news_stage` after. `res` mapping: `intro_score=intro`,
    `intro_full_score=intro_full`, `intro_core_score=intro_core`, `outro_score=outro`,
    `audio_level=audio`, `silence_ms`, `min_rms`, `spectral_flux=flux`, `crest`,
    `intro_name="intro.mp4 (kern)"`, `outro_name="outro.mp4"`. `t` = seconds since fixture start.
    Manager config for replays: `intro_threshold` 0.45, `outro_threshold` 0.48 (the values of the
    proef), `skip_news_and_traffic` True, `station` from the fixture name prefix, `output_mode`
    `browser`.
- `DEFAULT_CONFIG["news_window_end_minute"] = -1`; `KeySpec(min=-1, max=12)`; `0..12` valid, `-1`
  follows the profile.
- B: an intro that would set `_news_stage = "second_block"` (both the `news_traffic` path and the
  fallback path) becomes pending: `_pending_intro2 = (detected_at, score, name)`. On a later tick
  within 3.0 s, an outro ≥ threshold clears the pending intro and is handled by
  `_handle_outro_during_commercial` (normal classification: in the news window with no outro 1 yet
  → "outro 1, nieuws volgt"; otherwise → radio). After 3.0 s without such an outro the intro is
  committed exactly as today, with `_last_intro_heard_at = detected_at`. The radio→commercial intro
  path is unchanged.

- [ ] **Step 1: Harness on unchanged logic.** Write `tests/replay.py` and
  `tests/test_replay_blocks.py::test_good_blocks_match_proef` parametrized over the seven fixtures
  other than `3fm-2026-12-20-1357`: the replayed mode switches (intro→commercial, outro→radio or
  news stage, safety) equal `proef-events.json` in order, each within ±2 s. Run on the code before A/B.
  **If it does not pass on unchanged code, stop and report `NEEDS_CONTEXT` with the replay vs proef
  diff** — the expected values would then not be valid evidence.
- [ ] **Step 2: Failing tests:**
  - `test_replay_blocks.py::test_3fm_1400_block_ends_on_final_outro`: replay
    `3fm-2026-12-20-1357` → sequence intro ≈13:57:21 (commercial), outro ≈14:03:11 with
    `_news_stage == "news_traffic"` (still on Spotify), intro ≈14:05:51 (`second_block`), outro
    ≈14:09:59 → `radio`; no safety event. (±2 s.)
  - `test_break_logic.py` (synthetic score streams, 1 Hz, built with a small helper):
    - reserve route (spec Tests): block starts 14:00:43 via intro, no outro 1; at 14:03:20 an intro
      score 0.40 (above the 0.37 daytime threshold), at 14:03:22 an outro 0.77 → mode `radio` at
      14:03:22; without B the mode would stay `commercial` (verify red before implementing).
    - pending intro + outro within 3 s inside the news window, no outro 1 yet (the spec-review case):
      profile `3fm`, block intro at 13:59:00 (`_news_stage ""`), at 14:02:40 an intro 0.40 (fallback
      path armed: ≥150 s since the switch, minute 2) → pending; at 14:02:42 an outro 0.6 → state
      `news_traffic`, still `commercial`. Same stream on profile `radio2` with the outro at 14:03:05
      → `radio`.
    - A alone: profile `3fm`, block intro at 13:57:00, outro 0.6 at 14:03:30 → `news_traffic`;
      profile `radio2`, same stream → `radio`.
    - pending intro without outro → `second_block` committed at +3 s, `_last_intro_heard_at` equals
      the detection time; an outro at +8 s is ignored (10 s rule), at +11 s accepted.
    - `news_window_end_minute = 3` on profile `3fm`: outro at 14:03:30 → `news_traffic`; at
      14:04:01 → `radio`.
- [ ] **Step 3:** Run: FAIL for the new tests, Step 1 still PASS.
- [ ] **Step 4:** Implement A (window end from `_news_window_end_minute()`, the message
  "buiten nieuws-venster (:58-:0X)" shows the effective end), B, and `check_timers`.
- [ ] **Step 5:** Run: PASS (focused, then full suite).
- [ ] **Step 6:** Commit: fixtures + harness as `engine: add replay tests from 2026-12-20 detection logs (scores only)`,
  logic as `engine: news window per station (3FM :58-:04) and confirm a 2nd intro only if no outro follows within 3s`.

### Task 6: Fixed return minute (C)

**Files:**
- Modify: `app/stream_manager.py` (`check_timers`), `app/config.py`
- Test: `tests/test_force_return.py`

**Interfaces:**
- Consumes: `check_timers(now, dt)`, `to_local`.
- `DEFAULT_CONFIG["force_radio_minute"] = -1`, `KeySpec(min=-1, max=59)`.
- In `check_timers`: keep `_last_timer_dt`. If `force_radio_minute >= 0`, mode is `commercial`
  (any `_news_stage`), and a boundary `HH:MM:00` (local) lies in `(_last_timer_dt, dt]`, switch to
  `radio` with reason `"Vast terugkeertijdstip (:MM) -> <zendernaam>"`, event type `"force"`.
  `manual_spotify` is never touched. Fires at most once per boundary.

- [ ] **Step 1: Failing tests** (parametrized):
  - MM=8, block started 14:55, ticks every second → switch at 15:08:00, reason contains `:08`.
  - MM=-1 → no switch at 15:08.
  - `manual_spotify` at 15:08 → unchanged.
  - block started 15:09 with MM=8 → no force switch that hour (safety applies later).
  - tick gap 15:07:58 → 15:08:03 → exactly one switch (Review Focus 3).
  - MM=59, block active from 14:58:30, ticks every second → one switch at 14:59:00, none at 15:00:00.
  - DST spring (aware ticks 2027-03-28 01:59:59+01:00 → 03:00:00+02:00, MM=0) → one switch;
    DST autumn (2027-10-31 02:59:59+02:00 → 02:00:00+01:00, MM=0) → one switch, not two.
- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS.
- [ ] **Step 5:** Commit: `engine: optional fixed minute to return to the radio (force_radio_minute)`

### Task 7: Separate fades (§6)

**Files:**
- Modify: `app/config.py` (keys + migration), `app/sonos_controller.py` (`play_radio`,
  `play_favorite`), `app/stream_manager.py` (`_execute_sonos_mode`, Sonos fade start delay)
- Test: `tests/test_fades.py`

**Interfaces:**
- `DEFAULT_CONFIG`: `fade_out_seconds` 1.0, `fade_in_seconds` 1.0; `KeySpec(min=0, max=10)`.
- `SonosController.play_radio(speaker_ip, port, use_delayed_stream, direct_stream_url, fade_out_s: float = 1.0, fade_in_s: float = 1.0, station_name: str = "NPO Radio 2")`
  and `play_favorite(speaker_ip, favorite_title, new_track, fade_out_s: float = 1.0, fade_in_s: float = 1.0)`;
  no more `half_fade` derivation inside. Chromecast and browser keep `crossfade_seconds`.
- Sonos fade start delay after a detection = `max(0, delay_seconds − fade_out_seconds)` for both
  intro and outro (the browser broadcast keeps its current `crossfade_seconds`-based delays).
- Migration in `ConfigStore` load: file has `crossfade_seconds` and neither fade key → both set to
  `min(2.5, max(0.3, crossfade_seconds * 0.5))` and persisted; once present in the file, the two
  fade keys are never dropped by the overrides-only rule.

- [ ] **Step 1: Failing tests:** defaults 1.0/1.0; `delay_seconds` 4, `fade_out_seconds` 1.5 →
  Sonos switch scheduled with 2500 ms; fake coordinator records fade durations 1.5 down / 0.8 up for
  `fade_in_seconds` 0.8; old file `{"crossfade_seconds": 4}` → fades 2.0/2.0; then
  `apply({"fade_out_seconds": 1.0, "fade_in_seconds": 1.0})` and reload → still 1.0/1.0 (file keeps
  both keys); `fade_out_seconds` 11 → `ConfigError`.
- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS.
- [ ] **Step 5:** Commit: `sonos: separate fade-out and fade-in durations (default 1.0s, migrated from crossfade)`

### Task 8: Leave the speaker alone; always start inactive (§5)

**Files:**
- Create: `app/sonos_guard.py`, `tests/test_sonos_guard.py`
- Modify: `app/sonos_controller.py` (snapshot method), `app/stream_manager.py` (check before
  automatic switches; periodic check)

**Interfaces:**
- `SonosController.get_transport_snapshot(speaker_ip: str) -> PlayerSnapshot` reading the group
  **coordinator**: `@dataclass(frozen=True) class PlayerSnapshot: reachable: bool; state: str; uri: str`
  (`state` from `get_current_transport_info()["current_transport_state"]`, `uri` from
  `get_current_track_info()["uri"]`, falling back to the media info URI). Unreachable on any SoCo or
  network exception.
- `app/sonos_guard.py`: `class SonosGuard` with
  `decide(snap: PlayerSnapshot, *, now: float, last_own_switch_at: float, stream_live: bool) -> Verdict`
  where `Verdict` is an `Enum`: `OK`, `USER_INTERVENED`, `UNREACHABLE`. Rules (spec §5):
  `PAUSED_PLAYBACK` → intervened; `PLAYING` with a URI that is neither ours (`/api/radio-stream` in
  the URI) nor a queue (`x-rincon-queue:` prefix) → intervened; `STOPPED` → intervened only if
  `now − last_own_switch_at >= 20.0` and `stream_live`; `TRANSITIONING` → OK; unreachable → UNREACHABLE.
  A queue the user replaced themselves counts as ours (accepted limitation; note it in the README).
- Manager: before every **automatic** Sonos switch (intro, outro, safety, force) and every 15 s while
  `sonos_active` and `output_mode == "sonos"`: on `USER_INTERVENED` set `sonos_active = False`, do not
  switch, add event `"Sonos met rust gelaten: <reden>"`; on `UNREACHABLE` log a warning and keep
  `sonos_active`. Manual actions (`/api/mode`, start/stop) are not guarded. `_last_own_switch_at` is
  set whenever the app itself issues a Sonos play/stop.
- Start: `sonos_active` is `False` after construction and nothing restores it (already upstream
  behaviour — add a test so it stays that way).

- [ ] **Step 1: Failing tests** (parametrized table over `decide`): paused → intervened; playing
  `x-sonos-spotify:...` → intervened; playing our `x-rincon-mp3radio://10.0.0.5:8000/api/radio-stream?sonos=1`
  → OK; playing `x-rincon-queue:RINCON_X#0` → OK; stopped 5 s after own switch → OK; stopped with
  `stream_live=False` → OK; stopped 25 s after own switch and live → intervened; transitioning → OK;
  unreachable → UNREACHABLE. Manager-level: fake controller returns paused at intro time → no
  `play_favorite` call, `sonos_active` False, event text starts with `Sonos met rust gelaten`;
  unreachable → `sonos_active` stays True. Group member: `get_transport_snapshot` given a member IP
  reads the coordinator object (fake SoCo with `.group.coordinator`) (Review Focus 5). New manager →
  `sonos_active is False`.
- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS (focused, then full suite).
- [ ] **Step 5:** Commit: `sonos: leave the speaker alone after a user pause, stop or other source (checked before each switch and every 15s)`

**Bundle 2 end:** full suite + ruff, end review, PR `fork/b2-engine-sonos` → `main`, CI green,
rebase-merge.

---

## Bundle 3 — log, MQTT, container

### Task 9: Bounded detection log (§8)

**Files:**
- Modify: `app/stream_manager.py` (`_write_diag_log`), `app/config.py`
- Test: `tests/test_diag_log.py`

**Interfaces:**
- `diag_log`: `KeySpec(choices=("full","events","off"))`, default `"full"`; `diag_log_max_mb`
  default 50, `KeySpec(min=1, max=10000)`.
- `events` writes every record whose `kind` is not `"sample"`; `off` writes nothing. When the file
  would exceed `diag_log_max_mb`, it is renamed to `detection_log.jsonl.1` (replacing an older one)
  and a new file starts.

- [ ] **Step 1: Failing tests:** `off` → no file; `events` → a `sample` record is not written, an
  `event` record is; size 1 MB limit with ~1.2 MB written → `detection_log.jsonl.1` exists, current
  file < 1 MB, no `.2`.
- [ ] **Step 2–4:** FAIL → implement → PASS.
- [ ] **Step 5:** Commit: `engine: bounded detection log (diag_log full/events/off, rotation at diag_log_max_mb)`

### Task 10: MQTT and Home Assistant discovery (§7)

> **Changed 2026-12-20:** the `mqtt_*` keys became env-only (security review): REST, MQTT and config.json cannot set them, and every config exit leaves them out entirely instead of masking the password. The `"********"` round-trip below was not built.

**Files:**
- Create: `app/mqtt_bridge.py`, `tests/test_mqtt_bridge.py`
- Modify: `requirements.txt` (`aiomqtt`), `app/config.py` (MQTT keys), `app/main.py` (start/stop the
  bridge in `lifespan`; mask the password in `GET /api/config`)

**Interfaces:**
- Keys: `mqtt_host` `""` (bridge off when empty), `mqtt_port` 1883 (1–65535), `mqtt_username` `""`,
  `mqtt_password` `""`, `mqtt_base_topic` `"top2000-nonstop"`, `mqtt_discovery_prefix`
  `"homeassistant"`, `mqtt_instance_id` `"top2000-nonstop"`. Topic segments must match
  `^[A-Za-z0-9_-]+(/[A-Za-z0-9_-]+)*$` (KeySpec gains an optional `pattern: str | None`).
- `class MqttBridge` with `__init__(self, manager: RadioStreamManager, client_factory: Callable[..., Any] | None = None)`,
  `async start() -> None`, `async stop() -> None`. `client_factory` defaults to `aiomqtt.Client`;
  tests pass a fake.
- Behaviour:
  - Availability topic `<base>/availability`, LWT `offline` retained, `online` retained after connect;
    `stop()` publishes `offline` and leaves other retained states.
  - Discovery (retained), one device `{"identifiers": [instance_id], "name": "Top 2000 Non-Stop"}`,
    `unique_id` = `<instance_id>_<entity>`; entities exactly as the spec §7 table (switch Actief,
    sensors Bron / Nu op de radio / Nu op Spotify / Blokken overgeslagen / Stream, buttons Nu naar
    Spotify / Nu naar radio, selects Zender / Speaker / Playlist, switch Nieuws overslaan, numbers
    Voorsprong / Fade omlaag / Fade omhoog / Uiterlijk terug om minuut).
  - On connect: publish `Actief` = `OFF` retained (the app always starts inactive) and all current
    states.
  - States from `manager.register_ws()` snapshots/telemetry; publish an entity only when its value
    changed. `RadioStreamManager.update_config` broadcasts `{"type": "config", "config": <effective
    config without mqtt_password>}` after every change, so config-backed entities (Zender, Nieuws
    overslaan, numbers, Speaker, Playlist) follow UI/REST changes within a second.
  - Commands call the same manager functions as REST (`start_sonos_playback`,
    `stop_sonos_playback`, `set_manual_mode`, `update_config`); values pass through
    `ConfigStore.validate`; invalid → logged warning, nothing applied. Speaker options from
    `sonos.discover_speakers(<configured ip>)`, playlist options from `sonos.list_favorites(ip)`;
    a speaker/playlist command not in the current options is rejected.
  - Connection loss or failure at start: log (without the password), retry with exponential backoff
    1 s → 60 s cap; detection and Sonos keep running.
  - `GET /api/config` returns `mqtt_password` as `""` if empty, else `"********"`; `POST /api/config`
    with `"********"` leaves the stored password unchanged.

- [ ] **Step 1: Failing tests** (fake client recording publishes/subscriptions; fake manager or real
  manager with fake Sonos):
  - discovery: every entity of the table has a config topic, unique ids distinct and prefixed by
    `instance_id`, all retained; availability LWT configured.
  - start publishes `Actief` `OFF` retained even when the fake broker held a retained `ON`.
  - command `Zender` = `3fm` → `update_config({"station": "3fm"})` called once; `Zender` = `radio3`
    → nothing applied, warning logged; number `Fade omlaag` = `11` → rejected.
  - unchanged snapshot twice → one publish per entity.
  - connect raises `MqttError("auth failed for user x password s3cret")`-like error with a password
    in the config: bridge retries (fake clock), no log record contains the password value (Review
    Focus 4); manager keeps running.
  - `GET /api/config` masks the password; `POST` with the mask keeps the old value.
- [ ] **Step 2–4:** FAIL → implement → PASS (focused, then full suite).
- [ ] **Step 5:** Commit: `mqtt: Home Assistant device via MQTT discovery (state, commands, availability)`

### Task 11: Container, healthz, README, .env.example (§9, §12)

**Files:**
- Modify: `Dockerfile`, `app/main.py` (`GET /healthz`), `README.md` (new section), `.gitignore`
  (`!.env.example`), `.dockerignore`
- Create: `constraints.txt`, `.env.example`, `compose.yaml`, `tests/test_env_example.py`,
  `tests/test_healthz.py`

**Interfaces:**
- `GET /healthz` → 200 `{"ok": true}`, no network calls.
- Dockerfile: base pinned to an exact `python:3.12.<patch>-slim-bookworm` tag (look up the current
  patch release); `ffmpeg` installed; `pip install --no-cache-dir -r requirements.txt -c constraints.txt`
  (constraints = exact versions resolved now, `requirements.txt` stays as ranges); user/group 10001
  created, `chown` of `/app` before `USER 10001:10001`; `ENV NONSTOP_DATA_DIR=/data` with `/data`
  owned by 10001; `PUBLIC_WEB_MODE` and `PORT` defaults unchanged from upstream; no build tools in the
  final image.
- `compose.yaml`: one service, `network_mode: host`, `read_only: true`, `tmpfs: /tmp`, a named volume
  on `/data`, `env_file: .env`.
- `.env.example`: every `NONSTOP_*` key of `DEFAULT_CONFIG` plus `NONSTOP_DATA_DIR` and `PORT`, each
  with a one-line comment; placeholders only.
- README (Dutch, like upstream): section "Docker / Kubernetes / Home Assistant": run with compose,
  the env table (key, default, meaning), MQTT entities, the LAN-IP requirement for Sonos (multus /
  macvlan), "always starts inactive" and the Home Assistant automation hint, the leave-alone rules
  and the queue limitation from Task 8.

- [ ] **Step 1: Failing tests:** `test_env_example.py` — every `DEFAULT_CONFIG` key has a line
  `NONSTOP_<KEY>=` in `.env.example`; `test_healthz.py` — `TestClient` GET `/healthz` → 200 with the
  manager's start patched out.
- [ ] **Step 2–4:** FAIL → implement → PASS.
- [ ] **Step 5: Image check:** `docker build -t top2000-nonstop:test .` then
  `docker run --rm -d --name nonstop-test --read-only --tmpfs /tmp -v nonstop-test-data:/data -p 18000:8000 -e PUBLIC_WEB_MODE=0 top2000-nonstop:test`;
  `curl -fsS http://127.0.0.1:18000/healthz` → `{"ok":true}`; `docker exec nonstop-test id -u` → `10001`;
  `docker exec nonstop-test ls /data` shows `logs` after a few seconds. Stop the container and remove
  the volume afterwards.
- [ ] **Step 6:** Commits: `docker: rootless, read-only capable image with pinned base and constraints`,
  `web: add /healthz`, `docs: Docker, Kubernetes and Home Assistant section, .env.example and compose.yaml`.

**Bundle 3 end:** full suite + ruff, end review, PR `fork/b3-mqtt-container` → `main`, CI green
(including the image job pushing to ghcr on `main`), rebase-merge.
