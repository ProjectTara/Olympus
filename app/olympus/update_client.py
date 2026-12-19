"""Aplikasi meminta peluncur versi saat ini untuk mengecek dan menyiapkan update.

Verifikasi selalu dijalankan oleh kode peluncur (proses terpisah), bukan oleh
kode aplikasi. Hasilnya dibaca sebagai JSON dari stdout.
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys

from olympus_launcher.procs import module_command

log = logging.getLogger("olympus.update")

_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW


def dev_args() -> list[str]:
    """Argumen dev dari boot (mis. --dev --remote X). Kosong untuk instalasi biasa."""
    try:
        args = json.loads(os.environ.get("OLYMPUS_DEV_ARGS", "[]"))
    except ValueError:
        return []
    return [a for a in args if isinstance(a, str)]


def launcher_command(*cmd: str) -> list[str]:
    return module_command("olympus_launcher", *dev_args(), *cmd)


def _call(*cmd: str, timeout: int = 600) -> dict:
    full = launcher_command(*cmd)
    log.info("memanggil peluncur: %s", " ".join(cmd))
    try:
        r = subprocess.run(full, capture_output=True, text=True, timeout=timeout,
                           env=os.environ.copy(), creationflags=_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired) as e:
        return {"status": "error", "message": f"peluncur tidak merespons: {e}"}
    lines = [line for line in r.stdout.splitlines() if line.strip()]
    try:
        data = json.loads(lines[-1])
    except (IndexError, ValueError):
        tail = (r.stderr or "").strip().splitlines()[-1:] or ["(tidak ada keluaran)"]
        return {"status": "error", "message": f"keluaran peluncur tidak terbaca: {tail[0]}"}
    return data if isinstance(data, dict) else {"status": "error", "message": "keluaran salah"}


def _channel(previews: bool) -> tuple[str, ...]:
    return ("--pratinjau",) if previews else ()


def check(previews: bool = False) -> dict:
    """previews: "Ikut versi pratinjau" (tetap wajib bertanda tangan, diperiksa peluncur)."""
    return _call(*_channel(previews), "check", timeout=120)


def prepare(tag: str, sha: str, previews: bool = False) -> dict:
    return _call(*_channel(previews), "prepare", tag, sha)
