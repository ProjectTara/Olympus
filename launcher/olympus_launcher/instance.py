"""Satu Olympus per sesi Windows (named mutex, bebas admin).

Tanpa ini, Olympus yang dibuka dua kali (autostart + klik shortcut) menjalankan dua
notch dan dua taskbar, dan proses kedua "memulihkan" taskbar asli milik proses pertama.
Mutex dilepas Windows otomatis saat proses berakhir, termasuk saat crash.
"""
from __future__ import annotations

import sys

APP_MUTEX = "Local\\Olympus-aplikasi"
_held: list = []
_names: set = set()


def _kernel32():
    import ctypes
    from ctypes import wintypes as wt
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    create = ctypes.WINFUNCTYPE(wt.HANDLE, ctypes.c_void_p, wt.BOOL, wt.LPCWSTR,
                                use_last_error=True)(("CreateMutexW", k))
    open_ = ctypes.WINFUNCTYPE(wt.HANDLE, wt.DWORD, wt.BOOL, wt.LPCWSTR,
                               use_last_error=True)(("OpenMutexW", k))
    close = ctypes.WINFUNCTYPE(wt.BOOL, wt.HANDLE)(("CloseHandle", k))
    return ctypes, create, open_, close


def claim(name: str = APP_MUTEX) -> bool:
    """True kalau proses ini yang pertama (mutex dipegang sampai proses berakhir)."""
    if sys.platform != "win32":
        return True
    if name in _names:                            # proses ini sudah memegangnya
        return True
    ctypes, create, _open, close = _kernel32()
    h = create(None, False, name)
    if h and ctypes.get_last_error() == 183:     # ERROR_ALREADY_EXISTS
        close(h)
        return False
    if h:
        _held.append(h)
        _names.add(name)
    return True


def running(name: str = APP_MUTEX) -> bool:
    """True kalau proses lain sedang memegang mutex ini."""
    if sys.platform != "win32":
        return False
    _ctypes, _create, open_, close = _kernel32()
    h = open_(0x00100000, False, name)            # SYNCHRONIZE
    if h:
        close(h)
        return True
    return False
