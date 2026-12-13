"""AppBar Windows: jendela yang memesan ruang di tepi layar (seperti taskbar).

Dipakai strip "Pesan ruang" (atas) dan pulau taskbar (bawah). Handle dicatat
di state/appbars.json supaya peluncur bisa melepasnya kalau aplikasi crash.
"""
from __future__ import annotations

import json
import logging
from typing import Callable

from . import winapi

log = logging.getLogger("olympus.shell.appbar")

Rect = tuple[int, int, int, int]

CALLBACK_MSG = winapi.register_window_message("OlympusAppBar") if winapi.IS_WINDOWS else 0


class AppBar:
    def __init__(self, hwnd: int, edge: int, thickness: Callable[[], int],
                 monitor: Callable[[], Rect], state_dir=None, on_fullscreen=None):
        self.hwnd = hwnd
        self.edge = edge
        self.thickness = thickness        # ketebalan dalam piksel fisik
        self.monitor = monitor            # kotak monitor dalam piksel fisik
        self.state_dir = state_dir
        self.on_fullscreen = on_fullscreen
        self.registered = False

    def register(self) -> bool:
        if not winapi.IS_WINDOWS:
            return False
        d = winapi._abd(self.hwnd)
        d.uCallbackMessage = CALLBACK_MSG
        if not winapi.appbar_message(winapi.ABM_NEW, d):
            log.warning("AppBar gagal didaftarkan")
            return False
        self.registered = True
        self._record()
        self.place()
        return True

    def place(self) -> Rect | None:
        if not self.registered:
            return None
        l, t, r, b = self.monitor()
        size = self.thickness()
        d = winapi._abd(self.hwnd)
        d.uEdge = self.edge
        if self.edge == winapi.ABE_TOP:
            d.rc = winapi.wt.RECT(l, t, r, t + size)
        else:
            d.rc = winapi.wt.RECT(l, b - size, r, b)
        winapi.appbar_message(winapi.ABM_QUERYPOS, d)
        if self.edge == winapi.ABE_TOP:
            d.rc.bottom = d.rc.top + size
        else:
            d.rc.top = d.rc.bottom - size
        winapi.appbar_message(winapi.ABM_SETPOS, d)
        rect = (d.rc.left, d.rc.top, d.rc.right, d.rc.bottom)
        winapi.set_window_pos(self.hwnd, rect)
        return rect

    def remove(self):
        if self.registered:
            winapi.appbar_message(winapi.ABM_REMOVE, winapi._abd(self.hwnd))
            self.registered = False
            self._record(remove=True)

    def handle_native(self, message) -> bool:
        """Panggil dari nativeEvent jendela. True kalau pesan milik AppBar."""
        if not self.registered:
            return False
        msg = winapi.wt.MSG.from_address(int(message))
        if msg.message != CALLBACK_MSG:
            return False
        if msg.wParam == winapi.ABN_POSCHANGED:
            self.place()
        elif msg.wParam == winapi.ABN_FULLSCREENAPP and self.on_fullscreen:
            self.on_fullscreen(bool(msg.lParam))
        return True

    def _record(self, remove: bool = False):
        if self.state_dir is None:
            return
        from olympus_launcher.state import atomic_write_text, read_json
        path = self.state_dir / "appbars.json"
        hwnds = set(read_json(path, {}).get("hwnd", []))
        hwnds = hwnds - {self.hwnd} if remove else hwnds | {self.hwnd}
        atomic_write_text(path, json.dumps({"hwnd": sorted(hwnds)}))
