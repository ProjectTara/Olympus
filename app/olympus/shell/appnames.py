"""Nama aplikasi dari Menu Mulai, per kunci aplikasi (exe tujuan pintasan).

Dipakai pulau taskbar untuk aplikasi yang tidak disematkan: "Steam", bukan "steam" atau
"steamwebhelper". Pintasan dibaca di thread latar dan disimpan 10 menit; selama belum siap,
nama dari file exe yang dipakai.
"""
from __future__ import annotations

import logging
import time
from pathlib import Path

from .. import background
from . import apps
from .model import app_key

log = logging.getLogger("olympus.shell.appnames")
REFRESH_S = 600

_names: dict[str, str] = {}
_paths: dict[str, str] = {}      # kunci aplikasi -> path exe asli (untuk memindah pin lama)
_loaded_at = 0.0


def lnk_target(path: Path) -> str:
    from PySide6.QtCore import QFileInfo
    return QFileInfo(str(path)).symLinkTarget()


def scan(dirs: list[Path], resolve=lnk_target, paths: dict | None = None) -> dict[str, str]:
    """Kunci aplikasi -> nama pintasan. Pintasan ke exe yang sama: nama terpendek menang
    ("Steam" mengalahkan "Steam - pintasan lama"). `paths` diisi kunci -> path exe."""
    out: dict[str, str] = {}
    for d in dirs:
        if not d.is_dir():
            continue
        for lnk in d.rglob("*.lnk"):
            name = lnk.stem
            if apps.skip_name(name):
                continue
            try:
                target = resolve(lnk)
            except Exception:
                continue
            if not target or not target.lower().endswith(".exe"):
                continue
            key = app_key(target)
            if key not in out or len(name) < len(out[key]):
                out[key] = name
            if paths is not None:
                paths.setdefault(key, target)
    return out


def _scan_both(dirs) -> tuple[dict[str, str], dict[str, str]]:
    paths: dict[str, str] = {}
    return scan(dirs, paths=paths), paths


def _store(result):
    global _names, _paths
    changed = len(result[0]) != len(_names)
    _names, _paths = result
    if changed:                       # dibaca ulang tiap 10 menit; catat hanya kalau berubah
        log.info("%d nama aplikasi dari Menu Mulai", len(_names))


def app_paths() -> list[str]:
    """Path exe aplikasi Menu Mulai yang sudah terbaca (kosong selama belum siap)."""
    return list(_paths.values())


def names(dirs=None) -> dict[str, str]:
    """Nama yang sudah ada sekarang (tidak pernah menunggu); baca ulang di latar kalau lama."""
    global _loaded_at
    now = time.monotonic()
    if not _loaded_at or now - _loaded_at > REFRESH_S:
        _loaded_at = now
        background.run(_scan_both, dirs if dirs is not None else apps.start_menu_dirs(),
                       done=_store, key="appnames", what="baca nama Menu Mulai")
    return _names
