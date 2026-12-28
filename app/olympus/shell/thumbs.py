"""Thumbnail jendela langsung dari DWM (DwmRegisterThumbnail), tanpa tangkapan layar.

Jendela tujuan harus TIDAK berlapis (tanpa WA_TranslucentBackground), karena DWM
tidak menggambar thumbnail ke jendela berlapis.
"""
from __future__ import annotations

import logging

from . import winapi

log = logging.getLogger("olympus.shell.thumbs")

if winapi.IS_WINDOWS:
    import ctypes
    from ctypes import wintypes as wt

    class DWM_THUMBNAIL_PROPERTIES(ctypes.Structure):
        _fields_ = [("dwFlags", wt.DWORD), ("rcDestination", wt.RECT), ("rcSource", wt.RECT),
                    ("opacity", ctypes.c_ubyte), ("fVisible", wt.BOOL),
                    ("fSourceClientAreaOnly", wt.BOOL)]

    DWM_TNP_RECTDESTINATION, DWM_TNP_VISIBLE, DWM_TNP_SOURCECLIENTAREAONLY = 0x1, 0x8, 0x10
    DWM_TNP_RECTSOURCE = 0x2
    _dwm = ctypes.windll.dwmapi
    _Register = ctypes.WINFUNCTYPE(ctypes.c_long, wt.HWND, wt.HWND, ctypes.POINTER(wt.HANDLE))(
        ("DwmRegisterThumbnail", _dwm))
    _Unregister = ctypes.WINFUNCTYPE(ctypes.c_long, wt.HANDLE)(("DwmUnregisterThumbnail", _dwm))
    _Update = ctypes.WINFUNCTYPE(ctypes.c_long, wt.HANDLE, ctypes.c_void_p)(
        ("DwmUpdateThumbnailProperties", _dwm))
    _QuerySize = ctypes.WINFUNCTYPE(ctypes.c_long, wt.HANDLE, ctypes.POINTER(wt.SIZE))(
        ("DwmQueryThumbnailSourceSize", _dwm))


def fit(src_w: int, src_h: int, box: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    """Kotak (l, t, r, b) di dalam `box` dengan rasio sumber, di tengah."""
    l, t, r, b = box
    bw, bh = r - l, b - t
    if src_w <= 0 or src_h <= 0:
        return box
    scale = min(bw / src_w, bh / src_h)
    w, h = round(src_w * scale), round(src_h * scale)
    x, y = l + (bw - w) // 2, t + (bh - h) // 2
    return (x, y, x + w, y + h)


class Thumbnail:
    def __init__(self, dest_hwnd: int, src_hwnd: int):
        self.handle = None
        if not winapi.IS_WINDOWS:
            return
        h = wt.HANDLE()
        if _Register(dest_hwnd, src_hwnd, ctypes.byref(h)) == 0:
            self.handle = h

    def show(self, box_physical: tuple[int, int, int, int]):
        if self.handle is None:
            return
        size = wt.SIZE()
        _QuerySize(self.handle, ctypes.byref(size))
        l, t, r, b = fit(size.cx, size.cy, box_physical)
        p = DWM_THUMBNAIL_PROPERTIES()
        p.dwFlags = DWM_TNP_RECTDESTINATION | DWM_TNP_VISIBLE | DWM_TNP_SOURCECLIENTAREAONLY
        p.rcDestination = wt.RECT(l, t, r, b)
        p.fVisible = True
        p.fSourceClientAreaOnly = False
        _Update(self.handle, ctypes.addressof(p))

    def source_size(self) -> tuple[int, int]:
        if self.handle is None:
            return (0, 0)
        size = wt.SIZE()
        _QuerySize(self.handle, ctypes.byref(size))
        return (size.cx, size.cy)

    def place(self, dest: tuple[int, int, int, int], source: tuple[int, int, int, int]):
        """Bagian `source` gambar jendela (piksel sumber) digambar memenuhi `dest`
        (piksel fisik di jendela tujuan), tanpa menjaga rasio (untuk animasi Genie)."""
        if self.handle is None:
            return
        p = DWM_THUMBNAIL_PROPERTIES()
        p.dwFlags = (DWM_TNP_RECTDESTINATION | DWM_TNP_RECTSOURCE | DWM_TNP_VISIBLE
                     | DWM_TNP_SOURCECLIENTAREAONLY)
        p.rcDestination = wt.RECT(*dest)
        p.rcSource = wt.RECT(*source)
        p.fVisible = True
        p.fSourceClientAreaOnly = False
        _Update(self.handle, ctypes.addressof(p))

    def close(self):
        if self.handle is not None:
            _Unregister(self.handle)
            self.handle = None
