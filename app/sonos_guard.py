"""Decides whether the user took over the Sonos speaker, so the app leaves it alone (spec §5)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

# A stop this soon after the app's own play/stop is part of that switch (queue load, station change).
OWN_SWITCH_GRACE_S = 20.0
_REASONS = {
    "PAUSED_PLAYBACK": "speaker gepauzeerd",
    "PLAYING": "speaker speelt iets anders",
    "STOPPED": "speaker gestopt",
}


def normalize_uri(uri: str) -> str:
    """Sonos reports a radio URI it was given as x-rincon-mp3radio://host/... with http:// inserted."""
    for scheme in ("http://", "https://"):
        if uri.startswith("x-rincon-mp3radio://" + scheme):
            return "x-rincon-mp3radio://" + uri.removeprefix("x-rincon-mp3radio://" + scheme)
    return uri


@dataclass(frozen=True)
class PlayerSnapshot:
    reachable: bool
    state: str
    track_uri: str
    media_uri: str


class Verdict(Enum):
    OK = "ok"
    USER_INTERVENED = "user_intervened"
    UNREACHABLE = "unreachable"


class SonosGuard:
    def decide(
        self,
        snap: PlayerSnapshot,
        *,
        now: float,
        last_own_switch_at: float,
        stream_live: bool,
        own_uri: str = "",
    ) -> Verdict:
        """own_uri: the URI the app last started itself (direct radio stream, favourite via play_uri)."""
        if not snap.reachable:
            return Verdict.UNREACHABLE
        if snap.state == "PAUSED_PLAYBACK":
            return Verdict.USER_INTERVENED
        if snap.state == "PLAYING":
            return Verdict.OK if self._is_ours(snap, own_uri) else Verdict.USER_INTERVENED
        if snap.state == "STOPPED" and stream_live and now - last_own_switch_at >= OWN_SWITCH_GRACE_S:
            return Verdict.USER_INTERVENED
        return Verdict.OK

    @staticmethod
    def _is_ours(snap: PlayerSnapshot, own_uri: str) -> bool:
        uris = (snap.track_uri, snap.media_uri)
        if any("/api/radio-stream" in uri for uri in uris):
            return True
        # Our playlist reports a Spotify track URI with the queue as media URI. A queue the user
        # replaced themselves also passes: accepted limitation.
        if snap.media_uri.startswith("x-rincon-queue:"):
            return True
        own = normalize_uri(own_uri)
        return bool(own) and own in {normalize_uri(uri) for uri in uris}

    @staticmethod
    def reason(snap: PlayerSnapshot) -> str:
        return _REASONS.get(snap.state, f"speaker in toestand {snap.state}")
