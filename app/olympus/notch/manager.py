"""Mengelola jendela notch per monitor dan membagikan satu backend media.

- "monitor_notch" = "utama": satu notch di monitor utama.
- "monitor_notch" = "semua": satu notch di setiap monitor. Masing-masing
  punya mode Mengalah/sembunyi sendiri, sesuai jendela di monitornya.

Monitor yang dicolok/dicabut (misalnya laptop di-dock di kantor), perubahan
monitor utama, resolusi, atau skala DPI ditangani otomatis lewat sinyal QScreen.
"""
from __future__ import annotations

import dataclasses
import logging
import time

from PySide6.QtCore import QObject, QPoint, Signal
from PySide6.QtGui import QGuiApplication

from ..media.backend import MediaBackend
from ..media.model import MediaState
from .window import NotchSettings, NotchWindow

log = logging.getLogger("olympus.notch.manager")


class NotchManager(QObject):
    _state_from_backend = Signal(object)
    menu_requested = Signal(QPoint)

    def __init__(self, backend: MediaBackend, config):
        super().__init__()
        self.backend = backend
        self.config = config
        self.windows: dict[object, NotchWindow] = {}
        self.state: MediaState | None = None
        self._started = False
        self._state_from_backend.connect(self._on_state)
        app = QGuiApplication.instance()
        app.screenAdded.connect(lambda _s: self.rebuild())
        app.screenRemoved.connect(self._on_screen_removed)
        app.primaryScreenChanged.connect(lambda _s: self.rebuild())

    # ------------------------------------------------------------ pengaturan
    def settings(self) -> NotchSettings:
        c = self.config
        return NotchSettings(behavior=c["perilaku_notch"], clock=c["jam_notch"],
                             seconds=c["jam_detik"], open_on=c["buka_kartu"])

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
        self.rebuild()

    # ------------------------------------------------------------ siklus hidup
    def start(self):
        self._started = True
        self.rebuild()
        self.backend.start(self._state_from_backend.emit)  # dipanggil dari thread backend

    def shutdown(self):
        for w in list(self.windows.values()):
            w.shutdown()
            w.deleteLater()
        self.windows.clear()
        self.backend.stop()

    def rebuild(self):
        """Sesuaikan jendela notch dengan monitor yang ada dan pengaturan monitor."""
        if not self._started:
            return
        targets = self.target_screens()
        for screen in [s for s in self.windows if s not in targets]:
            self._remove(screen)
        for screen in targets:
            if screen not in self.windows:
                w = NotchWindow(screen, self.settings(), self.command)
                w.enabled = self.config["notch_aktif"]
                w.context_menu.connect(self.menu_requested)
                w.set_state(self.state)
                w.start()
                self.windows[screen] = w
                log.info("notch dibuat di monitor %s %s", screen.name(), screen.geometry())

    def _on_screen_removed(self, screen):
        self._remove(screen)
        self.rebuild()

    def _remove(self, screen):
        w = self.windows.pop(screen, None)
        if w is not None:
            log.info("notch dihapus dari monitor %s", screen.name())
            w.shutdown()
            w.deleteLater()

    # ------------------------------------------------------------ media
    def _on_state(self, state: MediaState | None):
        self.state = state
        for w in self.windows.values():
            w.set_state(state)

    def command(self, name: str):
        """Tombol kartu media. Putar/jeda langsung diperbarui di layar (optimistis);
        status asli dari SMTC menyusul dalam ±0,2 detik."""
        if name == "play_pause" and self.state is not None:
            now = time.monotonic()
            self._on_state(dataclasses.replace(
                self.state, playing=not self.state.playing,
                position=self.state.position_at(now), sampled_at=now))
        self.backend.command(name)
