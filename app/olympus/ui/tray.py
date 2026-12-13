"""Ikon tray placeholder tahap 1: versi, Cek update, Buka log, Keluar.

Kalau tray tidak tersedia (misalnya CI offscreen), jendela kecil dipakai sebagai gantinya.
"""
from __future__ import annotations

import logging
import threading

from PySide6.QtCore import QObject, QTimer, QUrl, Signal, Qt
from PySide6.QtGui import QAction, QColor, QDesktopServices, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QLabel, QMenu, QSystemTrayIcon,
                               QVBoxLayout, QWidget)

from .. import APP_NAME, VERSION, update_client
from . import dialogs
from .menus import add_notch_settings, add_taskbar_setting
from olympus_launcher import EXIT_RESTART
from olympus_launcher.state import Layout

log = logging.getLogger("olympus.ui")

HEALTHY_AFTER_MS = 20_000
FIRST_CHECK_MS = 60_000


def make_icon() -> QIcon:
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor("#4f6bff"))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(4, 4, 56, 56, 16, 16)
    p.setBrush(QColor("#ffffff"))
    p.drawEllipse(22, 22, 20, 20)
    p.end()
    return QIcon(pm)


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

        self.menu = QMenu()
        title = QAction(f"{APP_NAME} {VERSION}", self.menu)
        title.setEnabled(False)
        self.menu.addAction(title)
        self.menu.addSeparator()
        if self.shell is not None:
            self.act_taskbar = add_taskbar_setting(self.menu, self.config, self._on_setting)
            self.shell.notify.connect(self._on_shell_notify)
            self.menu.addSeparator()
        if self.notches is not None:
            add_notch_settings(self.menu, self.config, self._on_setting)
            self.menu.addSeparator()
            # Klik kanan notch membuka menu yang sama dengan ikon tray.
            self.notches.menu_requested.connect(lambda pos: self.menu.popup(pos))
        self.act_check = self.menu.addAction("Cek update")
        self.act_check.triggered.connect(lambda: self.check(manual=True))
        self.menu.addAction("Buka folder log").triggered.connect(self.open_logs)
        self.menu.addSeparator()
        self.menu.addAction("Keluar").triggered.connect(lambda: self.app.exit(0))

        self.tray = None
        self.window = None
        if QSystemTrayIcon.isSystemTrayAvailable():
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

    # ------------------------------------------------------------ notch
    def _on_setting(self, key, value):
        self.config[key] = value
        self.config.save()
        if key == "monitor_taskbar":
            self.shell.apply_config(force=True)
        elif key == "tombol_win_mulai":
            self.shell.apply_winkey()
        elif key == "taskbar_aktif":
            if value and not self.config["sudah_lihat_petunjuk_taskbar"]:
                self.notify("Taskbar pengganti aktif. Kalau ada masalah, tekan Ctrl+Alt+Shift+T "
                            "untuk mengembalikan taskbar Windows.")
                self.config["sudah_lihat_petunjuk_taskbar"] = True
                self.config.save()
            self.shell.apply_config()
        else:
            self.notches.apply_config()

    def _on_shell_notify(self, text: str):
        self.act_taskbar.blockSignals(True)
        self.act_taskbar.setChecked(self.config["taskbar_aktif"])
        self.act_taskbar.blockSignals(False)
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
    def mark_healthy(self):
        self.layout.mark_healthy(VERSION)
        log.info("%s dinyatakan sehat", VERSION)

    # ------------------------------------------------------------ update
    def check(self, manual: bool):
        if self.busy:
            return
        self.busy = True
        self.act_check.setEnabled(False)
        threading.Thread(target=lambda: self.bridge.checked.emit(update_client.check(), manual),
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
                        update_client.prepare(tag, result["sha"])), daemon=True).start()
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

    # ------------------------------------------------------------ lain-lain
    def notify(self, text: str, error: bool = False):
        log.info("notifikasi: %s", text)
        if self.tray:
            icon = QSystemTrayIcon.Warning if error else QSystemTrayIcon.Information
            self.tray.showMessage(APP_NAME, text, icon, 6000)
        else:
            dialogs.info(None, text)

    def open_logs(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.layout.logs)))
