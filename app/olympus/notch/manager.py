"""Mengelola jendela notch per monitor, notch besar, Live Activity, dan strip.

- "monitor_notch" = "utama": satu notch di monitor utama.
- "monitor_notch" = "semua": satu notch di setiap monitor. Masing-masing
  punya mode Mengalah/sembunyi sendiri, sesuai jendela di monitornya.
- "perilaku_notch" = "pesan_ruang": strip 32 px (AppBar) di setiap monitor yang punya notch.

Monitor yang dicolok/dicabut (misalnya laptop di-dock di kantor), perubahan
monitor utama, resolusi, atau skala DPI ditangani otomatis lewat sinyal QScreen.

Satu backend media, satu timer, satu rak, dan satu riwayat clipboard dipakai
bersama oleh semua notch.
"""
from __future__ import annotations

import dataclasses
import logging
import sys
import time
from collections import deque

from PySide6.QtCore import QObject, QPoint, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QPixmap

from ..live.detector import Activity, timer_done
from ..media.backend import MediaBackend
from ..media import lyrics
from ..media.model import MediaState
from ..tools.clip import ClipModel, is_secret_formats
from ..tools.shelf import ShelfModel
from ..tools.timer import TimerModel
from . import avoid
from .window import NotchSettings, NotchWindow

log = logging.getLogger("olympus.notch.manager")


