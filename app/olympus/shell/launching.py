"""Membuka pin/aplikasi dari pulau taskbar (dipanggil di thread latar).

Aplikasi Store (MSIX) dipasang di `C:\\Program Files\\WindowsApps\\<Nama>_<Versi>_..._<Penerbit>\\`
dan foldernya berganti setiap update, jadi path exe yang tersimpan di pin cepat basi
(laporan 18 Des 2026: pin Claude gagal dibuka setelah Claude update). Path seperti itu
dibuka lewat `shell:AppsFolder\\<AppID>` dari daftar aplikasi Windows (Get-StartApps):
selalu versi yang sedang terpasang.
"""
from __future__ import annotations

import threading
import time

from . import apps
from .model import display_name, package_family

STORE_IDS_TTL_S = 600.0


class LaunchError(Exception):
    """Aplikasi tidak bisa dibuka; pesannya untuk pengguna."""


_cache_lock = threading.Lock()
_cache: tuple[float, list[str]] | None = None


def store_app_ids() -> list[str]:
    """AppID aplikasi Store (Get-StartApps), disimpan 10 menit."""
    global _cache
    with _cache_lock:
        if _cache is not None and time.monotonic() - _cache[0] < STORE_IDS_TTL_S:
            return _cache[1]
    ids = [it.launch.split("\\", 1)[1] for it in apps.store_apps()
           if it.launch.lower().startswith("shell:appsfolder\\")]
    with _cache_lock:
        _cache = (time.monotonic(), ids)
    return ids


def aumid_for(path: str, app_ids: list[str]) -> str | None:
    """AppID untuk exe di WindowsApps: keluarga paket sama; kalau paketnya berisi beberapa
    aplikasi, pilih yang id-nya sama dengan nama exe."""
    fam = package_family(path)
    if not fam:
        return None
    prefix = fam.lower() + "!"
    found = [a for a in app_ids if a.lower().startswith(prefix)]
    if not found:
        return None
    stem = display_name(path).lower()
    return next((a for a in found if a.split("!", 1)[1].lower() == stem), sorted(found)[0])


def resolve(path: str, ids=None) -> str:
    """Path yang benar-benar dibuka. Exe aplikasi Store diganti shell:AppsFolder\\<AppID>."""
    if not package_family(path):
        return path
    aumid = aumid_for(path, (ids or store_app_ids)())
    if aumid is None:
        raise LaunchError("aplikasinya tidak ditemukan (mungkin sudah dihapus)")
    return f"shell:AppsFolder\\{aumid}"


def open_app(path: str, launch, ids=None) -> str:
    """Buka `path` dengan `launch` (winapi.launch). Kembali: path yang dipakai."""
    target = resolve(path, ids)
    launch(target)
    return target


def failure_text(name: str, err: Exception) -> str:
    if isinstance(err, LaunchError):
        why = str(err)
    elif isinstance(err, FileNotFoundError):
        why = "file atau foldernya tidak ditemukan (mungkin sudah dihapus atau dipindah)"
    elif isinstance(err, PermissionError):
        why = "akses ditolak Windows"
    elif isinstance(err, OSError) and err.strerror:
        why = err.strerror
    else:
        why = str(err) or type(err).__name__
    return f"{name} tidak bisa dibuka: {why}. Klik kanan ikonnya > Lepas sematan kalau tidak dipakai lagi."
