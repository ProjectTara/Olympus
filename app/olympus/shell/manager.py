"""Menyalakan/mematikan taskbar pengganti sesuai pengaturan "taskbar_aktif".

Pulau hanya di monitor utama. Taskbar asli di monitor lain dibiarkan apa adanya.
"""
from __future__ import annotations

import logging

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QGuiApplication

from . import winapi
from .islands import IslandsWindow, resolve_lnk
from .pins import PinStore
from .taskbar import NativeTaskbar

log = logging.getLogger("olympus.shell")


class ShellManager(QObject):
    notify = Signal(str)

    def __init__(self, config, layout=None, api=winapi):
        super().__init__()
        self.config = config
        self.layout = layout
        self.api = api
        self.pins = PinStore(layout.config / "pins.json" if layout else None, resolve_lnk).load()
        self.taskbar = NativeTaskbar(layout.state if layout else None, api)
        self.window: IslandsWindow | None = None
        self._guard = QTimer(self, interval=1000)   # sembunyikan lagi kalau Explorer memunculkan
        self._guard.timeout.connect(self.taskbar.ensure_hidden)
        QGuiApplication.instance().primaryScreenChanged.connect(lambda _s: self._restart())

    @property
    def active(self) -> bool:
        return self.window is not None

    def apply_config(self):
        want = self.config["taskbar_aktif"]
        if want and not self.active:
            self.enable()
        elif not want and self.active:
            self.disable()

    def enable(self):
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        try:
            self.taskbar.take_over()
        except Exception:
            log.exception("menyembunyikan taskbar asli gagal; taskbar pengganti tidak dinyalakan")
            self.taskbar.release()
            return
        self.window = IslandsWindow(screen, self.pins, self.api,
                                    self.layout.state if self.layout else None)
        self.window.emergency.connect(self.emergency)
        self.window.explorer_restarted.connect(self._restart)
        self.window.peek_toggled.connect(self.taskbar.peek)
        self.window.start()
        self._guard.start()

    def disable(self):
        self._guard.stop()
        if self.window is not None:
            self.window.shutdown()
            self.window.deleteLater()
            self.window = None
        self.taskbar.release()

    def _restart(self):
        """Explorer dimulai ulang atau monitor utama berganti: pasang ulang dari awal."""
        if self.active:
            log.info("memasang ulang taskbar pengganti")
            self.disable()
            self.enable()

    def emergency(self):
        self.config["taskbar_aktif"] = False
        self.config.save()
        self.disable()
        self.notify.emit("Taskbar Windows dikembalikan (Ctrl+Alt+Shift+T). "
                         "Nyalakan lagi dari menu: Ganti taskbar Windows.")

    def shutdown(self):
        if self.active:
            self.disable()
