"""Daftar aplikasi tersemat, disimpan di config/pins.json.

Saat pertama kali, pin diimpor dari pin taskbar Windows pengguna:
%APPDATA%\\Microsoft\\Internet Explorer\\Quick Launch\\User Pinned\\TaskBar\\*.lnk
(folder milik pengguna sendiri, tanpa admin).

Sesudahnya folder itu diikuti dua arah:
  - .lnk baru (disematkan di Windows) ikut masuk, kecuali yang pernah dilepas di Olympus;
  - .lnk yang hilang (dilepas di Windows) ikut dilepas di Olympus.
Pin yang ditambahkan dari Olympus sendiri (bukan dari folder itu) tidak disentuh.

Format pins.json lama (v0.5.0/v0.5.1) tidak mencatat pin yang dilepas. Saat
dimigrasi, .lnk yang tidak ada di daftar dan lebih lama dari pins.json dianggap
pernah dilepas pengguna; yang lebih baru dianggap pin baru.
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Callable

from .model import Pin, app_key

log = logging.getLogger("olympus.shell.pins")


def windows_pin_folder() -> Path | None:
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return None
    return Path(appdata) / "Microsoft" / "Internet Explorer" / "Quick Launch" / "User Pinned" / "TaskBar"


def _norm(path: str) -> str:
    return os.path.normcase(os.path.normpath(path)).replace("/", "\\").lower()


def _mtime(path: str) -> float:
    try:
        return os.stat(path).st_mtime
    except OSError:
        return 0.0


class PinStore:
    def __init__(self, path: Path | None, resolve_lnk: Callable[[str], str] | None = None):
        self.path = Path(path) if path else None
        self.resolve_lnk = resolve_lnk or (lambda p: "")
        self.pins: list[Pin] = []
        self.unpinned: set[str] = set()   # dilepas pengguna: jangan diimpor ulang
        self._folder_mtime = None
        self.windows_folder: Path | None = None   # diisi load(); None = tidak disinkronkan
        self._legacy_cutoff: float | None = None  # mtime pins.json format lama (migrasi)

    def load(self, import_from: Path | None = None) -> "PinStore":
        self.windows_folder = import_from if import_from is not None else windows_pin_folder()
        data = None
        if self.path and self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
            except ValueError:
                log.warning("pins.json rusak; diabaikan")
        if isinstance(data, dict):
            self.pins = [Pin(p.get("path", ""), p.get("target", ""), p.get("name", ""))
                         for p in data.get("pins", []) if isinstance(p, dict) and p.get("path")]
            self.unpinned = set(x for x in data.get("dilepas", []) if isinstance(x, str))
            if "dilepas" not in data:
                self._legacy_cutoff = self.path.stat().st_mtime
        else:
            self.pins = self.import_windows_pins(import_from)
            log.info("mengimpor %d pin dari taskbar Windows", len(self.pins))
            self.save()
        return self

    def import_windows_pins(self, folder: Path | None) -> list[Pin]:
        folder = folder if folder is not None else self.windows_folder
        pins: list[Pin] = []
        if folder is None or not folder.is_dir():
            return pins
        for lnk in sorted(folder.glob("*.lnk")):
            target = self.resolve_lnk(str(lnk))
            pins.append(Pin(str(lnk), target, lnk.stem))
        log.debug("membaca %d pin dari taskbar Windows", len(pins))
        return pins

    def save(self):
        if self.path is None:
            return
        from olympus_launcher.state import atomic_write_text
        atomic_write_text(self.path, json.dumps(
            {"pins": [{"path": p.path, "target": p.target, "name": p.name} for p in self.pins],
             "dilepas": sorted(self.unpinned)},
            ensure_ascii=False, indent=1))

    def sync_windows_pins(self, folder: Path | None = None) -> int:
        """Ikuti folder pin taskbar Windows: tambah yang baru, lepas yang hilang.
        Hanya membaca ulang kalau folder berubah. Kembali: jumlah perubahan."""
        folder = folder if folder is not None else self.windows_folder
        if folder is None or not folder.is_dir():
            return 0
        mtime = folder.stat().st_mtime
        if mtime == self._folder_mtime:
            return 0
        self._folder_mtime = mtime
        current = self.import_windows_pins(folder)
        here = {_norm(p.path) for p in current}

        # 1. Dilepas di Windows: lepas juga di Olympus (hanya pin yang berasal dari folder).
        before = len(self.pins)
        self.pins = [p for p in self.pins
                     if not (_norm(str(Path(p.path).parent)) == _norm(str(folder))
                             and _norm(p.path) not in here)]
        removed = before - len(self.pins)
        # Catatan "dilepas" hanya berlaku selama .lnk-nya masih ada; kalau pengguna
        # menyematkan lagi di Windows nanti, itu keputusan baru dan ikut masuk.
        keys_here = {p.key for p in current} | {app_key(p.path) for p in current}
        self.unpinned &= keys_here

        # 2. Disematkan di Windows: tambahkan (kecuali pernah dilepas di Olympus).
        added = 0
        for pin in current:
            if self.is_pinned(pin.key) or pin.key in self.unpinned \
                    or app_key(pin.path) in self.unpinned:
                continue
            if self._legacy_cutoff is not None and _mtime(pin.path) <= self._legacy_cutoff:
                self.unpinned.add(pin.key)   # migrasi: sudah ada sebelum, lalu dilepas pengguna
                continue
            self.pins.append(pin)
            added += 1
        migrated = self._legacy_cutoff is not None
        self._legacy_cutoff = None
        if added or removed or migrated:
            log.info("sinkron pin Windows: +%d, -%d%s", added, removed,
                     " (migrasi format lama)" if migrated else "")
            self.save()
        return added + removed

    def is_pinned(self, key: str) -> bool:
        return any(p.key == key for p in self.pins)

    def pin(self, exe: str, name: str = ""):
        self.unpinned.discard(app_key(exe))
        if exe and not self.is_pinned(app_key(exe)):
            self.pins.append(Pin(exe, "", name))
            self.save()

    def replace_path(self, old: str, new: str) -> bool:
        """Ganti path pin (kunci tetap sama, mis. exe Store -> shell:AppsFolder)."""
        changed = False
        for p in self.pins:
            if p.path == old:
                p.path, p.target = new, ""
                changed = True
        if changed:
            self.save()
        return changed

    def retarget_helpers(self, owners: dict[str, str], names: dict[str, str] | None = None) -> bool:
        """Pin yang menunjuk exe pembantu (mis. steamwebhelper.exe, dari pin lama) dipindah ke
        exe induknya (steam.exe). Nama lama yang sama dengan nama file pembantu ikut diganti."""
        from .model import app_key, display_name
        names = names or {}
        changed = False
        for p in self.pins:
            exe = (p.target or p.path).lower()
            owner = owners.get(exe)
            if not owner:
                continue
            old_name = display_name(p.target or p.path)
            p.path, p.target = owner, ""
            if not p.name or p.name.lower() == old_name.lower():
                p.name = names.get(app_key(owner), "")
            log.info("pin %s dipindah ke %s", old_name, owner)
            changed = True
        if changed:
            # pin ganda (induk sudah disematkan): sisakan yang pertama
            seen, keep = set(), []
            for p in self.pins:
                if p.key not in seen:
                    seen.add(p.key)
                    keep.append(p)
            self.pins = keep
            self.save()
        return changed

    def unpin(self, key: str):
        self.unpinned |= {p.key for p in self.pins if p.key == key} | {key}
        self.pins = [p for p in self.pins if p.key != key]
        self.save()

    def move(self, key: str, index: int):
        cur = next((p for p in self.pins if p.key == key), None)
        if cur is None:
            return
        self.pins.remove(cur)
        self.pins.insert(max(0, min(index, len(self.pins))), cur)
        self.save()
