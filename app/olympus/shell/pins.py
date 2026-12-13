"""Daftar aplikasi tersemat, disimpan di config/pins.json.

Saat pertama kali, pin diimpor dari pin taskbar Windows pengguna:
%APPDATA%\\Microsoft\\Internet Explorer\\Quick Launch\\User Pinned\\TaskBar\\*.lnk
(folder milik pengguna sendiri, tanpa admin).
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


class PinStore:
    def __init__(self, path: Path | None, resolve_lnk: Callable[[str], str] | None = None):
        self.path = Path(path) if path else None
        self.resolve_lnk = resolve_lnk or (lambda p: "")
        self.pins: list[Pin] = []

    def load(self, import_from: Path | None = None) -> "PinStore":
        data = None
        if self.path and self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
            except ValueError:
                log.warning("pins.json rusak; diabaikan")
        if isinstance(data, dict):
            self.pins = [Pin(p.get("path", ""), p.get("target", ""), p.get("name", ""))
                         for p in data.get("pins", []) if isinstance(p, dict) and p.get("path")]
        else:
            self.pins = self.import_windows_pins(import_from)
            self.save()
        return self

    def import_windows_pins(self, folder: Path | None) -> list[Pin]:
        folder = folder if folder is not None else windows_pin_folder()
        pins: list[Pin] = []
        if folder is None or not folder.is_dir():
            return pins
        for lnk in sorted(folder.glob("*.lnk")):
            target = self.resolve_lnk(str(lnk))
            pins.append(Pin(str(lnk), target, lnk.stem))
        log.info("mengimpor %d pin dari taskbar Windows", len(pins))
        return pins

    def save(self):
        if self.path is None:
            return
        from olympus_launcher.state import atomic_write_text
        atomic_write_text(self.path, json.dumps(
            {"pins": [{"path": p.path, "target": p.target, "name": p.name} for p in self.pins]},
            ensure_ascii=False, indent=1))

    def is_pinned(self, key: str) -> bool:
        return any(p.key == key for p in self.pins)

    def pin(self, exe: str, name: str = ""):
        if exe and not self.is_pinned(app_key(exe)):
            self.pins.append(Pin(exe, "", name))
            self.save()

    def unpin(self, key: str):
        self.pins = [p for p in self.pins if p.key != key]
        self.save()

    def move(self, key: str, index: int):
        cur = next((p for p in self.pins if p.key == key), None)
        if cur is None:
            return
        self.pins.remove(cur)
        self.pins.insert(max(0, min(index, len(self.pins))), cur)
        self.save()
