"""Ikon dari shell Windows untuk item yang bukan file biasa, mis. aplikasi Store
("shell:AppsFolder\\<AppUserModelID>"), yang tidak bisa dibaca QFileIconProvider.

Memakai IShellItemImageFactory (shell32, tanpa admin) lewat ctypes:
  SHCreateItemFromParsingName -> GetImage(ukuran, SIIGBF_ICONONLY) -> HBITMAP -> QImage.
Di luar Windows, atau kalau gagal, mengembalikan None (pemanggil memakai ikon huruf).
"""
from __future__ import annotations

import logging
import sys
import uuid

from PySide6.QtGui import QImage

log = logging.getLogger("olympus.shell.icon")

SIIGBF_BIGGERSIZEOK, SIIGBF_ICONONLY = 0x1, 0x4
IID_IShellItemImageFactory = "bcc18b79-ba16-442f-80c4-8a59c30c463b"

_api = None


def _load():
    global _api
    if _api is not None:
        return _api
    import ctypes
    from ctypes import wintypes as wt

    class GUID(ctypes.Structure):
        _fields_ = [("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD),
                    ("Data4", ctypes.c_ubyte * 8)]

    class SIZE(ctypes.Structure):
        _fields_ = [("cx", ctypes.c_long), ("cy", ctypes.c_long)]

    class BITMAP(ctypes.Structure):
        _fields_ = [("bmType", ctypes.c_long), ("bmWidth", ctypes.c_long),
                    ("bmHeight", ctypes.c_long), ("bmWidthBytes", ctypes.c_long),
                    ("bmPlanes", wt.WORD), ("bmBitsPixel", wt.WORD), ("bmBits", ctypes.c_void_p)]

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wt.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
                    ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                    ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", ctypes.c_long),
                    ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", wt.DWORD),
                    ("biClrImportant", wt.DWORD)]

    def fn(dll, name, restype, *argtypes):
        return ctypes.WINFUNCTYPE(restype, *argtypes)((name, dll))

    shell32, user32, gdi32 = ctypes.windll.shell32, ctypes.windll.user32, ctypes.windll.gdi32
    u = uuid.UUID(IID_IShellItemImageFactory)
    iid = GUID(u.time_low, u.time_mid, u.time_hi_version, (ctypes.c_ubyte * 8)(*u.bytes[8:]))
    _api = dict(
        ctypes=ctypes, wt=wt, SIZE=SIZE, BITMAP=BITMAP, BITMAPINFOHEADER=BITMAPINFOHEADER, iid=iid,
        create=fn(shell32, "SHCreateItemFromParsingName", ctypes.c_long, wt.LPCWSTR,
                  ctypes.c_void_p, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)),
        get_object=fn(gdi32, "GetObjectW", ctypes.c_int, wt.HANDLE, ctypes.c_int, ctypes.c_void_p),
        get_dibits=fn(gdi32, "GetDIBits", ctypes.c_int, wt.HDC, wt.HBITMAP, wt.UINT, wt.UINT,
                      ctypes.c_void_p, ctypes.c_void_p, wt.UINT),
        delete=fn(gdi32, "DeleteObject", wt.BOOL, wt.HANDLE),
        get_dc=fn(user32, "GetDC", wt.HDC, wt.HWND),
        release_dc=fn(user32, "ReleaseDC", ctypes.c_int, wt.HWND, wt.HDC),
    )
    return _api


def hbitmap_bytes_to_image(data: bytes, w: int, h: int) -> QImage:
    """BGRA 32-bit (atas ke bawah) -> QImage. Bitmap tanpa alfa (semua 0) dianggap buram."""
    has_alpha = any(data[3::4])
    fmt = QImage.Format_ARGB32_Premultiplied if has_alpha else QImage.Format_RGB32
    return QImage(data, w, h, w * 4, fmt).copy()


def shell_image(parsing_name: str, size: int = 48) -> QImage | None:
    if sys.platform != "win32" or not parsing_name:
        return None
    try:
        a = _load()
        ctypes, wt = a["ctypes"], a["wt"]
        ptr = ctypes.c_void_p()
        if a["create"](parsing_name, None, ctypes.byref(a["iid"]), ctypes.byref(ptr)) < 0 or not ptr:
            return None
        vtbl = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtbl[2])
        get_image = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, a["SIZE"], ctypes.c_int,
                                       ctypes.POINTER(wt.HBITMAP))(vtbl[3])
        hbm = wt.HBITMAP()
        try:
            hr = get_image(ptr, a["SIZE"](size, size), SIIGBF_ICONONLY | SIIGBF_BIGGERSIZEOK,
                           ctypes.byref(hbm))
        finally:
            release(ptr)
        if hr < 0 or not hbm:
            return None
        try:
            bm = a["BITMAP"]()
            a["get_object"](hbm, ctypes.sizeof(bm), ctypes.byref(bm))
            w, h = bm.bmWidth, abs(bm.bmHeight)
            if w <= 0 or h <= 0:
                return None
            bi = a["BITMAPINFOHEADER"](ctypes.sizeof(a["BITMAPINFOHEADER"]), w, -h, 1, 32, 0,
                                       0, 0, 0, 0, 0)
            buf = ctypes.create_string_buffer(w * h * 4)
            dc = a["get_dc"](None)
            try:
                lines = a["get_dibits"](dc, hbm, 0, h, buf, ctypes.byref(bi), 0)
            finally:
                a["release_dc"](None, dc)
            if lines != h:
                return None
            return hbitmap_bytes_to_image(buf.raw, w, h)
        finally:
            a["delete"](hbm)
    except Exception:
        log.exception("ikon shell gagal: %s", parsing_name)
        return None