class NotchManager(QObject):
    _state_from_backend = Signal(object)
    _activity_from_thread = Signal(object)
    menu_requested = Signal(QPoint)

    def __init__(self, backend: MediaBackend, config, layout=None, system_monitor: bool = True):
        super().__init__()
        self.backend = backend
        self.config = config
        self.layout = layout
        self.windows: dict[object, NotchWindow] = {}
        self.strips: dict[object, object] = {}
        self.state: MediaState | None = None
        self.art: QPixmap | None = None
        self._art_bytes = None
        self._started = False
        self.timer = TimerModel()
        self.shelf = ShelfModel(layout.config / "rak.json" if layout else None).load()
        self.clip = ClipModel()
        self.big = None
        self._big_window: NotchWindow | None = None
        self._queue: deque[Activity] = deque()
        self._current: Activity | None = None
        self._activity_end = QTimer(self, singleShot=True)
        self._activity_end.timeout.connect(self._next_activity)
        self._timer_tick = QTimer(self, interval=250)
        self._timer_tick.timeout.connect(self._on_timer_tick)
        self._monitor = None
        self._want_monitor = system_monitor
        self.lyrics = None                  # lirik lagu yang sedang diputar (hanya di memori)
        self._lyrics_key = None
        self._lyrics_busy = False           # satu pencarian sekaligus (thread latar dipakai bersama)
        self._lyrics_next = None            # lagu terbaru yang menunggu giliran
        self.fetch_lyrics = lyrics.fetch    # diganti di tes

        self._state_from_backend.connect(self._on_state)
        self._activity_from_thread.connect(self.push_activity)
        app = QGuiApplication.instance()
        app.screenAdded.connect(lambda _s: self.rebuild())
        app.screenRemoved.connect(self._on_screen_removed)
        app.primaryScreenChanged.connect(lambda _s: self.rebuild())
        app.clipboard().dataChanged.connect(self._on_clipboard)

    # ------------------------------------------------------------ pengaturan
    def settings(self) -> NotchSettings:
        c = self.config
        return NotchSettings(behavior=c["perilaku_notch"], clock=c["jam_notch"],
                             seconds=c["jam_detik"], open_on=c["buka_kartu"],
                             shape=c["bentuk_notch"], lyrics=c["lirik_lagu"])

    def target_screens(self) -> list:
        app = QGuiApplication.instance()
        if self.config["monitor_notch"] == "semua":
            return list(app.screens())
        primary = app.primaryScreen()
        return [primary] if primary is not None else []

    def apply_config(self):
        s = self.settings()
        for w in self.windows.values():
            w.apply_settings(s)
            w.set_enabled(self.config["notch_aktif"])
        self._want_lyrics(self.state)
        self.rebuild()
        self._sync_monitor()

    # ------------------------------------------------------------ siklus hidup
    def start(self):
        self._started = True
        self.rebuild()
        self.backend.start(self._state_from_backend.emit)  # dipanggil dari thread backend
        self._timer_tick.start()
        self._sync_monitor()

    def shutdown(self):
        self._timer_tick.stop()
        self._activity_end.stop()
        if self._monitor:
            self._monitor.stop()
            self._monitor = None
        if self.big is not None:
            self.big.hide()
            self.big.deleteLater()
            self.big = None
        for screen in list(self.strips):
            self._remove_strip(screen)
        for w in list(self.windows.values()):
            w.shutdown()
            w.deleteLater()
        self.windows.clear()
        self.backend.stop()

    def _sync_monitor(self):
        want = self._want_monitor and self.config["live_activity"]
        if want and self._monitor is None:
            from ..live.monitor import SystemMonitor
            self._monitor = SystemMonitor(self._activity_from_thread.emit)
            self._monitor.start()
        elif not want and self._monitor is not None:
            self._monitor.stop()
            self._monitor = None

    def rebuild(self):
        """Sesuaikan jendela notch dan strip dengan monitor yang ada dan pengaturan."""
        if not self._started:
            return
        targets = self.target_screens()
        for screen in [s for s in self.windows if s not in targets]:
            self._remove(screen)
        for screen in targets:
            if screen not in self.windows:
                w = NotchWindow(screen, self.settings(), self.command)
                w.enabled = self.config["notch_aktif"]
                w.timer = self.timer
                w.context_menu.connect(self.menu_requested)
                w.open_big.connect(lambda tab, w=w: self.open_big(w, tab))
                w.set_state(self.state)
                w.set_lyrics(self.lyrics)
                w.start()
                if self._current is not None:
                    w.show_activity(self._current)
                self.windows[screen] = w
                log.info("notch dibuat di monitor %s %s", screen.name(), screen.geometry())
        self._sync_strips(targets)

    def _sync_strips(self, targets):
        want = set(targets) if (self.config["perilaku_notch"] == "pesan_ruang"
                                and self.config["notch_aktif"]) else set()
        for screen in [s for s in self.strips if s not in want]:
            self._remove_strip(screen)
        for screen in want:
            if screen not in self.strips:
                from .strip import StripWindow
                strip = StripWindow(screen, self.layout)
                strip.start()
                self.strips[screen] = strip
                if screen in self.windows:
                    self.windows[screen].raise_()   # notch di atas strip

    def _remove_strip(self, screen):
        strip = self.strips.pop(screen, None)
        if strip is not None:
            strip.shutdown()
            strip.deleteLater()

    def _on_screen_removed(self, screen):
        self._remove(screen)
        self._remove_strip(screen)
        if self.big is not None and self.big.screen_ is screen:
            self.big.hide()
            self._big_window = None
        self.rebuild()

    def _remove(self, screen):
        w = self.windows.pop(screen, None)
        if w is not None:
            log.info("notch dihapus dari monitor %s", screen.name())
            w.shutdown()
            w.deleteLater()

    # ------------------------------------------------------------ notch besar
    def _ensure_big(self):
        if self.big is None:
            from .big import BigNotch
            self.big = BigNotch(self.command, self.timer, self.shelf, self.clip)
            self.big.closed.connect(self._on_big_closed)
        return self.big

    def open_big(self, window: NotchWindow, tab: str = ""):
        big = self._ensure_big()
        if self._big_window is not None and self._big_window is not window:
            self._restore_window(self._big_window)
        self._big_window = window
        window.set_expanded(False)
        window.hide()
        if not tab:
            tab = "musik" if self.state is not None else big.current_tab
        big.island = 1.0 if self.config["bentuk_notch"] == "island" else 0.0
        big.set_media(self.state, self.art)
        big.music.set_lyrics(self.lyrics)
        big.open_on(window.screen_, tab)

    def _on_big_closed(self):
        if self._big_window is not None:
            self._restore_window(self._big_window)
            self._big_window = None

    def _restore_window(self, w: NotchWindow):
        if w.enabled and w.mode != avoid.HIDDEN and w in self.windows.values():
            w.show()

    # ------------------------------------------------------------ media
    def _on_state(self, state: MediaState | None):
        self.state = state
        if state is None:
            self.art, self._art_bytes = None, None
        elif state.art is not self._art_bytes:
            self._art_bytes = state.art
            pm = QPixmap()
            self.art = pm if state.art and pm.loadFromData(state.art) else None
        self._want_lyrics(state)
        for w in self.windows.values():
            w.set_state(state)
        if self.big is not None:
            self.big.set_media(state, self.art)

    # ------------------------------------------------------------ lirik
    def _want_lyrics(self, state: MediaState | None):
        """Lagu berganti: lirik lama dibuang, lirik baru dicari di latar."""
        key = state.track_key if (state is not None and self.config["lirik_lagu"]) else None
        if key == self._lyrics_key:
            return
        self._lyrics_key = key
        self._set_lyrics(None)
        if key is None or not state.title or not state.artist:
            self._lyrics_next = None
            return
        if self._lyrics_busy:
            # Lagu dilewati cepat (atau jaringan lambat): jangan menumpuk permintaan yang bisa
            # menunggu batas waktu dan memenuhi thread latar; cari lagu terakhir saja.
            self._lyrics_next = state
            return
        self._fetch_lyrics(key, state)

    def _fetch_lyrics(self, key, state: MediaState):
        from .. import VERSION, background
        ua = f"Olympus/{VERSION} (https://github.com/ProjectTara/Olympus)"
        fetch = self.fetch_lyrics

        def quiet(*args):
            try:
                return fetch(*args)
            except (OSError, ValueError) as e:      # offline, waktu habis, jawaban rusak
                log.info("lirik tidak bisa diambil: %s", type(e).__name__)
                return None
        self._lyrics_busy = True
        background.run(quiet, state.title, state.artist, state.album, state.duration, ua,
                       done=lambda res, key=key: self._lyrics_done(key, res),
                       failed=lambda _e, key=key: self._lyrics_done(key, None), what="lirik")

    def _lyrics_done(self, key, res):
        self._lyrics_busy = False
        waiting, self._lyrics_next = self._lyrics_next, None
        if waiting is not None and waiting.track_key == self._lyrics_key:
            self._fetch_lyrics(self._lyrics_key, waiting)
        if key != self._lyrics_key:
            return                              # lagu sudah berganti
        log.info("lirik %s", f"ketemu ({len(res)} baris)" if res is not None else "tidak ketemu")
        self._set_lyrics(res)

    def _set_lyrics(self, res):
        self.lyrics = res
        for w in self.windows.values():
            w.set_lyrics(res)
        if self.big is not None:
            self.big.music.set_lyrics(res)

    def command(self, name: str):
        """Tombol media. Putar/jeda langsung diperbarui di layar (optimistis);
        status asli dari SMTC menyusul dalam ±0,2 detik."""
        if name == "play_pause" and self.state is not None:
            now = time.monotonic()
            self._on_state(dataclasses.replace(
                self.state, playing=not self.state.playing,
                position=self.state.position_at(now), sampled_at=now))
        self.backend.command(name)

    # ------------------------------------------------------------ Live Activity
    def push_activity(self, activity: Activity):
        if not self.config["live_activity"] and activity.kind != "timer":
            return
        # aktivitas sejenis yang belum tampil diganti yang terbaru
        self._queue = deque(a for a in self._queue if a.kind != activity.kind)
        self._queue.append(activity)
        if self._current is None:
            self._next_activity()

    def _next_activity(self):
        if self._current is not None:
            for w in self.windows.values():
                w.clear_activity()
        self._current = self._queue.popleft() if self._queue else None
        if self._current is None:
            return
        for w in self.windows.values():
            w.show_activity(self._current)
        self._activity_end.start(int(self._current.seconds * 1000))

    def _on_timer_tick(self):
        if self.timer.poll_finished():
            log.info("timer selesai")
            self.push_activity(timer_done())
            if sys.platform == "win32":
                try:
                    import winsound
                    winsound.MessageBeep(winsound.MB_ICONASTERISK)
                except Exception:
                    pass
        if self.timer.active:
            for w in self.windows.values():
                w.update()

    # ------------------------------------------------------------ clipboard
    def _on_clipboard(self, mime=None):
        if not self.config["riwayat_clip"]:
            return
        if mime is None:
            mime = QGuiApplication.clipboard().mimeData()
        if mime is None or not mime.hasText():
            return
        if is_secret_formats(list(mime.formats())):
            log.info("isi clipboard ditandai rahasia; tidak disimpan")
            return
        self.clip.add(mime.text())
