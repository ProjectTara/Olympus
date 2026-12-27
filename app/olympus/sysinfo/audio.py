"""Volume speaker utama lewat Core Audio (IAudioEndpointVolume), tanpa paket tambahan.

COM dipanggil lewat ctypes seperti appsfolder.py. Setiap panggilan membuka perangkat bawaan
sekarang (jadi ikut kalau speaker diganti) dan melepasnya lagi; cepat (< 1 ms).
Di luar Windows atau kalau tidak ada perangkat suara, hasilnya None / False.
"""
from __future__ import annotations

import functools
import logging
import sys
import threading
import uuid
from dataclasses import dataclass

log = logging.getLogger("olympus.sysinfo.audio")

CLSID_MMDeviceEnumerator = "bcde0395-e52f-467c-8e3d-c4579291692e"
IID_IMMDeviceEnumerator = "a95664d2-9614-4f35-a746-de8db63617e6"
IID_IAudioEndpointVolume = "5cdf2c82-841e-4546-9722-0cf74078229a"
PKEY_Device_FriendlyName = ("a45c254e-df1c-4efd-8020-67d146a850e0", 14)
E_RENDER, E_MULTIMEDIA, CLSCTX_ALL, STGM_READ, VT_LPWSTR = 0, 1, 23, 0, 31


@dataclass
class Volume:
    level: float          # 0..1
    muted: bool
    device: str


def clamp(level: float) -> float:
    return max(0.0, min(1.0, float(level)))


_thread = threading.local()


@functools.cache
def _com():
    """Pembungkus COM kecil (dibuat sekali); None di luar Windows."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes as wt

    class GUID(ctypes.Structure):
        _fields_ = [("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD),
                    ("Data4", ctypes.c_ubyte * 8)]

    class PROPERTYKEY(ctypes.Structure):
        _fields_ = [("fmtid", GUID), ("pid", wt.DWORD)]

    class PROPVARIANT(ctypes.Structure):
        _fields_ = [("vt", wt.WORD), ("r1", wt.WORD), ("r2", wt.WORD), ("r3", wt.WORD),
                    ("pwszVal", ctypes.c_wchar_p), ("pad", ctypes.c_void_p)]

    def guid(text):
        u = uuid.UUID(text)
        return GUID(u.time_low, u.time_mid, u.time_hi_version, (ctypes.c_ubyte * 8)(*u.bytes[8:]))

    HR, PV = ctypes.c_long, ctypes.c_void_p
    ole32 = ctypes.windll.ole32
    create = ctypes.WINFUNCTYPE(HR, ctypes.POINTER(GUID), PV, wt.DWORD, ctypes.POINTER(GUID),
                                ctypes.POINTER(PV))(("CoCreateInstance", ole32))
    clear = ctypes.WINFUNCTYPE(HR, ctypes.POINTER(PROPVARIANT))(("PropVariantClear", ole32))

    def method(obj, index, restype, *argtypes):
        vtbl = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(PV)))[0]
        return ctypes.WINFUNCTYPE(restype, PV, *argtypes)(vtbl[index])

    def release(obj):
        if obj:
            method(obj, 2, ctypes.c_ulong)(obj)

    class Session:
        """Satu kali buka perangkat bawaan: endpoint volume + nama."""

        def __enter__(self):
            if not getattr(_thread, "com", False):    # sekali per thread (GUI: sudah STA)
                ole32.CoInitializeEx(None, 0x2)
                _thread.com = True
            self.enum = self.dev = self.vol = None
            e = PV()
            if create(ctypes.byref(guid(CLSID_MMDeviceEnumerator)), None, CLSCTX_ALL,
                      ctypes.byref(guid(IID_IMMDeviceEnumerator)), ctypes.byref(e)) < 0:
                return self
            self.enum = e
            d = PV()
            if method(e, 4, HR, ctypes.c_int, ctypes.c_int, ctypes.POINTER(PV))(
                    e, E_RENDER, E_MULTIMEDIA, ctypes.byref(d)) < 0:
                return self
            self.dev = d
            v = PV()
            if method(d, 3, HR, ctypes.POINTER(GUID), wt.DWORD, PV, ctypes.POINTER(PV))(
                    d, ctypes.byref(guid(IID_IAudioEndpointVolume)), CLSCTX_ALL, None,
                    ctypes.byref(v)) >= 0:
                self.vol = v
            return self

        def __exit__(self, *_):
            for o in (self.vol, self.dev, self.enum):
                release(o)

        def level(self) -> float | None:
            f = ctypes.c_float()
            if self.vol and method(self.vol, 9, HR, ctypes.POINTER(ctypes.c_float))(
                    self.vol, ctypes.byref(f)) >= 0:
                return f.value
            return None

        def muted(self) -> bool:
            b = wt.BOOL()
            return bool(self.vol and method(self.vol, 15, HR, ctypes.POINTER(wt.BOOL))(
                self.vol, ctypes.byref(b)) >= 0 and b.value)

        def set_level(self, x: float) -> bool:
            return bool(self.vol) and method(self.vol, 7, HR, ctypes.c_float, PV)(
                self.vol, ctypes.c_float(x), None) >= 0

        def set_muted(self, on: bool) -> bool:
            return bool(self.vol) and method(self.vol, 14, HR, wt.BOOL, PV)(
                self.vol, bool(on), None) >= 0

        def name(self) -> str:
            store = PV()
            if not self.dev or method(self.dev, 4, HR, wt.DWORD, ctypes.POINTER(PV))(
                    self.dev, STGM_READ, ctypes.byref(store)) < 0:
                return ""
            try:
                key = PROPERTYKEY(guid(PKEY_Device_FriendlyName[0]), PKEY_Device_FriendlyName[1])
                pv = PROPVARIANT()
                if method(store, 5, HR, ctypes.POINTER(PROPERTYKEY), ctypes.POINTER(PROPVARIANT))(
                        store, ctypes.byref(key), ctypes.byref(pv)) < 0:
                    return ""
                text = pv.pwszVal if pv.vt == VT_LPWSTR and pv.pwszVal else ""
                clear(ctypes.byref(pv))
                return text
            finally:
                release(store)

    return Session


def get_volume() -> Volume | None:
    Session = _com()
    if Session is None:
        return None
    try:
        with Session() as s:
            level = s.level()
            if level is None:
                return None
            return Volume(level, s.muted(), s.name())
    except OSError as e:
        log.warning("membaca volume gagal: %s", e)
        return None


def set_volume(level: float) -> bool:
    Session = _com()
    if Session is None:
        return False
    try:
        with Session() as s:
            ok = s.set_level(clamp(level))
            if ok and level > 0 and s.muted():
                s.set_muted(False)            # menggeser volume membatalkan bisu, seperti Windows
            return ok
    except OSError as e:
        log.warning("mengatur volume gagal: %s", e)
        return False


def set_muted(on: bool) -> bool:
    Session = _com()
    if Session is None:
        return False
    try:
        with Session() as s:
            return s.set_muted(on)
    except OSError as e:
        log.warning("mengatur bisu gagal: %s", e)
        return False
