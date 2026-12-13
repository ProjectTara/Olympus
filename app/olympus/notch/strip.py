"""Mode "Pesan ruang": strip hitam setinggi 32 px di atas satu monitor.

Di Windows strip mendaftar sebagai AppBar (SHAppBarMessage, tanpa admin),
jadi Windows mengecilkan work area: jendela yang dimaksimalkan mulai di bawah
strip dan tidak pernah tertutup notch. Notch tetap digambar di tengah strip.

Handle AppBar dicatat di state/appbars.json. Kalau Olympus crash tanpa sempat
melepas AppBar, peluncur melepasnya (olympus_launcher.watchdog.remove_appbars).
"""
from __future__ import annotations

import json
import logging
import socket
import sys
from datetime import datetime

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

from ..sysinfo import info
from .clock import format_date
from .paint import FG_DIM, font

log = logging.getLogger("olympus.notch.strip")

STRIP_H = 32

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes as wt

    class APPBARDATA(ctypes.Structure):
        _fields_ = [("cbSize", wt.DWORD), ("hWnd", wt.HWND), ("uCallbackMessage", wt.UINT),
                    ("uEdge", wt.UINT), ("rc", wt.RECT), ("lParam", wt.LPARAM)]

    ABM_NEW, ABM_REMOVE, ABM_QUERYPOS, ABM_SETPOS = 0, 1, 2, 3
    ABE_TOP = 1
    ABN_POSCHANGED, ABN_FULLSCREENAPP = 1, 2
    _shell32 = ctypes.windll.shell32
    _user32 = ctypes.windll.user32
    # Prototipe lokal (bukan argtypes global di shell32.SHAppBarMessage).
    _sh_appbar = ctypes.WINFUNCTYPE(ctypes.c_size_t, wt.DWORD, ctypes.c_void_p)(
        ("SHAppBarMessage", _shell32))

    def _appbar(msg: int, d: "APPBARDATA") -> int:
        return _sh_appbar(msg, ctypes.addressof(d))
    CALLBACK_MSG = _user32.RegisterWindowMessageW("OlympusAppBar")

    def _abd(hwnd) -> APPBARDATA:
        d = APPBARDATA()
        d.cbSize = ctypes.sizeof(d)
        d.hWnd = hwnd
        return d


class StripWindow(QWidget):
    def __init__(self, screen, layout=None):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWindowTitle("Olympus Strip")
        self.screen_ = screen
        self.layout_ = layout   # olympus_launcher.state.Layout, untuk mencatat handle AppBar
        self._registered = False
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
            self._register()
        self.refresh()
        self._timer.start()

    def shutdown(self):
        self._timer.stop()
        if sys.platform == "win32" and self._registered:
            _appbar(ABM_REMOVE, _abd(int(self.winId())))
            self._registered = False
            self._record(remove=True)
        self.hide()

    def _place(self):
        geo = self.screen_.geometry()
        self.setGeometry(geo.x(), geo.y(), geo.width(), STRIP_H)
        if sys.platform == "win32" and self._registered:
            self._set_pos()

    # ------------------------------------------------------------ AppBar (Windows)
    def _register(self):
        d = _abd(int(self.winId()))
        d.uCallbackMessage = CALLBACK_MSG
        if not _appbar(ABM_NEW, d):
            log.warning("AppBar gagal didaftarkan; strip tetap tampil tanpa memesan ruang")
            return
        self._registered = True
        self._record()
        self._set_pos()

    def _set_pos(self):
        from .avoid import monitor_rect
        hwnd = int(self.winId())
        mon = monitor_rect(hwnd)
        height = round(STRIP_H * self.screen_.devicePixelRatio())
        d = _abd(hwnd)
        d.uEdge = ABE_TOP
        d.rc = wt.RECT(mon[0], mon[1], mon[2], mon[1] + height)
        _appbar(ABM_QUERYPOS, d)
        d.rc.bottom = d.rc.top + height
        _appbar(ABM_SETPOS, d)
        _user32.SetWindowPos(hwnd, None, d.rc.left, d.rc.top, d.rc.right - d.rc.left,
                             d.rc.bottom - d.rc.top, 0x0010 | 0x0004)  # NOACTIVATE | NOZORDER

    def nativeEvent(self, event_type, message):
        if sys.platform == "win32" and self._registered:
            msg = wt.MSG.from_address(int(message))
            if msg.message == CALLBACK_MSG:
                if msg.wParam == ABN_POSCHANGED:
                    self._set_pos()
                elif msg.wParam == ABN_FULLSCREENAPP:
                    self.setVisible(not bool(msg.lParam))
                return True, 0
        return False, 0

    def _record(self, remove: bool = False):
        """Catat handle AppBar supaya peluncur bisa melepasnya kalau Olympus crash."""
        if self.layout_ is None:
            return
        from olympus_launcher.state import atomic_write_text, read_json
        path = self.layout_.state / "appbars.json"
        hwnds = set(read_json(path, {}).get("hwnd", []))
        h = int(self.winId())
        hwnds = hwnds - {h} if remove else hwnds | {h}
        atomic_write_text(path, json.dumps({"hwnd": sorted(hwnds)}))

    # ------------------------------------------------------------ isi
    def refresh(self):
        ip = info.primary_ip()
        self.left_text = " · ".join(x for x in (socket.gethostname(), ip) if x)
        now = datetime.now()
        parts = [format_date(now, year=False)]
        b = info.battery()
        if b:
            parts.append(f"{b[1]}%" + (" ⚡" if b[0] else ""))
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
