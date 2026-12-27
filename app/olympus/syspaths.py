"""Path lengkap program bawaan Windows.

Proses dijalankan dengan path lengkap, bukan nama saja: Windows mencari nama saja di folder
exe dan folder kerja dulu (keduanya bisa ditulisi pengguna), baru di System32.
"""
from __future__ import annotations

import os


def windows_dir() -> str:
    return os.environ.get("SystemRoot") or os.environ.get("windir") or r"C:\Windows"


def system32(name: str) -> str:
    return os.path.join(windows_dir(), "System32", name)


def powershell() -> str:
    return os.path.join(windows_dir(), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")


def explorer() -> str:
    return os.path.join(windows_dir(), "explorer.exe")
