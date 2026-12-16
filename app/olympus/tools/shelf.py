"""Rak: tempat menaruh file sementara (seperti Yoink/Dropover di Mac).

Rak hanya menyimpan PATH (rujukan), bukan salinan file, jadi tidak memakan
ruang disk. File yang sudah dipindah/dihapus tetap terdaftar tapi ditandai hilang.
"""
from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

log = logging.getLogger("olympus.shelf")

MAX_ITEMS = 50


class ShelfModel:
    def __init__(self, store: Path | None = None):
        self.store = Path(store) if store else None
        self.items: list[str] = []
        self._listeners = []

    def on_change(self, fn):
        self._listeners.append(fn)

    def _changed(self):
        self.save()
        for fn in self._listeners:
            fn()

    def load(self) -> "ShelfModel":
        if self.store is None:
            return self
        try:
            data = json.loads(self.store.read_text(encoding="utf-8"))
            self.items = [str(p) for p in data.get("files", []) if isinstance(p, str)][:MAX_ITEMS]
        except (FileNotFoundError, ValueError, AttributeError):
            self.items = []
        return self

    def save(self):
        if self.store is None:
            return
        from olympus_launcher.state import atomic_write_text
        atomic_write_text(self.store, json.dumps({"files": self.items}, ensure_ascii=False, indent=1))

    def add(self, paths) -> int:
        """Tambah file/folder di depan. Yang sudah ada dipindah ke depan. Kembalikan jumlah baru."""
        added = 0
        for p in reversed([str(Path(p)) for p in paths if p]):
            if p in self.items:
                self.items.remove(p)
            else:
                added += 1
            self.items.insert(0, p)
        del self.items[MAX_ITEMS:]
        self._changed()
        return added

    def remove(self, path: str):
        if path in self.items:
            self.items.remove(path)
            self._changed()

    def clear(self):
        self.items = []
        self._changed()

    def missing(self, path: str) -> bool:
        return not Path(path).exists()


def is_network(path: str) -> bool:
    """Path di drive jaringan (\\\\server\\... atau drive yang dipetakan). Memeriksa atau
    mengambil ikon file seperti ini bisa tertahan lama kalau jaringannya putus, jadi
    thread GUI tidak menyentuhnya."""
    if path.startswith(("\\\\", "//")):
        return True
    if sys.platform != "win32" or len(path) < 2 or path[1] != ":":
        return False
    import ctypes
    return ctypes.windll.kernel32.GetDriveTypeW(path[:2] + "\\") == 4   # DRIVE_REMOTE
