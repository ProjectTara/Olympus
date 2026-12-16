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
    """BGRA 32-bit (atas ke bawah) -> QImage.

    Windows mengembalikan alfa premultiplied untuk sebagian besar ikon, tetapi ikon PNG
    tertentu (mis. sebagian aplikasi Store) memakai alfa lurus. Kalau ada kanal warna yang
    lebih besar dari alfanya, data itu pasti bukan premultiplied; membacanya sebagai
    premultiplied menghasilkan bintik-bintik terang. Tanpa alfa sama sekali = buram."""
    alpha = data[3::4]
    if not any(alpha):
        fmt = QImage.Format_RGB32
    elif any(max(b, g, r) > a for b, g, r, a in zip(data[0::4], data[1::4], data[2::4], alpha)):
        fmt = QImage.Format_ARGB32
    else:
        fmt = QImage.Format_ARGB32_Premultiplied
    return QImage(data, w, h, w * 4, fmt).copy()


def is_dark_glyph(img: QImage) -> bool:
    """Ikon gelap di atas latar transparan (mis. logo hitam aplikasi Store) hampir tidak
    terlihat di panel gelap Olympus."""
    im = img.convertToFormat(QImage.Format_ARGB32)
    data = bytes(im.constBits())[: im.width() * im.height() * 4]
    lum_sum, n, transparent = 0, 0, 0
    for i in range(0, len(data), 4):
        a = data[i + 3]
        if a < 32:
            transparent += 1
            continue
        if a >= 96:
            b, g, r = data[i], data[i + 1], data[i + 2]
            lum_sum += 0.299 * r + 0.587 * g + 0.114 * b
            n += 1
    total = len(data) // 4 or 1
    return n > 0 and lum_sum / n < 60 and transparent / total > 0.25


def with_plate(img: QImage) -> QImage:
    """Taruh ikon di atas pelat terang membulat (seperti ubin Start Windows)."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QPainter
    w, h = img.width(), img.height()
    out = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(236, 238, 248))
    p.drawRoundedRect(QRectF(0, 0, w, h), w * 0.22, h * 0.22)
    m = round(w * 0.14)
    p.drawImage(QRectF(m, m, w - 2 * m, h - 2 * m), img)
    p.end()
    return out


def icon_image(parsing_name: str, size: int = 96) -> QImage | None:
    """Ikon tajam (ukuran besar, untuk layar HiDPI) dari shell, dengan pelat bila gelap."""
    img = shell_image(parsing_name, size)
    if img is None or img.isNull():
        return None
    return with_plate(img) if is_dark_glyph(img) else img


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


def _hbitmap_image(a, hbm) -> QImage | None:
    """HBITMAP 32-bit -> QImage (tanpa menghapus hbm)."""
    ctypes = a["ctypes"]
    bm = a["BITMAP"]()
    a["get_object"](hbm, ctypes.sizeof(bm), ctypes.byref(bm))
    w, h = bm.bmWidth, abs(bm.bmHeight)
    if w <= 0 or h <= 0:
        return None
    bi = a["BITMAPINFOHEADER"](ctypes.sizeof(a["BITMAPINFOHEADER"]), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    buf = ctypes.create_string_buffer(w * h * 4)
    dc = a["get_dc"](None)
    try:
        lines = a["get_dibits"](dc, hbm, 0, h, buf, ctypes.byref(bi), 0)
    finally:
        a["release_dc"](None, dc)
    return hbitmap_bytes_to_image(buf.raw, w, h) if lines == h else None


def file_icons(path: str, size: int = 96, limit: int = 300) -> list[QImage]:
    """Semua ikon di dalam .exe/.dll/.icl (mis. imageres.dll), ukuran `size` px."""
    if sys.platform != "win32" or not path:
        return []
    try:
        a = _load()
        ctypes, wt = a["ctypes"], a["wt"]
        user32, shell32 = ctypes.windll.user32, ctypes.windll.shell32

        class ICONINFO(ctypes.Structure):
            _fields_ = [("fIcon", wt.BOOL), ("xHotspot", wt.DWORD), ("yHotspot", wt.DWORD),
                        ("hbmMask", wt.HBITMAP), ("hbmColor", wt.HBITMAP)]

        count_fn = ctypes.WINFUNCTYPE(wt.UINT, wt.LPCWSTR, ctypes.c_int, ctypes.c_void_p,
                                      ctypes.c_void_p, wt.UINT)(("ExtractIconExW", shell32))
        extract = ctypes.WINFUNCTYPE(wt.UINT, wt.LPCWSTR, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                     ctypes.POINTER(wt.HICON), ctypes.POINTER(wt.UINT), wt.UINT,
                                     wt.UINT)(("PrivateExtractIconsW", user32))
        info_fn = ctypes.WINFUNCTYPE(wt.BOOL, wt.HICON, ctypes.POINTER(ICONINFO))(("GetIconInfo", user32))
        destroy = ctypes.WINFUNCTYPE(wt.BOOL, wt.HICON)(("DestroyIcon", user32))
        n = min(int(count_fn(path, -1, None, None, 0)), limit)
        out: list[QImage] = []
        for i in range(n):
            hicon, ident = wt.HICON(), wt.UINT()
            if extract(path, i, size, size, ctypes.byref(hicon), ctypes.byref(ident), 1, 0) != 1 \
                    or not hicon:
                continue
            try:
                ii = ICONINFO()
                if not info_fn(hicon, ctypes.byref(ii)):
                    continue
                try:
                    img = _hbitmap_image(a, ii.hbmColor) if ii.hbmColor else None
                finally:
                    for hbm in (ii.hbmColor, ii.hbmMask):
                        if hbm:
                            a["delete"](hbm)
                if img is not None and not img.isNull():
                    out.append(img)
            finally:
                destroy(hicon)
        return out
    except Exception:
        log.exception("ikon dari file gagal dibaca: %s", path)
        return []
