"""Daftar aplikasi untuk Menu Mulai Olympus.

Sumber (tanpa admin):
  1. Pintasan .lnk di folder Start Menu pengguna dan semua pengguna.
  2. `Get-StartApps` (PowerShell) untuk aplikasi Store/UWP, yang tidak punya .lnk.
     Dijalankan di thread latar; kalau PowerShell diblokir, sumber 1 tetap dipakai.

Fungsi parse/filter/cari murni dan dites di semua OS.
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from .. import syspaths

log = logging.getLogger("olympus.shell.apps")

_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
SKIP_WORDS = ("uninstall", "hapus instalasi", "readme", "help", "documentation", "website",
              "release notes", "license", "lisensi", "manual")


@dataclass(frozen=True)
class AppItem:
    name: str
    launch: str           # path .lnk/.exe, atau "shell:AppsFolder\\<AppID>"
    icon: str = ""        # path untuk ikon (kosong = ikon huruf)

    @property
    def key(self) -> str:
        return self.name.casefold()


def start_menu_dirs() -> list[Path]:
    out = []
    for env, sub in (("APPDATA", "Microsoft/Windows/Start Menu/Programs"),
                     ("PROGRAMDATA", "Microsoft/Windows/Start Menu/Programs")):
        base = os.environ.get(env)
        if base:
            out.append(Path(base) / sub)
    return out


def skip_name(name: str) -> bool:
    low = name.casefold()
    return any(w in low for w in SKIP_WORDS)


# Alat admin (Component Services, Event Viewer, ...) digabung jadi satu entri, seperti
# folder "Windows Tools" di Start Windows 11, supaya daftar tidak penuh alat teknis.
TOOLS_DIRS = {"administrative tools", "windows tools", "alat windows", "alat administratif"}
WINDOWS_TOOLS = AppItem("Alat Windows", "shell:::{D20EA4E1-3957-11d2-A40B-0C5020524153}",
                        "shell:::{D20EA4E1-3957-11d2-A40B-0C5020524153}")


def scan_shortcuts(dirs: list[Path]) -> list[AppItem]:
    items: dict[str, AppItem] = {}
    tools = False
    for d in dirs:
        if not d.is_dir():
            continue
        for lnk in d.rglob("*.lnk"):
            name = lnk.stem
            if skip_name(name):
                continue
            if any(part.casefold() in TOOLS_DIRS for part in lnk.relative_to(d).parts[:-1]):
                tools = True
                continue
            items.setdefault(name.casefold(), AppItem(name, str(lnk), str(lnk)))
    if tools:
        items.setdefault(WINDOWS_TOOLS.name.casefold(), WINDOWS_TOOLS)
    return list(items.values())


def parse_start_apps(text: str) -> list[AppItem]:
    """Keluaran `Get-StartApps | ConvertTo-Json`: objek tunggal atau daftar {Name, AppID}."""
    try:
        data = json.loads(text)
    except ValueError:
        return []
    if isinstance(data, dict):
        data = [data]
    out = []
    for row in data if isinstance(data, list) else []:
        if not isinstance(row, dict):
            continue
        name, app_id = str(row.get("Name") or ""), str(row.get("AppID") or "")
        # Hanya aplikasi Store (AUMID berisi "!"); aplikasi desktop sudah dari .lnk.
        if name and "!" in app_id and not skip_name(name):
            out.append(AppItem(name, f"shell:AppsFolder\\{app_id}"))
    return out


def store_items(pairs) -> list[AppItem]:
    """[(nama, AppID)] -> aplikasi Store (AppID berisi "!"); desktop sudah dari .lnk."""
    out = []
    for name, app_id in pairs:
        name, app_id = str(name or ""), str(app_id or "")
        if name and "!" in app_id and not skip_name(name):
            out.append(AppItem(name, f"shell:AppsFolder\\{app_id}"))
    return out


_source_logged = False


def store_apps(timeout: float = 15, shell_list=None) -> list[AppItem]:
    """Aplikasi Store. Utama: shell Windows (AppsFolder, tanpa PowerShell). Cadangan:
    Get-StartApps (PowerShell), kalau jalur shell gagal atau kosong."""
    global _source_logged
    if sys.platform != "win32" and shell_list is None:
        return []
    try:
        from . import appsfolder
        items = store_items((shell_list or appsfolder.list_apps)())
        if items:
            if not _source_logged:
                _source_logged = True
                log.info("%d aplikasi Store dibaca lewat shell (AppsFolder)", len(items))
            return items
        log.info("AppsFolder tidak berisi aplikasi Store; mencoba Get-StartApps")
    except Exception:
        log.exception("AppsFolder gagal dibaca; mencoba Get-StartApps")
    if sys.platform != "win32":
        return []
    return _store_apps_powershell(timeout)


def _store_apps_powershell(timeout: float) -> list[AppItem]:
    try:
        r = subprocess.run(
            [syspaths.powershell(), "-NoProfile", "-NonInteractive", "-Command",
             "Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress"],
            capture_output=True, text=True, timeout=timeout, creationflags=_NO_WINDOW,
            encoding="utf-8", errors="replace")
    except (OSError, subprocess.TimeoutExpired) as e:
        log.info("Get-StartApps tidak tersedia: %s", e)
        return []
    return parse_start_apps(r.stdout)


def merge(*lists: list[AppItem]) -> list[AppItem]:
    seen: dict[str, AppItem] = {}
    for lst in lists:
        for it in lst:
            seen.setdefault(it.key, it)
    return sorted(seen.values(), key=lambda a: a.name.casefold())


def search(items: list[AppItem], query: str, limit: int = 60) -> list[AppItem]:
    """Urutan: awalan nama, awalan kata, lalu mengandung. Tanpa kueri: urut abjad."""
    q = query.strip().casefold()
    if not q:
        return items[:limit] if limit else items
    starts, words, contains = [], [], []
    for it in items:
        name = it.name.casefold()
        if name.startswith(q):
            starts.append(it)
        elif any(w.startswith(q) for w in name.replace("-", " ").split()):
            words.append(it)
        elif q in name:
            contains.append(it)
    return (starts + words + contains)[:limit]


def launch(item: AppItem):
    if sys.platform != "win32":
        return
    if item.launch.startswith("shell:"):      # aplikasi Store, Alat Windows, folder shell
        subprocess.Popen([syspaths.explorer(), item.launch], creationflags=_NO_WINDOW)
    else:
        os.startfile(item.launch)  # noqa: S606 (pintasan dari Start Menu pengguna)
