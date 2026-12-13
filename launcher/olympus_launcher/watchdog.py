"""Pemulihan darurat: memunculkan lagi taskbar asli Windows.

Dipanggil peluncur setiap kali aplikasi berhenti, termasuk saat crash,
supaya pengguna tidak pernah tertinggal tanpa taskbar.
"""
from __future__ import annotations

import sys

SW_SHOW = 5


def restore_taskbar() -> int:
    """Tampilkan semua taskbar Explorer. Kembalikan jumlah jendela yang ditampilkan."""
    if sys.platform != "win32":
        return 0
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    shown = 0
    hwnd = user32.FindWindowW("Shell_TrayWnd", None)
    if hwnd:
        user32.ShowWindow(hwnd, SW_SHOW)
        shown += 1

    found = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(h, _lparam):
        buf = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(h, buf, 64)
        if buf.value == "Shell_SecondaryTrayWnd":
            found.append(h)
        return True

    user32.EnumWindows(WNDENUMPROC(_cb), 0)
    for h in found:
        user32.ShowWindow(h, SW_SHOW)
        shown += 1
    return shown
