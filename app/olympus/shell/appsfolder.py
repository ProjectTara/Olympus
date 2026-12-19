"""Daftar aplikasi Start lewat shell Windows (folder AppsFolder), tanpa PowerShell.

Sama dengan yang dibaca `Get-StartApps`: setiap item punya nama tampilan dan "parsing name".
Untuk aplikasi Store, parsing name = AppID (Keluarga!Id). PC kantor sering membatasi
PowerShell (Constrained Language Mode, AppLocker), sehingga Get-StartApps gagal dan ikon
serta pin aplikasi Store rusak. Jalur ini memakai COM shell biasa (tanpa admin).
"""
from __future__ import annotations

import logging
import sys
import uuid

log = logging.getLogger("olympus.shell.appsfolder")

FOLDERID_AppsFolder = "1e87508d-89c2-42f0-8a7e-645a0f50ca58"
IID_IShellItem = "43826d1e-e718-42ee-bc55-a1e261c37bfe"
IID_IEnumShellItems = "70629033-e363-4a28-a567-0db78006e6d7"
BHID_EnumItems = "94f60519-2850-4924-aa5a-d15e84868039"
SIGDN_NORMALDISPLAY = 0x00000000
SIGDN_PARENTRELATIVEPARSING = 0x80018001


def list_apps(limit: int = 5000) -> list[tuple[str, str]]:
    """[(nama, parsing name)] semua item di AppsFolder. Kosong di luar Windows."""
    if sys.platform != "win32":
        return []
    import ctypes
    from ctypes import wintypes as wt

    class GUID(ctypes.Structure):
        _fields_ = [("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD),
                    ("Data4", ctypes.c_ubyte * 8)]

    def guid(text: str) -> GUID:
        u = uuid.UUID(text)
        return GUID(u.time_low, u.time_mid, u.time_hi_version, (ctypes.c_ubyte * 8)(*u.bytes[8:]))

    HRESULT = ctypes.c_long
    PV = ctypes.c_void_p
    ole32, shell32 = ctypes.windll.ole32, ctypes.windll.shell32
    ole32.CoInitializeEx(None, 0x2)          # STA; tidak apa kalau thread sudah diinisialisasi
    known_item = ctypes.WINFUNCTYPE(HRESULT, ctypes.POINTER(GUID), wt.DWORD, wt.HANDLE,
                                    ctypes.POINTER(GUID), ctypes.POINTER(PV))(
        ("SHGetKnownFolderItem", shell32))
    task_free = ctypes.WINFUNCTYPE(None, PV)(("CoTaskMemFree", ole32))

    def method(obj, index, restype, *argtypes):
        vtbl = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(PV)))[0]
        return ctypes.WINFUNCTYPE(restype, PV, *argtypes)(vtbl[index])

    def release(obj):
        if obj:
            method(obj, 2, ctypes.c_ulong)(obj)

    def name_of(item, sigdn) -> str:
        p = ctypes.c_wchar_p()
        if method(item, 5, HRESULT, ctypes.c_uint32, ctypes.POINTER(ctypes.c_wchar_p))(
                item, sigdn, ctypes.byref(p)) < 0 or not p:
            return ""
        try:
            return p.value or ""
        finally:
            task_free(ctypes.cast(p, PV))

    folder = PV()
    fid, iid_item, iid_enum, bhid = (guid(FOLDERID_AppsFolder), guid(IID_IShellItem),
                                     guid(IID_IEnumShellItems), guid(BHID_EnumItems))
    hr = known_item(ctypes.byref(fid), 0, None, ctypes.byref(iid_item), ctypes.byref(folder))
    if hr < 0 or not folder:
        raise OSError(f"SHGetKnownFolderItem(AppsFolder) gagal: 0x{hr & 0xFFFFFFFF:08X}")
    enum = PV()
    try:
        hr = method(folder, 3, HRESULT, PV, ctypes.POINTER(GUID), ctypes.POINTER(GUID),
                    ctypes.POINTER(PV))(folder, None, ctypes.byref(bhid), ctypes.byref(iid_enum),
                                        ctypes.byref(enum))
        if hr < 0 or not enum:
            raise OSError(f"AppsFolder tidak bisa dibaca: 0x{hr & 0xFFFFFFFF:08X}")
        out: list[tuple[str, str]] = []
        nxt = method(enum, 3, HRESULT, ctypes.c_ulong, ctypes.POINTER(PV), ctypes.POINTER(ctypes.c_ulong))
        while len(out) < limit:
            item, fetched = PV(), ctypes.c_ulong()
            if nxt(enum, 1, ctypes.byref(item), ctypes.byref(fetched)) != 0 or not fetched.value:
                break
            try:
                out.append((name_of(item, SIGDN_NORMALDISPLAY),
                            name_of(item, SIGDN_PARENTRELATIVEPARSING)))
            finally:
                release(item)
        return out
    finally:
        release(enum)
        release(folder)
