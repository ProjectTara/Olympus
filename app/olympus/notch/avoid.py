"""Notch mengalah ke jendela lain (mis. tab browser) dan sembunyi saat layar penuh.

`decide` adalah logika murni (dites di semua OS). `WinAvoider` memasang hook
event Windows (`SetWinEventHook`, tanpa admin) dan memanggil `decide` saat
jendela aktif berganti, digeser, atau diubah ukurannya.

Penting: kotak tabrakan selalu memakai ukuran notch NORMAL, bukan ukuran
garis 4 px. Kalau memakai ukuran saat ini, notch akan berkedip bolak-balik.
"""
from __future__ import annotations

import logging
import sys
from typing import Callable

log = logging.getLogger("olympus.notch.avoid")

Rect = tuple[int, int, int, int]  # left, top, right, bottom (piksel fisik)

NORMAL, YIELD, HIDDEN = "normal", "mengalah", "sembunyi"


def overlaps(a: Rect, b: Rect) -> bool:
    return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]


def covers(window: Rect, monitor: Rect) -> bool:
    """Jendela menutupi seluruh monitor (layar penuh di monitor itu)."""
    return (window[0] <= monitor[0] and window[1] <= monitor[1]
            and window[2] >= monitor[2] and window[3] >= monitor[3])


def is_fullscreen(covers_monitor: bool, zoomed: bool, has_caption: bool) -> bool:
    """Layar penuh: jendela menutupi seluruh monitor DAN bukan sekadar dimaksimalkan.

    Jendela maksimal biasa (punya bilah judul) tidak dihitung, walaupun menutupi monitor saat
    taskbar disembunyikan. Video layar penuh di browser (Chrome/Brave/Edge) tetap tercatat
    "maksimal" kalau sebelumnya dimaksimalkan, tapi bilah judulnya (WS_CAPTION) dilepas:
    itu layar penuh (laporan 19 Des 2026: pulau tetap tampil di atas video)."""
    return covers_monitor and (not zoomed or not has_caption)


def centered_top(monitor: Rect, width: int, height: int) -> Rect:
    """Kotak selebar `width` di tengah atas `monitor` (semua dalam piksel fisik)."""
    left = monitor[0] + (monitor[2] - monitor[0] - width) // 2
    return (left, monitor[1], left + width, monitor[1] + height)


