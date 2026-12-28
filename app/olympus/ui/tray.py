"""Ikon tray: pengaturan notch/taskbar, Perangkat ini (autostart, ekspor/impor), update, log.

Kalau tray tidak tersedia (misalnya CI offscreen), jendela kecil dipakai sebagai gantinya.
"""
from __future__ import annotations

import logging
import threading
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import (QApplication, QFileDialog, QLabel, QSystemTrayIcon,
                               QVBoxLayout, QWidget)

from .. import APP_NAME, VERSION, autostart, background, diag, transfer, update_client
from . import dialogs
from .logo import app_icon
from .menus import add_taskbar_look
from olympus_launcher import EXIT_RESTART
from olympus_launcher.state import Layout
from .menustyle import StyledMenu

log = logging.getLogger("olympus.ui")

HEALTHY_AFTER_MS = 20_000
FIRST_CHECK_MS = 60_000


def make_icon() -> QIcon:
    return app_icon()


class _Bridge(QObject):
    """Mengirim hasil kerja thread latar ke thread GUI."""
    checked = Signal(dict, bool)
    prepared = Signal(dict)


class TrayApp:
    def __init__(self, app: QApplication, layout: Layout, config, notches=None, shell=None):
        self.app, self.layout, self.config, self.notches = app, layout, config, notches
        self.shell = shell
        self.busy = False
        self.bridge = _Bridge()
        self.bridge.checked.connect(self._on_checked)
        self.bridge.prepared.connect(self._on_prepared)

        self.menu = StyledMenu()
        self.build_menu()

        self.tray = None
        self.window = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.app.setWindowIcon(make_icon())   # juga ikon wizard dan dialog
            self.tray = QSystemTrayIcon(make_icon())
            self.tray.setToolTip(f"{APP_NAME} {VERSION}")
            self.tray.setContextMenu(self.menu)
            self.tray.show()
        else:
            self.window = QWidget()
            self.window.setWindowTitle(APP_NAME)
            box = QVBoxLayout(self.window)
            box.addWidget(QLabel(f"{APP_NAME} {VERSION} berjalan (tray tidak tersedia)."))
            self.window.show()

        QTimer.singleShot(HEALTHY_AFTER_MS, self.mark_healthy)
        # Installer/uninstaller menulis state/quit-request: keluar rapi supaya file bisa diganti.
        self.quit_timer = QTimer()
        self.quit_timer.setInterval(1000)
        self.quit_timer.timeout.connect(self._check_quit_request)
        self.quit_timer.start()
        if self.config["cek_update_otomatis"]:
            QTimer.singleShot(FIRST_CHECK_MS, lambda: self.check(manual=False))
            self.timer = QTimer()
            self.timer.setInterval(self.config["interval_cek_jam"] * 3600 * 1000)
            self.timer.timeout.connect(lambda: self.check(manual=False))
            self.timer.start()

    def build_menu(self):
        """Menu tray ringkas; semua pengaturan ada di jendela Pengaturan."""
        self.menu.clear()
        title = QAction(f"{APP_NAME} {VERSION}", self.menu)
        title.setEnabled(False)
        self.menu.addAction(title)
        self.menu.addSeparator()
        self.menu.addAction("Pengaturan…").triggered.connect(lambda: self.open_settings())
        self.menu.addSeparator()
        if self.shell is not None and not getattr(self, "_shell_hooked", False):
            self.shell.notify.connect(self._on_shell_notify)
            # klik kanan pulau kanan: menu Taskbar Olympus singkat + jalan ke Pengaturan
            self.shell.look_menu = self._look_menu
            self._shell_hooked = True
        if self.notches is not None and not getattr(self, "_notch_hooked", False):
            # Klik kanan notch membuka menu yang sama dengan ikon tray.
            self.notches.menu_requested.connect(lambda pos: self.menu.popup(pos))
            self._notch_hooked = True
        self.act_check = self.menu.addAction("Cek update")
        self.act_check.triggered.connect(lambda: self.check(manual=True))
        self.act_check.setEnabled(not self.busy)
        self.menu.addAction("Salin info untuk laporan masalah").triggered.connect(self.copy_diagnostics)
        self.menu.addSeparator()
        self.menu.addAction("Keluar").triggered.connect(lambda: self.app.exit(0))
        if getattr(self, "settings", None) is not None:
            self.settings.refresh()

    def _look_menu(self, m):
        add_taskbar_look(m, self.config, self._on_setting)
        m.addSeparator()
        m.addAction("Semua pengaturan…", lambda: self.open_settings("Taskbar"))

    def open_settings(self, page: str | None = None):
        if getattr(self, "settings", None) is None:
            from .settings import Actions, SettingsWindow
            self.settings = SettingsWindow(self.config, Actions(
                on_change=self._on_setting,
                autostart_get=autostart.is_enabled,
                autostart_set=self.set_autostart,
                previews_set=self.set_previews,
                export=self.export_settings,
                import_=self.import_settings,
                check_update=lambda: self.check(manual=True),
                copy_info=self.copy_diagnostics,
                open_logs=self.open_logs,
                version=f"{APP_NAME} {VERSION}",
                has_notch=self.notches is not None,
                has_shell=self.shell is not None))
            self.settings.setWindowIcon(make_icon())
        self.settings.open(page)
        return self.settings

    # ------------------------------------------------------------ perangkat
    @property
    def pins(self):
        return self.shell.pins if self.shell is not None else None

    @property
    def icons(self):
        return self.shell.custom if self.shell is not None else None

    def set_previews(self, on: bool):
        self.config["ikut_pratinjau"] = bool(on)
        self.config.save()
        self._message("Cek update juga melihat versi pratinjau bertanda tangan." if on else
                      "Hanya rilis resmi. Versi sekarang tetap dipakai sampai rilis resmi berikutnya.")
        if on:
            self.check(manual=True)

    def set_autostart(self, on: bool):
        if not autostart.set_enabled(on, self.layout.home):
            if getattr(self, "settings", None) is not None:
                self.settings.refresh()           # sakelar kembali ke keadaan sebenarnya
            self._message("Pengaturan Windows menolak perubahan ini (kebijakan kantor?).")

    def export_settings(self):
        default = str(Path.home() / "Desktop" / "Olympus-pengaturan.json")
        path, _ = QFileDialog.getSaveFileName(None, "Ekspor pengaturan Olympus", default,
                                              "Pengaturan Olympus (*.json)")
        if not path:
            return
        try:
            transfer.export_file(Path(path), self.config, self.pins, VERSION, self.icons)
        except OSError as e:
            dialogs.info(None, f"Ekspor gagal: {e}")
            return
        self._message(f"Pengaturan disimpan ke {Path(path).name}. Buka file ini di perangkat lain "
                      "lewat Perangkat ini > Impor pengaturan.")

    def import_settings(self):
        path, _ = QFileDialog.getOpenFileName(None, "Impor pengaturan Olympus", str(Path.home()),
                                              "Pengaturan Olympus (*.json)")
        if path:
            self.import_from(Path(path))

    def import_from(self, path: Path) -> transfer.ImportReport | None:
        try:
            rep = transfer.import_data(transfer.read_file(path), self.config, self.pins, icons=self.icons)
        except transfer.TransferError as e:
            dialogs.info(None, f"Impor gagal: {e}")
            return None
        self.config.save()
        self.apply_all()
        self._message("Diimpor: " + rep.summary())
        return rep

    def apply_all(self):
        if self.notches is not None:
            self.notches.apply_config()
        if self.shell is not None:
            self.shell.apply_config(force=True, reason="pengaturan dimuat ulang (wizard/impor)")
        self.build_menu()

    def show_welcome(self):
        """Perangkat baru (belum ada settings.json): wizard sekali, lalu petunjuk biasa."""
        from .wizard import WelcomeWizard
        w = WelcomeWizard(self.config, self.pins, self.layout.home, icons=self.icons)
        w.exec()
        w.apply()
        self.apply_all()
        self.show_first_run_hint()

    def _message(self, text: str):
        if self.tray is not None:
            self.tray.showMessage(APP_NAME, text, QSystemTrayIcon.Information, 8000)
        log.info("%s", text)

    # ------------------------------------------------------------ notch
    def _on_setting(self, key, value):
        self.config[key] = value
        self.config.save()
        if key == "monitor_taskbar":
            self.shell.apply_config(force=True, reason=f"monitor taskbar diubah ke {value}")
        elif key in ("ukuran_taskbar", "posisi_ikon_taskbar", "taskbar_sembunyi_otomatis",
                     "jam_taskbar_detik", "kaca_buram"):
            if self.shell is not None:
                self.shell.apply_look()
        elif key == "tombol_win_mulai":
            self.shell.apply_winkey()
        elif key == "animasi_minimalkan":
            if self.shell is not None:
                self.shell.apply_minimize()
        elif key == "taskbar_aktif":
            if value and not self.config["sudah_lihat_petunjuk_taskbar"]:
                self.notify("Taskbar pengganti aktif. Kalau ada masalah, tekan Ctrl+Alt+Shift+T "
                            "untuk mengembalikan taskbar Windows.")
                self.config["sudah_lihat_petunjuk_taskbar"] = True
                self.config.save()
            self.shell.apply_config(reason="Ganti taskbar Windows " + ("dinyalakan" if value
                                                                         else "dimatikan"))
        elif self.notches is not None:
            self.notches.apply_config()
        if getattr(self, "settings", None) is not None and self.settings.isVisible():
            self.settings.refresh()               # perubahan dari klik kanan pulau ikut tampil

    def _on_shell_notify(self, text: str):
        if getattr(self, "settings", None) is not None:
            self.settings.refresh()               # mis. taskbar dimatikan karena darurat
        self.notify(text)

    def show_first_run_hint(self):
        if self.config["sudah_lihat_petunjuk"] or self.tray is None:
            return
        self.tray.showMessage(
            f"{APP_NAME} berjalan",
            "Notch ada di tengah atas layar. Diamkan kursor di sana untuk membuka kartu; "
            "klik kanan notch untuk pengaturan.", QSystemTrayIcon.Information, 10000)
        self.config["sudah_lihat_petunjuk"] = True
        self.config.save()

    def _check_quit_request(self):
        if (self.layout.state / "quit-request").exists():
            log.info("installer meminta Olympus berhenti")
            self.app.exit(0)

    # ------------------------------------------------------------ health
    def diagnostics(self) -> str:
        extra = {"Taskbar Olympus": "aktif" if self.shell is not None and self.config["taskbar_aktif"]
                 else "mati",
                 "Mulai otomatis": "ya" if autostart.is_enabled() else "tidak"}
        return diag.report(VERSION, self.layout.home, self.config, self.app.screens(),
                           getattr(self, "watchdog", None), extra)

    def copy_diagnostics(self):
        try:
            text = self.diagnostics()
        except Exception as e:
            log.exception("info diagnosa gagal disusun")
            text = f"Olympus {VERSION}: info diagnosa gagal disusun ({e})"
        self.app.clipboard().setText(text)
        self._message("Info Olympus disalin. Tempel (Ctrl+V) di chat atau laporan masalah.")

    def mark_healthy(self):
        self.layout.mark_healthy(VERSION)
        log.info("%s dinyatakan sehat", VERSION)

    # ------------------------------------------------------------ update
    def check(self, manual: bool):
        if self.busy:
            return
        self.busy = True
        self.act_check.setEnabled(False)
        if getattr(self, "settings", None) is not None:
            self.settings.check_button.setEnabled(False)
        previews = self.config["ikut_pratinjau"]
        threading.Thread(target=lambda: self.bridge.checked.emit(update_client.check(previews), manual),
                         daemon=True).start()

    def _on_checked(self, result: dict, manual: bool):
        status = result.get("status")
        if status == "update":
            tag = result["tag"]
            if dialogs.ask(
                    None, f"{APP_NAME} {tag} tersedia (sekarang {VERSION}).\n\n"
                    "Unduh dan verifikasi sekarang? Aplikasi tetap berjalan selama proses ini.",
                    yes="Unduh sekarang", no="Nanti"):
                threading.Thread(
                    target=lambda: self.bridge.prepared.emit(
                        update_client.prepare(tag, result["sha"], self.config["ikut_pratinjau"])),
                         daemon=True).start()
                return
        elif manual and status == "none":
            self.notify(f"{APP_NAME} {VERSION} sudah versi terbaru.")
        elif manual:
            self.notify(f"Cek update gagal: {result.get('message', 'tidak diketahui')}", error=True)
        elif status == "error":
            log.warning("cek update otomatis gagal: %s", result.get("message"))
        self._done()

    def _on_prepared(self, result: dict):
        self._done()
        if result.get("status") != "ready":
            self.notify(f"Update ditolak: {result.get('message', 'tidak diketahui')}", error=True)
            return
        tag = result["tag"]
        if dialogs.ask(
                None, f"{APP_NAME} {tag} sudah diverifikasi dan siap.\n\n"
                "Mulai ulang sekarang? Kalau tidak, versi baru dipakai saat Olympus dibuka lagi.",
                yes="Mulai ulang Olympus", no="Nanti"):
            log.info("restart untuk memasang %s", tag)
            self.app.exit(EXIT_RESTART)

    def _done(self):
        self.busy = False
        self.act_check.setEnabled(True)
        if getattr(self, "settings", None) is not None:
            self.settings.check_button.setEnabled(True)

    # ------------------------------------------------------------ lain-lain
    def notify(self, text: str, error: bool = False):
        log.info("notifikasi: %s", text)
        if self.tray:
            icon = QSystemTrayIcon.Warning if error else QSystemTrayIcon.Information
            self.tray.showMessage(APP_NAME, text, icon, 6000)
        else:
            dialogs.info(None, text)

    def open_logs(self):
        background.open_path(str(self.layout.logs))
