from __future__ import annotations

import logging
import random
import socket
import threading
import time
from typing import Any

import soco

from .sonos_guard import PlayerSnapshot

logger = logging.getLogger(__name__)


def get_local_ip_for_target(target_ip: str) -> str:
    """Return this PC's LAN IP address on the interface that routes to target_ip."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect((target_ip, 1400))
        return sock.getsockname()[0]
    finally:
        sock.close()


class SonosController:
    """Controls Sonos speakers over local Wi-Fi (UPnP / SoCo) with smooth volume fades."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._loaded_favorite_title: str = ""
        self._loaded_speaker_ip: str = ""
        self._last_saved_volume: int | None = None
        self._saved_queue_index: int | None = None
        self._saved_track_position: str = ""
        self._saved_track_title: str = ""

    def discover_speakers(self, manual_ip: str = "") -> list[dict[str, Any]]:
        """Discover Sonos speakers on the local Wi-Fi network."""
        found: set[soco.SoCo] = set()
        try:
            devices = soco.discover(timeout=3)
            if devices:
                found.update(devices)
        except Exception as exc:
            logger.warning("Sonos SSDP discovery fout: %s", exc)

        if manual_ip:
            try:
                dev = soco.SoCo(manual_ip.strip())
                _ = dev.player_name
                found.add(dev)
                # Also pull any other household members known to this speaker
                try:
                    found.update(dev.visible_zones)
                except Exception:
                    pass
            except Exception as exc:
                logger.warning("Kon handmatig Sonos IP %s niet bereiken: %s", manual_ip, exc)

        results: list[dict[str, Any]] = []
        seen_ips: set[str] = set()

        for dev in sorted(found, key=lambda d: d.player_name.lower()):
            ip = dev.ip_address
            if ip in seen_ips:
                continue
            seen_ips.add(ip)
            try:
                grp = dev.group
                members = sorted({m.player_name for m in grp.members}) if grp else [dev.player_name]
                coord = grp.coordinator if grp else dev
                vol = int(grp.volume) if grp else int(dev.volume)
                # Only expose one entry per coordinator (surround satellites share the same room name)
                if ip != coord.ip_address:
                    continue
                results.append(
                    {
                        "name": dev.player_name,
                        "ip": ip,
                        "coordinator_ip": coord.ip_address,
                        "coordinator_name": coord.player_name,
                        "is_coordinator": ip == coord.ip_address,
                        "group_members": members,
                        "group_label": " + ".join(members),
                        "volume": vol,
                    }
                )
            except Exception as exc:
                logger.warning("Kon Sonos-info niet lezen voor %s: %s", ip, exc)

        return results

    def list_favorites(self, speaker_ip: str) -> list[dict[str, Any]]:
        """List Sonos Favorites (including Spotify playlists added to Sonos Favorites)."""
        dev = soco.SoCo(speaker_ip)
        coord = dev.group.coordinator if dev.group else dev
        favs = coord.music_library.get_sonos_favorites(max_items=100)
        items: list[dict[str, Any]] = []
        for fav in favs:
            try:
                uri = fav.get_uri() if hasattr(fav, "get_uri") else ""
                if not uri:
                    continue
                is_spotify = "spotify" in uri.lower()
                items.append(
                    {
                        "title": fav.title,
                        "uri": uri,
                        "is_spotify": is_spotify,
                        "has_meta": bool(getattr(fav, "resource_meta_data", "")),
                    }
                )
            except Exception:
                continue
        return items

    def _get_coordinator_and_group(self, speaker_ip: str):
        dev = soco.SoCo(speaker_ip)
        grp = dev.group
        coord = grp.coordinator if grp else dev
        return coord, grp

    def _get_volume(self, coord, grp) -> int:
        try:
            return int(grp.volume) if grp else int(coord.volume)
        except Exception:
            return int(coord.volume)

    def _set_volume(self, coord, grp, vol: int) -> None:
        v = max(0, min(100, int(round(vol))))
        try:
            if grp:
                grp.volume = v
            else:
                coord.volume = v
        except Exception:
            try:
                coord.volume = v
            except Exception:
                pass

    def _fade_volume(self, coord, grp, start_vol: int, end_vol: int, duration_s: float) -> None:
        steps = max(4, min(12, int(duration_s * 10)))
        if start_vol == end_vol or duration_s <= 0.05:
            self._set_volume(coord, grp, end_vol)
            return
        sleep_s = duration_s / steps
        for i in range(1, steps + 1):
            frac = i / steps
            val = start_vol + (end_vol - start_vol) * frac
            self._set_volume(coord, grp, int(round(val)))
            time.sleep(sleep_s)

    def _capture_queue_resume_state(self, coord) -> None:
        """Remember current Sonos queue track & timestamp before switching back to Radio 2."""
        try:
            if not self._loaded_favorite_title or coord.ip_address != self._loaded_speaker_ip:
                return
            info = coord.get_current_track_info()
            uri = str(info.get("uri", ""))
            # Only capture if currently playing from queue (not our radio stream)
            if "radio-stream" in uri or uri.startswith("x-rincon-mp3radio"):
                return
            pos_idx = int(info.get("playlist_position", "0") or 0)
            track_pos = str(info.get("position", "") or "")
            if pos_idx >= 1:
                self._saved_queue_index = pos_idx - 1
                self._saved_track_position = track_pos if (":" in track_pos and track_pos != "NOT_IMPLEMENTED") else ""
                self._saved_track_title = str(info.get("title", "") or "")
                logger.info(
                    "Sonos hervatpunt opgeslagen: track #%d (%s) op %s",
                    pos_idx,
                    self._saved_track_title,
                    self._saved_track_position or "0:00:00",
                )
        except Exception as exc:
            logger.debug("Kon Sonos hervatpunt niet opslaan: %s", exc)

    def play_radio(
        self,
        speaker_ip: str,
        port: int = 8000,
        use_delayed_stream: bool = True,
        direct_stream_url: str = "https://icecast.omroep.nl/radio2-bb-mp3",
        fade_out_s: float = 1.0,
        fade_in_s: float = 1.0,
        station_name: str = "NPO Radio 2",
    ) -> dict[str, Any]:
        """Fade Sonos smoothly back to the radio station (delayed LAN stream or direct Icecast)."""
        with self._lock:
            coord, grp = self._get_coordinator_and_group(speaker_ip)
            cur_vol = self._get_volume(coord, grp)
            target_vol = cur_vol if cur_vol > 2 else (self._last_saved_volume or 25)
            if cur_vol > 2:
                self._last_saved_volume = cur_vol

            if use_delayed_stream:
                lan_ip = get_local_ip_for_target(coord.ip_address)
                uri = f"x-rincon-mp3radio://{lan_ip}:{port}/api/radio-stream?sonos=1"
                stream_label = f"Vertraagde stream ({lan_ip}:{port})"
            else:
                clean = direct_stream_url.replace("https://", "").replace("http://", "")
                uri = f"x-rincon-mp3radio://{clean}"
                stream_label = f"Directe {station_name} stream"

            try:
                if cur_vol > 2:
                    self._fade_volume(coord, grp, cur_vol, 0, fade_out_s)
                self._capture_queue_resume_state(coord)
                coord.play_uri(uri, title=f"{station_name} (Live)")
                time.sleep(0.25)
                self._fade_volume(coord, grp, 0, target_vol, fade_in_s)
                return {"ok": True, "speaker": coord.player_name, "uri": uri, "stream_label": stream_label}
            except Exception:
                self._set_volume(coord, grp, target_vol)
                raise

    def play_favorite(
        self,
        speaker_ip: str,
        favorite_title: str,
        new_track: bool = False,
        fade_out_s: float = 1.0,
        fade_in_s: float = 1.0,
    ) -> dict[str, Any]:
        """Fade Sonos smoothly to a Sonos Favorite (Spotify playlist), resuming or shuffling."""
        with self._lock:
            coord, grp = self._get_coordinator_and_group(speaker_ip)
            favs = coord.music_library.get_sonos_favorites(max_items=100)
            chosen = None
            for fav in favs:
                if fav.title.strip().lower() == favorite_title.strip().lower():
                    chosen = fav
                    break
            if chosen is None:
                raise ValueError(
                    f"Sonos Favoriet '{favorite_title}' niet gevonden. Voeg je Spotify-afspeellijst toe aan Sonos Favorieten."
                )

            cur_vol = self._get_volume(coord, grp)
            target_vol = cur_vol if cur_vol > 2 else (self._last_saved_volume or 25)
            if cur_vol > 2:
                self._last_saved_volume = cur_vol

            detail = "op shuffle"
            try:
                if cur_vol > 2:
                    self._fade_volume(coord, grp, cur_vol, 0, fade_out_s)

                played_via = "queue"
                played_uri = ""  # the queue route: the speaker reports x-rincon-queue:
                try:
                    already_loaded = (
                        self._loaded_favorite_title.lower() == chosen.title.lower()
                        and self._loaded_speaker_ip == coord.ip_address
                        and coord.queue_size > 0
                    )
                    if not already_loaded:
                        coord.clear_queue()
                        meta = getattr(chosen, "resource_meta_data", "") or ""
                        coord.avTransport.AddURIToQueue(
                            [
                                ("InstanceID", 0),
                                ("EnqueuedURI", chosen.get_uri()),
                                ("EnqueuedURIMetaData", meta),
                                ("DesiredFirstTrackNumberEnqueued", 0),
                                ("EnqueueAsNext", 0),
                            ]
                        )
                        self._loaded_favorite_title = chosen.title
                        self._loaded_speaker_ip = coord.ip_address
                        self._saved_queue_index = None
                        self._saved_track_position = ""
                        self._saved_track_title = ""

                    q_size = int(coord.queue_size)
                    if q_size > 0:
                        try:
                            coord.play_mode = "SHUFFLE"
                        except Exception:
                            pass

                        can_resume = (
                            not new_track
                            and already_loaded
                            and self._saved_queue_index is not None
                            and 0 <= self._saved_queue_index < q_size
                        )
                        if can_resume:
                            coord.play_from_queue(self._saved_queue_index)
                            if self._saved_track_position and self._saved_track_position != "0:00:00":
                                time.sleep(0.35)
                                try:
                                    coord.seek(self._saved_track_position)
                                except Exception as seek_exc:
                                    logger.debug("Sonos seek mislukt: %s", seek_exc)
                            try:
                                coord.play_mode = "SHUFFLE"
                            except Exception:
                                pass
                            detail = (
                                f"hervat '{self._saved_track_title}' op {self._saved_track_position} (shuffle)"
                                if self._saved_track_title
                                else f"hervat op {self._saved_track_position or 'vorige nummer'} (shuffle)"
                            )
                        else:
                            if q_size > 1:
                                candidates = [i for i in range(q_size) if i != self._saved_queue_index]
                                idx = random.choice(candidates)
                            else:
                                idx = 0
                            coord.play_from_queue(idx)
                            time.sleep(0.2)
                            try:
                                coord.play_mode = "SHUFFLE"
                            except Exception:
                                pass
                            detail = "willekeurig nummer (shuffle)"
                    else:
                        raise RuntimeError("Queue bleef leeg na toevoegen van favoriet")
                except Exception as q_exc:
                    logger.info("Queue-methode niet ondersteund voor '%s' (%s), fallback naar play_uri", chosen.title, q_exc)
                    played_via = "uri"
                    played_uri = chosen.get_uri()
                    coord.play_uri(
                        uri=played_uri,
                        meta=getattr(chosen, "resource_meta_data", "") or "",
                        title=chosen.title,
                    )

                time.sleep(0.25)
                self._fade_volume(coord, grp, 0, target_vol, fade_in_s)
                return {
                    "ok": True,
                    "speaker": coord.player_name,
                    "favorite": chosen.title,
                    "method": played_via,
                    "detail": detail,
                    "uri": played_uri,
                }
            except Exception:
                self._set_volume(coord, grp, target_vol)
                raise

    def stop(self, speaker_ip: str) -> None:
        with self._lock:
            coord, _ = self._get_coordinator_and_group(speaker_ip)
            coord.pause()

    def next_track(self, speaker_ip: str) -> None:
        with self._lock:
            coord, _ = self._get_coordinator_and_group(speaker_ip)
            coord.next()

    def previous_track(self, speaker_ip: str) -> None:
        with self._lock:
            coord, _ = self._get_coordinator_and_group(speaker_ip)
            coord.previous()

    def get_now_playing(self, speaker_ip: str) -> dict[str, Any] | None:
        try:
            coord, _ = self._get_coordinator_and_group(speaker_ip)
            info = coord.get_current_track_info()
            uri = str(info.get("uri", "") or "")
            if "radio-stream" in uri or uri.startswith("x-rincon-mp3radio"):
                return None
            title = str(info.get("title", "") or "").strip()
            artist = str(info.get("artist", "") or "").strip()
            raw_art = str(info.get("album_art", "") or "").strip()
            if raw_art.startswith("/"):
                art_url = f"http://{coord.ip_address}:1400{raw_art}"
            elif "ab67616d00001e02" in raw_art:
                art_url = raw_art.replace("ab67616d00001e02", "ab67616d0000b273")
            elif "ab67616d00004851" in raw_art:
                art_url = raw_art.replace("ab67616d00004851", "ab67616d0000b273")
            else:
                art_url = raw_art
            if not title and not artist:
                return None
            return {
                "source": "Spotify op Sonos" if "spotify" in uri.lower() else "Sonos",
                "title": title,
                "artist": artist,
                "artwork_url": art_url,
            }
        except Exception:
            return None

    def get_transport_snapshot(self, speaker_ip: str) -> PlayerSnapshot:
        """Read state, track URI and media URI of the speaker's group coordinator; unreachable on any error."""
        # Not under self._lock: an unreachable speaker would hold up manual actions for the request
        # timeout. The manager discards a snapshot that overlaps its own switch instead.
        try:
            coord, _ = self._get_coordinator_and_group(speaker_ip)
            state = str(coord.get_current_transport_info().get("current_transport_state", "") or "")
            track_uri = str(coord.get_current_track_info().get("uri", "") or "")
            media_uri = str(coord.get_current_media_info().get("uri", "") or "")
        except Exception as exc:
            logger.debug("Sonos-toestand niet leesbaar: %s", exc)
            return PlayerSnapshot(reachable=False, state="", track_uri="", media_uri="")
        return PlayerSnapshot(reachable=True, state=state, track_uri=track_uri, media_uri=media_uri)

    def set_volume(self, speaker_ip: str, volume: int) -> int:
        with self._lock:
            coord, grp = self._get_coordinator_and_group(speaker_ip)
            v = max(0, min(100, int(volume)))
            self._set_volume(coord, grp, v)
            if v > 2:
                self._last_saved_volume = v
            return v
