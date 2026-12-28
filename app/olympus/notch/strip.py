"""Mode "Pesan ruang": strip hitam setinggi 32 px di atas satu monitor.

Di Windows strip mendaftar sebagai AppBar (SHAppBarMessage, tanpa admin),
jadi Windows mengecilkan work area: jendela yang dimaksimalkan mulai di bawah
strip dan tidak pernah tertutup notch. Notch tetap digambar di tengah strip.

Handle AppBar dicatat di state/appbars.json. Kalau Olympus crash tanpa sempat
melepas AppBar, peluncur melepasnya (olympus_launcher.watchdog.remove_appbars).
"""
from __future__ import annotations

import logging
import socket
import sys
from datetime import datetime

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

from .. import background
from ..sysinfo import info
from .clock import format_date
from .paint import FG_DIM, font

log = logging.getLogger("olympus.notch.strip")

STRIP_H = 32


def _read_strip():
    """Dipanggil di thread latar."""
    return socket.gethostname(), info.primary_ip(), info.battery()


class StripWindow(QWidget):
    def __init__(self, screen, layout=None):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWindowTitle("Olympus Strip")
        self.screen_ = screen
        self.layout_ = layout   # olympus_launcher.state.Layout, untuk mencatat handle AppBar
        self.appbar = None
        self.left_text = ""
        self.right_text = ""
        self._timer = QTimer(self, interval=10_000)
        self._timer.timeout.connect(self.refresh)
        screen.geometryChanged.connect(lambda _g: self._place())

    # ------------------------------------------------------------ siklus hidup
    def start(self):
        self._place()
        self.show()
        if sys.platform == "win32":
            from ..notch.avoid import monitor_rect
            from ..shell.appbar import AppBar
            from ..shell.winapi import ABE_TOP
            hwnd = int(self.winId())
            self.appbar = AppBar(hwnd, ABE_TOP,
                                 lambda: round(STRIP_H * self.screen_.devicePixelRatio()),
                                 lambda: monitor_rect(hwnd),
                                 self.layout_.state if self.layout_ else None,
                                 on_fullscreen=lambda on: self.setVisible(not on))
            self.appbar.register()
        self.refresh()
        self._timer.start()

    def shutdown(self):
        self._timer.stop()
        if self.appbar is not None:
            self.appbar.remove()
            self.appbar = None
        self.hide()

    def _place(self):
        geo = self.screen_.geometry()
        self.setGeometry(geo.x(), geo.y(), geo.width(), STRIP_H)
        if self.appbar is not None:
            self.appbar.place()

    def nativeEvent(self, event_type, message):
        if self.appbar is not None and self.appbar.handle_native(message):
            return True, 0
        return False, 0

    # ------------------------------------------------------------ isi
    def refresh(self):
        # Nama komputer, IP, dan baterai dibaca di thread latar; tanggal langsung.
        background.run(_read_strip, done=self._apply, key=f"strip-{id(self)}", what="status strip")

    def _apply(self, data):
        host, ip, b = data
        self.left_text = " · ".join(x for x in (host, ip) if x)
        now = datetime.now()
        parts = [format_date(now, year=False)]
        if b:
            parts.append(f"{b[1]}%" + (" mengisi" if b[0] else ""))
        self.right_text = " · ".join(parts)
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0))
        p.setPen(FG_DIM)
        p.setFont(font(9))
        r = QRectF(18, 0, self.width() - 36, self.height())
        p.drawText(r, Qt.AlignLeft | Qt.AlignVCenter, self.left_text)
        p.drawText(r, Qt.AlignRight | Qt.AlignVCenter, self.right_text)
