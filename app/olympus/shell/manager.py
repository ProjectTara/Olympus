"""Menyalakan/mematikan taskbar pengganti sesuai pengaturan.

- "taskbar_aktif": nyala/mati.
- "monitor_taskbar" = "semua" (bawaan): satu set pulau di setiap monitor, dan taskbar
  asli di semua monitor disembunyikan. "utama": pulau hanya di monitor utama; taskbar
  asli di monitor lain dibiarkan.

Setiap pulau menampilkan semua aplikasi (sama dengan pengaturan Windows "tampilkan
aplikasi di semua taskbar"). Monitor yang dicolok/dicabut ditangani otomatis.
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
        self.windows: dict[object, IslandsWindow] = {}
        self.catalog = None
        self.start_panel = None
        self._guard = QTimer(self, interval=1000)   # sembunyikan lagi kalau Explorer memunculkan
        self._guard.timeout.connect(self.taskbar.ensure_hidden)
        self._rebuild_soon = QTimer(self, singleShot=True, interval=500)
        self._rebuild_soon.timeout.connect(self._restart)
        app = QGuiApplication.instance()
        app.screenAdded.connect(lambda _s: self._screens_changed())
        app.screenRemoved.connect(self._on_screen_removed)
        app.primaryScreenChanged.connect(lambda _s: self._screens_changed())

    @property
    def active(self) -> bool:
        return bool(self.windows)

    def target_screens(self) -> list:
        app = QGuiApplication.instance()
        if self.config["monitor_taskbar"] == "semua":
            primary = app.primaryScreen()
            return [primary] + [s for s in app.screens() if s is not primary]
        return [app.primaryScreen()] if app.primaryScreen() is not None else []

    def apply_config(self, force: bool = False):
        want = self.config["taskbar_aktif"]
        if want and (force or not self.active):
            if self.active:
                self.disable()
            self.enable()
        elif not want and self.active:
            self.disable()

    def enable(self):
        screens = self.target_screens()
        if not screens:
            return
        self.taskbar.primary_only = self.config["monitor_taskbar"] != "semua"
        try:
            self.taskbar.take_over()
        except Exception:
            log.exception("menyembunyikan taskbar asli gagal; taskbar pengganti tidak dinyalakan")
            self.taskbar.release()
            return
        self.pins.sync_windows_pins()
        for i, screen in enumerate(screens):
            self._add(screen, hotkey=(i == 0))
        self._guard.start()

    def _add(self, screen, hotkey: bool):
        w = IslandsWindow(screen, self.pins, self.api, self.layout.state if self.layout else None,
                          hotkey=hotkey)
        w.emergency.connect(self.emergency)
        w.explorer_restarted.connect(self._rebuild_soon.start)
        w.peek_toggled.connect(self.taskbar.peek)
        w.start_requested.connect(self.toggle_start)
        w.start()
        self.windows[screen] = w
        log.info("pulau taskbar dibuat di monitor %s", screen.name())

    def toggle_start(self, anchor, screen):
        if self.start_panel is None:
            from .startmenu import AppCatalog, StartPanel
            self.catalog = AppCatalog()
            self.start_panel = StartPanel(self.catalog, self.api)
        self.start_panel.toggle_at(anchor, screen)

    def disable(self):
        self._guard.stop()
        if self.start_panel is not None:
            self.start_panel.hide()
        for w in list(self.windows.values()):
            w.shutdown()
            w.deleteLater()
        self.windows.clear()
        self.taskbar.release()

    def _restart(self):
        """Explorer dimulai ulang atau susunan monitor berubah: pasang ulang dari awal."""
        if self.active:
            log.info("memasang ulang taskbar pengganti")
            self.disable()
            self.enable()

    def _screens_changed(self):
        if self.active:
            self._rebuild_soon.start()

    def _on_screen_removed(self, screen):
        w = self.windows.pop(screen, None)
        if w is not None:
            w.shutdown()
            w.deleteLater()
        self._screens_changed()

    def emergency(self):
        self.config["taskbar_aktif"] = False
        self.config.save()
        self.disable()
        self.notify.emit("Taskbar Windows dikembalikan (Ctrl+Alt+Shift+T). "
                         "Nyalakan lagi dari menu: Ganti taskbar Windows.")

    def shutdown(self):
        if self.active:
            self.disable()