def decide(foreground: Rect | None, notch: Rect, *, same_monitor: bool,
           fullscreen: bool, ignored: bool) -> str:
    if fullscreen:
        return HIDDEN
    if foreground is None or ignored or not same_monitor:
        return NORMAL
    return YIELD if overlaps(foreground, notch) else NORMAL


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes as wt

    _user32 = ctypes.windll.user32
    _dwmapi = ctypes.windll.dwmapi
    _shell32 = ctypes.windll.shell32

    EVENT_SYSTEM_FOREGROUND = 0x0003
    EVENT_SYSTEM_MOVESIZEEND = 0x000B
    EVENT_SYSTEM_MINIMIZEEND = 0x0017
    EVENT_OBJECT_LOCATIONCHANGE = 0x800B
    WINEVENT_OUTOFCONTEXT = 0x0000
    WINEVENT_SKIPOWNPROCESS = 0x0002
    OBJID_WINDOW = 0
    DWMWA_EXTENDED_FRAME_BOUNDS = 9
    DWMWA_CLOAKED = 14
    MONITOR_DEFAULTTONEAREST = 2
    QUNS_PRESENTATION = 4
    IGNORED_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd",
                       "Windows.UI.Core.CoreWindow"}

    _user32.MonitorFromWindow.restype = wt.HMONITOR
    _user32.MonitorFromWindow.argtypes = [wt.HWND, wt.DWORD]
    _user32.GetForegroundWindow.restype = wt.HWND
    _user32.GetWindowLongW.restype = ctypes.c_long
    _user32.GetWindowLongW.argtypes = [wt.HWND, ctypes.c_int]
    GWL_STYLE, WS_CAPTION = -16, 0x00C00000

    def _has_caption(hwnd) -> bool:
        return (_user32.GetWindowLongW(hwnd, GWL_STYLE) & WS_CAPTION) == WS_CAPTION
    _user32.SetWinEventHook.restype = wt.HANDLE

    WINEVENTPROC = ctypes.WINFUNCTYPE(None, wt.HANDLE, wt.DWORD, wt.HWND, wt.LONG, wt.LONG,
                                      wt.DWORD, wt.DWORD)

    # Callback ctypes tidak pernah dibebaskan. Event yang sudah antre di thread GUI
    # masih bisa dikirim sesudah UnhookWinEvent; kalau callback sudah dibebaskan,
    # proses crash (0xC0000409). Satu callback kecil per notch yang pernah dibuat.
    _KEEPALIVE: list = []

    def _frame_rect(hwnd) -> Rect:
        r = wt.RECT()
        if _dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_EXTENDED_FRAME_BOUNDS,
                                         ctypes.byref(r), ctypes.sizeof(r)) != 0:
            _user32.GetWindowRect(hwnd, ctypes.byref(r))
        return (r.left, r.top, r.right, r.bottom)

    def _cloaked(hwnd) -> bool:
        v = ctypes.c_int(0)
        _dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(v), ctypes.sizeof(v))
        return v.value != 0

    def _class_name(hwnd) -> str:
        buf = ctypes.create_unicode_buffer(256)
        _user32.GetClassNameW(hwnd, buf, 256)
        return buf.value

    def presentation_mode() -> bool:
        """Mode presentasi Windows (berlaku untuk semua monitor)."""
        state = ctypes.c_int(0)
        if _shell32.SHQueryUserNotificationState(ctypes.byref(state)) != 0:
            return False
        return state.value == QUNS_PRESENTATION

    class _MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT),
                    ("dwFlags", wt.DWORD)]

    def monitor_rect(hwnd) -> Rect:
        """Kotak monitor tempat jendela berada, dalam piksel fisik."""
        info = _MONITORINFO()
        info.cbSize = ctypes.sizeof(info)
        mon = _user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
        _user32.GetMonitorInfoW(mon, ctypes.byref(info))
        r = info.rcMonitor
        return (r.left, r.top, r.right, r.bottom)

    class WinAvoider:
        """Memanggil `on_mode(mode)` saat mode berubah. Harus dibuat di thread GUI."""

        def __init__(self, notch_hwnd: int, normal_rect: Callable[[], Rect],
                     on_mode: Callable[[str], None], schedule: Callable[[Callable], None]):
            self._notch = wt.HWND(notch_hwnd)
            self._normal_rect = normal_rect
            self._on_mode = on_mode
            self._schedule = schedule  # debounce: jalankan fungsi sekali, ±80 ms kemudian
            self.mode = NORMAL
            self._closed = False
            self._proc = WINEVENTPROC(self._on_event)
            _KEEPALIVE.append(self._proc)
            flags = WINEVENT_OUTOFCONTEXT | WINEVENT_SKIPOWNPROCESS
            self._hooks = [_user32.SetWinEventHook(ev, ev, None, self._proc, 0, 0, flags)
                           for ev in (EVENT_SYSTEM_FOREGROUND, EVENT_SYSTEM_MOVESIZEEND,
                                      EVENT_SYSTEM_MINIMIZEEND, EVENT_OBJECT_LOCATIONCHANGE)]
            if not all(self._hooks):
                log.warning("sebagian hook jendela gagal dipasang")
            self.check()

        def _on_event(self, _hook, event, hwnd, id_object, _child, _thread, _time):
            if self._closed:
                return
            if event == EVENT_OBJECT_LOCATIONCHANGE:
                if id_object != OBJID_WINDOW or hwnd != _user32.GetForegroundWindow():
                    return
            self._schedule(self.check)

        def check(self):
            if self._closed:
                return
            try:
                mode = self._decide()
            except Exception:
                log.exception("cek tabrakan gagal")
                mode = NORMAL
            if mode != self.mode:
                self.mode = mode
                self._on_mode(mode)

        def _decide(self) -> str:
            presenting = presentation_mode()
            hwnd = _user32.GetForegroundWindow()
            if not hwnd or not _user32.IsWindowVisible(hwnd) or _user32.IsIconic(hwnd):
                return decide(None, self._normal_rect(), same_monitor=True,
                              fullscreen=presenting, ignored=True)
            ignored = _cloaked(hwnd) or _class_name(hwnd) in IGNORED_CLASSES
            same = (_user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
                    == _user32.MonitorFromWindow(self._notch, MONITOR_DEFAULTTONEAREST))
            fg = _frame_rect(hwnd)
            # Layar penuh dihitung per monitor: video layar penuh di monitor 2
            # tidak menyembunyikan notch di monitor 1. Jendela yang dimaksimalkan
            # (IsZoomed) bukan layar penuh walaupun menutupi monitor tanpa taskbar.
            fullscreen = presenting or (same and not ignored and is_fullscreen(
                covers(fg, monitor_rect(self._notch)), bool(_user32.IsZoomed(hwnd)),
                _has_caption(hwnd)))
            return decide(fg, self._normal_rect(), same_monitor=same,
                          fullscreen=fullscreen, ignored=ignored)

        def close(self):
            self._closed = True
            for h in self._hooks:
                if h:
                    _user32.UnhookWinEvent(h)
            self._hooks = []

    def foreground_fullscreen(own_hwnd: int) -> bool:
        """Jendela aktif menutupi seluruh monitor tempat `own_hwnd` berada (dan bukan
        sekadar dimaksimalkan), atau Windows sedang dalam mode presentasi."""
        if presentation_mode():
            return True
        hwnd = _user32.GetForegroundWindow()
        if not hwnd or _cloaked(hwnd) or _class_name(hwnd) in IGNORED_CLASSES:
            return False
        if (_user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
                != _user32.MonitorFromWindow(own_hwnd, MONITOR_DEFAULTTONEAREST)):
            return False
        return is_fullscreen(covers(_frame_rect(hwnd), monitor_rect(own_hwnd)),
                             bool(_user32.IsZoomed(hwnd)), _has_caption(hwnd))

else:
    WinAvoider = None
    monitor_rect = None

    def foreground_fullscreen(own_hwnd: int) -> bool:
        return False
