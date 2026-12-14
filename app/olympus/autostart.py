"""Jalankan Olympus saat masuk Windows: nilai "Olympus" di
HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run (milik pengguna, tanpa admin).

Installer lama bisa membuat shortcut di folder Startup; shortcut itu dihitung juga,
supaya Olympus tidak pernah dijalankan dua kali saat login.
"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

log = logging.getLogger("olympus.autostart")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE = "Olympus"


def command(home: Path) -> str:
    home = Path(home)
    return f'"{home / "runtimes" / "base" / "pythonw.exe"}" "{home / "boot.pyw"}"'


def startup_shortcut() -> Path | None:
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return None
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "Olympus.lnk"


def _read() -> str | None:
    if sys.platform != "win32":
        return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            return winreg.QueryValueEx(k, VALUE)[0]
    except OSError:
        return None


def is_enabled() -> bool:
    lnk = startup_shortcut()
    return _read() is not None or bool(lnk and lnk.exists())


def set_enabled(on: bool, home: Path) -> bool:
    """Kembali: berhasil atau tidak (kebijakan kantor bisa menolak menulis registry)."""
    if sys.platform != "win32":
        return False
    import winreg
    try:
        if on:
            lnk = startup_shortcut()
            if lnk and lnk.exists():
                return True                       # sudah lewat shortcut installer
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
                winreg.SetValueEx(k, VALUE, 0, winreg.REG_SZ, command(home))
        else:
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
                    winreg.DeleteValue(k, VALUE)
            except FileNotFoundError:
                pass
            lnk = startup_shortcut()
            if lnk and lnk.exists():
                lnk.unlink()
    except OSError as e:
        log.warning("autostart tidak bisa diubah: %s", e)
        return False
    log.info("autostart %s", "nyala" if on else "mati")
    return True
