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
import sys
import time

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import QToolTip

from . import winapi
from .customicons import CustomIcons
from .islands import IslandsWindow, resolve_lnk
from .pins import PinStore
from .taskbar import NativeTaskbar
from ..ui.menustyle import StyledMenu

log = logging.getLogger("olympus.shell")

PEEK_SECONDS = 20          # taskbar asli kembali tersembunyi setelah ini...
PEEK_TICK_MS = 500         # ...dihitung hanya selama kursor TIDAK di taskbar/panel ikon
OVERFLOW_DELAY_MS = 450    # jeda Win+B (fokus tray) lalu Enter (buka ikon tersembunyi)
PEEK_GRACE_S = 1.5         # waktu taskbar autohide untuk naik sebelum dicek
FLYOUT_POLL_MS = 50        # cari panel ikon tersembunyi setelah Enter...
FLYOUT_TRIES = 30          # ...paling lama 1,5 detik
HIDE_RECHECK_MS = 300      # setelah selesai: pastikan taskbar asli benar-benar tersembunyi


class ShellManager(QObject):
    notify = Signal(str)

    def __init__(self, config, layout=None, api=winapi):
        super().__init__()
        self.config = config
        self.layout = layout
        self.api = api
        self.pins = PinStore(layout.config / "pins.json" if layout else None, resolve_lnk).load()
        self.taskbar = NativeTaskbar(layout.state if layout else None, api)
        self.custom = CustomIcons(layout.config if layout else None)
        self.custom.changed.connect(self._custom_changed)
        self.look_menu = None        # diisi tray: isi menu "Taskbar Olympus"
        self.windows: dict[object, IslandsWindow] = {}
        self.catalog = None
        self.start_panel = None
        self.control_panel = None
        self.winkey = None
        self.minimizer = None        # animasi minimalkan Olympus (shell/minimize.py)
        self.native_anim = None      # animasi bawaan Windows dimatikan selama itu
        self._guard = QTimer(self, interval=1000)   # sembunyikan lagi kalau Explorer memunculkan
        self._guard.timeout.connect(self.taskbar.ensure_hidden)
        self.peeking = False
        self.peek_left = 0.0
        self._peek_started = 0.0
        self._flyout_tries = 0
        self._flyout_moved = 0
        self._prev_fg = 0
        self._peek_tick = QTimer(self, interval=PEEK_TICK_MS)
        self._peek_tick.timeout.connect(self._on_peek_tick)
        self._rebuild_soon = QTimer(self, singleShot=True, interval=500)
        self._rebuild_soon.timeout.connect(self._restart)
        self._rebuild_reason = ""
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

    def apply_config(self, force: bool = False, reason: str = "pengaturan"):
        """Alasan dicatat di log: memudahkan melacak kenapa taskbar asli sempat muncul."""
        want = self.config["taskbar_aktif"]
        if want and (force or not self.active):
            log.info("taskbar pengganti %s: %s", "disusun ulang" if self.active else "dinyalakan",
                     reason)
            if self.active:
                self.disable()
            self.enable()
        elif not want and self.active:
            log.info("taskbar pengganti dimatikan: %s", reason)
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
        self.apply_winkey()
        self.apply_minimize()

    # ------------------------------------------------------------ animasi minimalkan
    def minimize_effect(self) -> str:
        return self.config["animasi_minimalkan"]

    def apply_minimize(self):
        """Hook minimalkan dipasang sekali selama taskbar aktif; efeknya dibaca tiap kali."""
        from ..ui import theme
        from .minimize import DURATION_MS, MinimizeWatcher, NativeAnimation
        for w in self.windows.values():
            w.minimize_effect = self.minimize_effect()
        if self.minimizer is None and self.active:
            self.minimizer = MinimizeWatcher(self.minimize_target, self.minimize_effect,
                                             lambda: theme.current().animations)
        restorer = self.minimizer.restore if self.minimizer is not None else None
        for w in self.windows.values():
            w.restorer = restorer
        if self.native_anim is None:
            self.native_anim = NativeAnimation()
        self.native_anim.apply(self.active and self.minimize_effect() in DURATION_MS
                               and theme.current().animations)

    def minimize_target(self, hwnd: int):
        """Kotak ikon (piksel fisik) di pulau yang menjawab untuk jendela ini."""
        for w in self.windows.values():
            rect = w.min_rect(hwnd)
            if rect is not None:
                return rect
        return None

    def look(self) -> dict:
        c = self.config
        return {"size": c["ukuran_taskbar"], "align": c["posisi_ikon_taskbar"],
                "autohide": c["taskbar_sembunyi_otomatis"], "seconds": c["jam_taskbar_detik"],
                "glass": c["kaca_buram"]}

    def apply_look(self):
        """Ukuran, posisi ikon, sembunyi otomatis, jam detik: berlaku langsung di semua monitor."""
        look = self.look()
        for w in self.windows.values():
            w.set_look(**look)
        if self.start_panel is not None:
            self.start_panel.set_glass(look["glass"])
        if self.control_panel is not None:
            self.control_panel.set_glass(look["glass"])

    def _hold_islands(self) -> bool:
        return self.peeking or (self.start_panel is not None and self.start_panel.isVisible()) \
            or (self.control_panel is not None and self.control_panel.isVisible())

    def show_look_menu(self, pos):
        if self.look_menu is None:
            return
        m = StyledMenu()
        title = m.addAction("Taskbar Olympus")
        title.setEnabled(False)
        m.addSeparator()
        self.look_menu(m)
        m.exec(pos)

    def change_icon(self, key: str, name: str):
        from ..ui.iconpicker import pick_icon
        img = pick_icon(name)
        if img is not None and not self.custom.set(key, name, img):
            self.notify.emit("Ikon tidak bisa disimpan.")

    def _custom_changed(self, key: str):
        for w in self.windows.values():
            w.forget_icon(key or None)
        if self.start_panel is not None:
            self.start_panel.forget_icons()

    def _add(self, screen, hotkey: bool):
        w = IslandsWindow(screen, self.pins, self.api, self.layout.state if self.layout else None,
                          hotkey=hotkey, custom=self.custom, **self.look())
        w.hold = self._hold_islands
        w.settings_requested.connect(self.show_look_menu)
        w.icon_change_requested.connect(self.change_icon)
        w.icon_reset_requested.connect(self.custom.reset)
        w.message.connect(self.notify)
        w.emergency.connect(self.emergency)
        w.explorer_restarted.connect(lambda: self._rebuild_later("Explorer dimulai ulang"))
        w.peek_requested.connect(lambda w=w: self.toggle_peek(w))
        w.set_peek_visual(self.peeking)
        w.start_requested.connect(self.toggle_start)
        w.control_requested.connect(self.toggle_control)
        w.start()
        self.windows[screen] = w
        w.minimize_effect = self.minimize_effect()
        w.restorer = self.minimizer.restore if self.minimizer is not None else None
        log.info("pulau taskbar dibuat di monitor %s", screen.name())

    # ------------------------------------------------------------ tombol ^
    def toggle_peek(self, source=None):
        self.set_peek(not self.peeking, source)

    def set_peek(self, on: bool, source=None):
        """Satu status untuk semua monitor. Ikon tray aplikasi lain hanya ada di taskbar
        monitor utama, jadi taskbar itu yang selalu dimunculkan."""
        if on == self.peeking or (on and not self.active):
            return
        self.peeking = on
        if on:
            fg = self.api.foreground()
            self._prev_fg = fg if fg not in self._own_hwnds() else 0
        else:
            self._release_shell_focus()
        self.taskbar.peek(on)
        for w in self.windows.values():
            w.set_peek_visual(on)
        if on:
            self.peek_left = PEEK_SECONDS
            self._peek_started = time.monotonic()
            self._peek_tick.start()
            self.api.focus_tray()
            QTimer.singleShot(OVERFLOW_DELAY_MS, self._open_overflow)
            if source is not None and not source.is_primary():
                QToolTip.showText(source.caret_point(),
                                  "Ikon tray Windows dibuka di monitor utama.", source)
        else:
            self._peek_tick.stop()
            QTimer.singleShot(HIDE_RECHECK_MS, self.taskbar.ensure_hidden)

    def _own_hwnds(self) -> set:
        return {int(w.winId()) for w in self.windows.values()}

    def _release_shell_focus(self):
        """Selesai mengintip: tutup panel ikon (Esc, hanya kalau fokus di shell) dan kembalikan
        fokus ke jendela sebelumnya. Selama taskbar autohide memegang fokus, Explorer terus
        menampilkannya, jadi menyembunyikannya saja tidak cukup."""
        if not self.api.shell_has_focus():
            return                      # pengguna sudah pindah ke aplikasi lain: jangan ganggu
        self.api.dismiss_shell_focus()
        target = self._prev_fg if self._prev_fg and self.api.is_window(self._prev_fg) \
            else self.api.desktop_window()
        if target:
            self.api.activate(target)

    def _raise_islands(self):
        for w in self.windows.values():
            self.api.bring_to_top(int(w.winId()))

    def _open_overflow(self, retried: bool = False):
        if not self.peeking:
            return
        if not self.api.native_taskbar_revealed() and not retried:
            # Win+B tidak menaikkan taskbar autohide (versi/pengaturan Windows tertentu):
            # pakai cara pasti, dengan efek samping jendela bergeser sementara.
            self.taskbar.force_reveal()
            self.api.focus_tray()
            QTimer.singleShot(OVERFLOW_DELAY_MS, lambda: self._open_overflow(retried=True))
            return
        self._raise_islands()           # tombol ^ tetap terlihat dan bisa diklik di atas taskbar asli
        if not self.api.open_overflow_if_safe():
            log.info("panel ikon tersembunyi tidak dibuka otomatis (fokus/tombol tidak ada)")
            return
        self._flyout_tries = 0
        self._flyout_moved = 0
        QTimer.singleShot(FLYOUT_POLL_MS, self._place_flyout)

    def _peek_anchor_window(self):
        """Pulau monitor utama (panel ikon milik taskbar monitor utama)."""
        return next((w for w in self.windows.values() if w.is_primary()),
                    next(iter(self.windows.values()), None))

    def _place_flyout(self):
        """Pindahkan panel ikon tersembunyi (milik Explorer) ke atas tombol ^, bukan di pojok
        kanan tempat tray asli. Kalau Explorer mengembalikannya, dicoba sekali lagi, lalu
        dibiarkan (panel tetap bisa dipakai di posisi aslinya)."""
        if not self.peeking:
            return
        h = self.api.overflow_window()
        if not h:
            self._flyout_tries += 1
            if self._flyout_tries < FLYOUT_TRIES:
                QTimer.singleShot(FLYOUT_POLL_MS, self._place_flyout)
            return
        w = self._peek_anchor_window()
        if w is None:
            return
        x, top, island = w.caret_native()
        l, t, r, b = self.api.window_rect(h)
        target = self.api.place_above(x, top, (r - l, b - t), self.api.monitor_rect(island))
        if (l, t) == target:
            return
        if self._flyout_moved >= 2:
            log.info("panel ikon tersembunyi dikembalikan Explorer; dibiarkan di posisi aslinya")
            return
        self._flyout_moved += 1
        self.api.move_window(h, *target)
        QTimer.singleShot(250, self._place_flyout)     # cek: tetap di tempat?

    def _on_peek_tick(self):
        if self.api.cursor_over_shell():
            self.peek_left = PEEK_SECONDS      # sedang dipakai: hitung ulang dari awal
            return
        if (not self.taskbar.forced and time.monotonic() - self._peek_started > PEEK_GRACE_S
                and not self.api.native_taskbar_revealed() and not self.api.overflow_window()):
            self.set_peek(False)   # taskbar autohide turun sendiri dan panel ikon tertutup: selesai
            return
        self.peek_left -= PEEK_TICK_MS / 1000
        if self.peek_left <= 0:
            self.set_peek(False)

    # ------------------------------------------------------------ tombol Win
    def apply_winkey(self):
        want = bool(self.active and self.config["tombol_win_mulai"])
        if want and self.winkey is None:
            from .winkey import WinKeyHook
            self.winkey = WinKeyHook()
            self.winkey.tapped.connect(self.start_from_keyboard)
        if self.winkey is None:
            return
        if want and not self.winkey.installed:
            if not self.winkey.install() and sys.platform == "win32":
                self.notify.emit("Tombol Win tidak bisa diambil alih (ditolak Windows atau "
                                 "antivirus). Klik tombol Mulai di pulau kiri.")
        elif not want and self.winkey.installed:
            self.winkey.uninstall()

    def start_from_keyboard(self):
        """Ketukan Win: buka Menu Mulai di monitor tempat kursor berada."""
        if not self.windows:
            return
        screen = QGuiApplication.screenAt(QCursor.pos())
        w = self.windows.get(screen) or next(iter(self.windows.values()))
        self.toggle_start(w.start_anchor(), w.screen_)

    def toggle_start(self, anchor, screen):
        for w in self.windows.values():
            if w.screen_ is screen:
                w.reveal()
        if self.start_panel is None:
            from .startmenu import AppCatalog, StartPanel
            self.catalog = AppCatalog()
            self.start_panel = StartPanel(self.catalog, self.api, custom=self.custom, pins=self.pins,
                                          recent_path=self.layout.state / "terakhir.json"
                                          if self.layout else None)
            self.start_panel.set_glass(self.config["kaca_buram"])
        self.start_panel.toggle_at(anchor, screen)

    def toggle_control(self, anchor, screen, status):
        for w in self.windows.values():
            if w.screen_ is screen:
                w.reveal()
        if self.control_panel is None:
            from .controlcenter import ControlCenter
            self.control_panel = ControlCenter(self.api)
            self.control_panel.set_glass(self.config["kaca_buram"])
        self.control_panel.toggle_at(anchor, screen, status)

    def disable(self):
        # Taskbar asli dikembalikan PALING AWAL: saat Windows mati/keluar akun, proses bisa
        # dihentikan kapan saja, dan melepas hook tombol Win bisa menunggu sampai 2 detik.
        self.taskbar.release()
        if self.native_anim is not None:
            self.native_anim.release()            # pilihan pengguna dikembalikan, juga cepat
        self.set_peek(False)
        self._guard.stop()
        if self.minimizer is not None:
            self.minimizer.close()
            self.minimizer = None
        if self.winkey is not None:
            self.winkey.uninstall()
        if self.start_panel is not None:
            self.start_panel.hide()
        if self.control_panel is not None:
            self.control_panel.hide()
        for w in list(self.windows.values()):
            w.shutdown()
            w.deleteLater()
        self.windows.clear()

    def _rebuild_later(self, reason: str):
        if self.active:
            self._rebuild_reason = reason
            self._rebuild_soon.start()

    def _restart(self):
        """Explorer dimulai ulang atau susunan monitor berubah: pasang ulang dari awal."""
        if self.active:
            log.info("taskbar pengganti disusun ulang: %s", self._rebuild_reason or "tanpa alasan")
            self.disable()
            self.enable()

    def _screens_changed(self):
        from PySide6.QtGui import QGuiApplication
        n = len(QGuiApplication.screens())
        self._rebuild_later(f"susunan monitor berubah ({len(self.windows)} -> {n} monitor)")

    def _on_screen_removed(self, screen):
        w = self.windows.pop(screen, None)
        if w is not None:
            w.shutdown()
            w.deleteLater()
        self._screens_changed()

    def emergency(self):
        log.info("taskbar pengganti dimatikan: Ctrl+Alt+Shift+T")
        self.config["taskbar_aktif"] = False
        self.config.save()
        self.disable()
        self.notify.emit("Taskbar Windows dikembalikan (Ctrl+Alt+Shift+T). "
                         "Nyalakan lagi dari menu: Ganti taskbar Windows.")

    def shutdown(self):
        if self.active:
            self.disable()

    def session_ending(self):
        """Windows pasti mengakhiri sesi: kembalikan taskbar asli SEKARANG, sebelum hal lain.
        Proses bisa dihentikan kapan saja setelah ini (lihat session.py)."""
        if not self.active:
            return
        self.taskbar.release()
        if self.winkey is not None:
            self.winkey.uninstall()
