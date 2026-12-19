"""Ekspor/impor pengaturan antar perangkat: satu file JSON kecil.

Isinya hanya pengaturan (config/settings.json) dan daftar pin. Tidak ada riwayat
clipboard, isi Rak, log, atau data pribadi lain. Pin memakai path, yang bisa berbeda
antar perangkat: saat impor, pin yang file-nya tidak ada di perangkat ini dilewati
dan dilaporkan.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from .config import DEFAULTS, _valid

FORMAT = "olympus-pengaturan"
FORMAT_VERSION = 1
# Penanda status per perangkat; tidak ikut dipindah.
LOCAL_ONLY = {"sudah_lihat_petunjuk", "sudah_lihat_petunjuk_taskbar", "ikut_pratinjau"}


class TransferError(Exception):
    pass


@dataclass
class ImportReport:
    settings: int = 0
    ignored: list[str] = field(default_factory=list)
    pins_added: int = 0
    pins_missing: list[str] = field(default_factory=list)
    icons: int = 0

    def summary(self) -> str:
        parts = [f"{self.settings} pengaturan dimuat"]
        if self.pins_added:
            parts.append(f"{self.pins_added} pin ditambahkan")
        if self.pins_missing:
            parts.append(f"{len(self.pins_missing)} pin dilewati (aplikasinya tidak ada di "
                         f"perangkat ini: {', '.join(self.pins_missing[:5])}"
                         f"{'…' if len(self.pins_missing) > 5 else ''})")
        if self.icons:
            parts.append(f"{self.icons} ikon pilihan dimuat")
        if self.ignored:
            parts.append(f"{len(self.ignored)} nilai tidak dikenal diabaikan")
        return "; ".join(parts) + "."


def export_data(config, pins, version: str, icons=None) -> dict:
    data = {
        "format": FORMAT,
        "format_versi": FORMAT_VERSION,
        "dari_versi": version,
        "pengaturan": {k: v for k, v in config.values.items() if k not in LOCAL_ONLY},
        "pin": [{"path": p.path, "target": p.target, "name": p.name}
                for p in (pins.pins if pins is not None else [])],
    }
    if icons is not None and icons.keys():
        data["ikon"] = icons.export()      # ikon pilihan (PNG base64), ikut ke perangkat lain
    return data


def export_file(path: Path, config, pins, version: str, icons=None):
    Path(path).write_text(json.dumps(export_data(config, pins, version, icons), ensure_ascii=False,
                                     indent=2), encoding="utf-8")


def read_file(path: Path) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise TransferError(f"file tidak bisa dibaca: {e}") from None
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise TransferError("ini bukan file pengaturan Olympus")
    if not isinstance(data.get("format_versi"), int) or data["format_versi"] > FORMAT_VERSION:
        raise TransferError("file dibuat Olympus yang lebih baru; perbarui Olympus dulu")
    return data


def import_data(data: dict, config, pins, exists=os.path.exists, icons=None) -> ImportReport:
    """Terapkan ke `config` (dan `pins` kalau ada). Pemanggil yang menyimpan & menerapkan."""
    rep = ImportReport()
    settings = data.get("pengaturan")
    if isinstance(settings, dict):
        for key, value in settings.items():
            if key in LOCAL_ONLY:
                continue
            if key in DEFAULTS and _valid(key, value):
                config.values[key] = value
                rep.settings += 1
            else:
                rep.ignored.append(str(key))
    if pins is not None and isinstance(data.get("pin"), list):
        from .shell.model import Pin, app_key
        for p in data["pin"]:
            if not isinstance(p, dict) or not isinstance(p.get("path"), str) or not p["path"]:
                continue
            path, target = p["path"], p.get("target") if isinstance(p.get("target"), str) else ""
            name = p.get("name") if isinstance(p.get("name"), str) else ""
            if not (exists(target) if target else exists(path)):
                rep.pins_missing.append(name or Path(path).stem)
                continue
            pin = Pin(path, target, name)
            if pins.is_pinned(pin.key):
                continue
            pins.unpinned.discard(pin.key)
            pins.unpinned.discard(app_key(path))
            pins.pins.append(pin)
            rep.pins_added += 1
        if rep.pins_added:
            pins.save()
    if icons is not None and isinstance(data.get("ikon"), dict):
        rep.icons = icons.import_(data["ikon"])
    return rep
