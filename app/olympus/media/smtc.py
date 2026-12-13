"""Media yang sedang diputar lewat Windows SMTC (System Media Transport Controls).

SMTC adalah sumber yang sama dengan panel media bawaan Windows: Spotify,
browser (YouTube, dsb.), Media Player, dan aplikasi lain yang mendaftar.

API winrt bersifat async, jadi backend ini punya thread sendiri dengan
event loop asyncio. Hasil dikirim lewat callback dari thread itu; UI harus
meneruskannya ke thread GUI (lihat notch/window.py, sinyal Qt).
"""
from __future__ import annotations

import asyncio
import logging
import threading
import time
from datetime import datetime, timezone

from winrt.windows.media.control import (
    GlobalSystemMediaTransportControlsSessionManager as SessionManager,
    GlobalSystemMediaTransportControlsSessionPlaybackStatus as PlaybackStatus,
)
from winrt.windows.storage.streams import Buffer, InputStreamOptions

from .backend import COMMANDS, StateCallback
from .model import MediaState, source_name

log = logging.getLogger("olympus.media.smtc")

MAX_ART_BYTES = 4 * 1024 * 1024


class SmtcBackend:
    def __init__(self, poll_seconds: float = 1.0):
        self.poll_seconds = poll_seconds
        self._on_state: StateCallback | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._wake: asyncio.Event | None = None
        self._manager = None
        self._stopping = False
        self._art_key = None
        self._art: bytes | None = None
        self._last_error = ""
        self._thread: threading.Thread | None = None

    # ------------------------------------------------------------ thread
    def start(self, on_state: StateCallback) -> None:
        self._on_state = on_state
        self._thread = threading.Thread(target=self._thread_main, name="olympus-smtc", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stopping = True
        loop, wake = self._loop, self._wake
        if loop and wake and not loop.is_closed():
            loop.call_soon_threadsafe(wake.set)

    def command(self, name: str) -> None:
        if name not in COMMANDS:
            raise ValueError(name)
        loop = self._loop
        if loop and not loop.is_closed():
            asyncio.run_coroutine_threadsafe(self._command(name), loop)

    def _thread_main(self):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        try:
            loop.run_until_complete(self._main())
        except Exception:
            log.exception("thread SMTC berhenti karena galat")
            self._emit(None)
        finally:
            loop.close()

    async def _main(self):
        self._wake = asyncio.Event()
        self._manager = await SessionManager.request_async()
        log.info("SMTC siap")
        while not self._stopping:
            try:
                state = await self._read()
                self._last_error = ""
            except Exception as e:
                state = None
                if str(e) != self._last_error:
                    self._last_error = str(e)
                    log.warning("membaca SMTC gagal: %s", e)
            self._emit(state)
            self._wake.clear()
            try:
                await asyncio.wait_for(self._wake.wait(), self.poll_seconds)
            except asyncio.TimeoutError:
                pass

    def _emit(self, state):
        cb = self._on_state
        if cb is not None and not self._stopping:
            try:
                cb(state)
            except Exception:
                log.exception("callback media gagal")

    # ------------------------------------------------------------ baca
    async def _read(self) -> MediaState | None:
        session = self._manager.get_current_session() if self._manager else None
        if session is None:
            return None
        props = await session.try_get_media_properties_async()
        if props is None or not (props.title or props.artist):
            return None
        info = session.get_playback_info()
        controls = info.controls if info else None
        timeline = session.get_timeline_properties()
        playing = bool(info and info.playback_status == PlaybackStatus.PLAYING)
        position, duration = _timeline(timeline, playing)
        src = source_name(session.source_app_user_model_id or "")

        key = (props.title, props.artist, props.album_title, src)
        if key != self._art_key:
            self._art_key = key
            self._art = await _read_art(props.thumbnail)

        return MediaState(
            title=props.title or "",
            artist=props.artist or "",
            album=props.album_title or "",
            source=src,
            playing=playing,
            position=position,
            duration=duration,
            sampled_at=time.monotonic(),
            can_prev=bool(controls and controls.is_previous_enabled),
            can_next=bool(controls and controls.is_next_enabled),
            can_play_pause=bool(controls and controls.is_play_pause_toggle_enabled),
            art=self._art,
        )

    async def _command(self, name: str):
        session = self._manager.get_current_session() if self._manager else None
        if session is None:
            return
        try:
            if name == "play_pause":
                await session.try_toggle_play_pause_async()
            elif name == "next":
                await session.try_skip_next_async()
            elif name == "previous":
                await session.try_skip_previous_async()
        except Exception:
            log.exception("perintah media %s gagal", name)
        await asyncio.sleep(0.2)  # beri waktu aplikasi memperbarui statusnya
        if self._wake:
            self._wake.set()


def _timeline(timeline, playing: bool) -> tuple[float | None, float | None]:
    """(posisi, durasi) dalam detik. Banyak browser tidak mengisi timeline: hasilnya None."""
    if timeline is None:
        return None, None
    try:
        start = timeline.start_time.total_seconds()
        end = timeline.end_time.total_seconds()
        pos = timeline.position.total_seconds()
    except Exception:
        return None, None
    duration = end - start
    if duration <= 0:
        return None, None
    pos -= start
    if playing:
        try:
            updated = timeline.last_updated_time
            if updated and updated.year > 1601:
                if updated.tzinfo is None:
                    updated = updated.replace(tzinfo=timezone.utc)
                pos += max(0.0, (datetime.now(timezone.utc) - updated).total_seconds())
        except Exception:
            pass
    return max(0.0, min(pos, duration)), duration


async def _read_art(ref) -> bytes | None:
    """Gambar sampul sebagai byte (PNG/JPEG), atau None."""
    if ref is None:
        return None
    try:
        stream = await ref.open_read_async()
        size = int(stream.size)
        if size <= 0 or size > MAX_ART_BYTES:
            return None
        buf = Buffer(size)
        await stream.read_async(buf, size, InputStreamOptions.READ_AHEAD)
        return bytes(memoryview(buf))[: int(buf.length)]
    except Exception as e:
        log.info("sampul tidak bisa dibaca: %s", e)
        return None
