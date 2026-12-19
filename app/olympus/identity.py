"""Identitas aplikasi Olympus di Windows (AppUserModelID).

Tanpa ini Windows mengenali Olympus sebagai pythonw.exe, jadi notifikasi berjudul "Python".
Dua langkah, keduanya milik pengguna (tanpa admin):
1. `set_process_id()` - proses ini memakai AppUserModelID "ProjectTara.Olympus". Dipanggil
   sebelum jendela pertama dibuat.
2. `register()` - nama dan ikon untuk ID itu ditulis di
   HKCU\\Software\\Classes\\AppUserModelId\\ProjectTara.Olympus (DisplayName, IconUri).
   Windows membaca nama dan ikon notifikasi dari sini.
Uninstaller (Setup dan pasang.ps1 -Hapus) menghapus kunci itu lagi.
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

log = logging.getLogger("olympus.identity")

AUMID = "ProjectTara.Olympus"
DISPLAY_NAME = "Olympus"
REG_KEY = rf"Software\Classes\AppUserModelId\{AUMID}"
ICON_NAME = "olympus-notifikasi.png"


def wanted_values(icon: Path) -> dict[str, str]:
    return {"DisplayName": DISPLAY_NAME, "IconUri": str(icon)}


def set_process_id() -> bool:
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes as wt
    try:
        fn = ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID
        fn.restype = ctypes.c_long          # HRESULT
        fn.argtypes = [wt.LPCWSTR]
        hr = fn(AUMID)
    except (OSError, AttributeError) as e:
        log.warning("AppUserModelID tidak bisa dipasang: %s", e)
        return False
    if hr != 0:
        log.warning("AppUserModelID ditolak Windows (HRESULT 0x%08x)", hr & 0xFFFFFFFF)
        return False
    return True


def write_icon(path: Path, size: int = 256) -> bool:
    """Logo Olympus sebagai PNG (IconUri). Butuh QGuiApplication yang sudah dibuat."""
    from .ui.logo import logo_image
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.png")
    if not logo_image(size).save(str(tmp), "PNG"):
        return False
    tmp.replace(path)
    return True


def _read_values() -> dict[str, str]:
    import winreg
    out = {}
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_KEY) as k:
            for name in ("DisplayName", "IconUri"):
                try:
                    out[name] = winreg.QueryValueEx(k, name)[0]
                except FileNotFoundError:
                    pass
    except OSError:
        pass
    return out


def register(state_dir: Path) -> bool:
    """Tulis nama + ikon untuk AUMID. Ditulis ulang hanya kalau berbeda. Gagal (kebijakan
    kantor menolak registry) tidak fatal: notifikasi tetap muncul, hanya judulnya "Python"."""
    if sys.platform != "win32":
        return False
    import winreg
    icon = Path(state_dir) / ICON_NAME
    try:
        if not icon.exists():
            write_icon(icon)
        want = wanted_values(icon)
        if _read_values() == want:
            return True
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG_KEY) as k:
            for name, value in want.items():
                winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)
    except OSError as e:
        log.warning("identitas notifikasi tidak bisa didaftarkan: %s", e)
        return False
    log.info("identitas notifikasi didaftarkan: %s (%s)", AUMID, DISPLAY_NAME)
    return True
