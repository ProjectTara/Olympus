"""Kaca buram (acrylic) di belakang jendela tembus pandang: pulau taskbar dan Menu Mulai.

Memakai SetWindowCompositionAttribute (WCA_ACCENT_POLICY, ACCENT_ENABLE_ACRYLICBLURBEHIND),
cara yang juga dipakai banyak taskbar pihak ketiga; tidak butuh admin. Buram hanya muncul di
dalam mask jendela, jadi pemanggil memakai mask bersudut bulat selama kaca buram nyala.
Kalau Windows menolak (versi lama, kebijakan grafis), hasilnya False dan jendela tetap solid.
"""
from __future__ import annotations

import logging
import sys

from PySide6.QtGui import QColor

log = logging.getLogger("olympus.ui.backdrop")

ACCENT_DISABLED = 0
ACCENT_ENABLE_ACRYLICBLURBEHIND = 4
WCA_ACCENT_POLICY = 19

# Warna latar yang dicat di atas kaca: lebih tembus dari latar solid (theme.BG).
GLASS_BG = QColor(24, 26, 40, 120)
TINT = QColor(18, 20, 30, 80)          # warna kaca dari Windows sendiri (ABGR di bawah)


def tint_abgr(c: QColor) -> int:
    return (c.alpha() << 24) | (c.blue() << 16) | (c.green() << 8) | c.red()


def set_acrylic(hwnd: int, on: bool, tint: QColor = TINT) -> bool:
    if sys.platform != "win32" or not hwnd:
        return False
    import ctypes
    from ctypes import wintypes as wt

    class ACCENTPOLICY(ctypes.Structure):
        _fields_ = [("AccentState", ctypes.c_int), ("AccentFlags", ctypes.c_int),
                    ("GradientColor", ctypes.c_uint), ("AnimationId", ctypes.c_int)]

    class WINCOMPATTRDATA(ctypes.Structure):
        _fields_ = [("Attribute", ctypes.c_int), ("Data", ctypes.c_void_p), ("SizeOfData", ctypes.c_size_t)]

    try:
        fn = ctypes.windll.user32.SetWindowCompositionAttribute
    except AttributeError:
        return False
    fn.restype = wt.BOOL
    fn.argtypes = [wt.HWND, ctypes.POINTER(WINCOMPATTRDATA)]
    policy = ACCENTPOLICY(ACCENT_ENABLE_ACRYLICBLURBEHIND if on else ACCENT_DISABLED, 0,
                          tint_abgr(tint) if on else 0, 0)
    data = WINCOMPATTRDATA(WCA_ACCENT_POLICY, ctypes.cast(ctypes.pointer(policy), ctypes.c_void_p),
                           ctypes.sizeof(policy))
    ok = bool(fn(hwnd, ctypes.byref(data)))
    if not ok:
        log.warning("kaca buram ditolak Windows (hwnd %s)", hwnd)
    return ok


def dark_titlebar(hwnd: int) -> bool:
    """Bilah judul gelap (Windows 10 20H1+/11) untuk jendela biasa seperti Pengaturan."""
    if sys.platform != "win32" or not hwnd:
        return False
    import ctypes
    from ctypes import wintypes as wt
    DWMWA_USE_IMMERSIVE_DARK_MODE = 20
    try:
        fn = ctypes.windll.dwmapi.DwmSetWindowAttribute
        fn.restype = ctypes.c_long
        fn.argtypes = [wt.HWND, wt.DWORD, ctypes.c_void_p, wt.DWORD]
        on = ctypes.c_int(1)
        return fn(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(on), ctypes.sizeof(on)) == 0
    except (OSError, AttributeError):
        return False
