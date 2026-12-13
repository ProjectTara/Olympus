"""Pengaturan pengguna di config/settings.json.

Kunci yang tidak dikenal diabaikan dan nilai bertipe salah diganti bawaan,
supaya file yang rusak atau dari versi lain tidak membuat aplikasi gagal start.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

from olympus_launcher.state import atomic_write_text

log = logging.getLogger("olympus.config")

DEFAULTS: dict = {
    "cek_update_otomatis": True,
    "interval_cek_jam": 6,
}


class Config:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.values = dict(DEFAULTS)

    def load(self) -> "Config":
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return self
        except ValueError:
            log.warning("settings.json rusak; memakai pengaturan bawaan")
            return self
        if not isinstance(data, dict):
            return self
        for key, default in DEFAULTS.items():
            value = data.get(key, default)
            if type(value) is type(default):
                self.values[key] = value
            else:
                log.warning("nilai '%s' tidak sah; memakai bawaan", key)
        return self

    def save(self):
        atomic_write_text(self.path, json.dumps(self.values, indent=2, ensure_ascii=False))

    def __getitem__(self, key):
        return self.values[key]

    def __setitem__(self, key, value):
        if key not in DEFAULTS or type(value) is not type(DEFAULTS[key]):
            raise KeyError(f"pengaturan tidak dikenal atau tipe salah: {key}")
        self.values[key] = value
