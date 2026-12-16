"""Ikon pilihan pengguna per aplikasi ("Ganti ikon…").

Hanya tampilan di Olympus yang berubah: pintasan dan aplikasinya tetap sama, dan Windows
(taskbar asli, Alt+Tab, jendela aplikasi) tetap memakai ikon asli.

    config/ikon.json        {"<kunci aplikasi>": {"nama": "...", "file": "<hash>.png"}}
    config/ikon/<hash>.png  salinan ikon (maks 256 px), jadi tetap tampil walau file
                            sumbernya dipindah atau dihapus.

Kunci aplikasi = kunci pin/jendela (path exe huruf kecil). Menu Mulai mencocokkan lewat
kunci yang sama atau nama aplikasi.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import threading
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QObject, Qt, Signal
from PySide6.QtGui import QImage

log = logging.getLogger("olympus.shell.customicons")
MAX_PX = 256


def _normalize(img: QImage) -> QImage:
    img = img.convertToFormat(QImage.Format_ARGB32)
    if img.width() > MAX_PX or img.height() > MAX_PX:
        img = img.scaled(MAX_PX, MAX_PX, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    return img


def png_bytes(img: QImage) -> bytes:
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    buf.close()
    return bytes(data)


class CustomIcons(QObject):
    changed = Signal(str)      # kunci aplikasi ("" = semua)

    def __init__(self, config_dir: Path | None):
        super().__init__()
        self.dir = Path(config_dir) if config_dir else None
        self._lock = threading.Lock()
        self._map: dict[str, dict] = {}
        self._cache: dict[str, QImage] = {}
        self.load()

    @property
    def _index(self) -> Path | None:
        return self.dir / "ikon.json" if self.dir else None

    def load(self) -> "CustomIcons":
        self._map, self._cache = {}, {}
        if self._index and self._index.exists():
            try:
                data = json.loads(self._index.read_text(encoding="utf-8"))
                self._map = {k: v for k, v in data.items()
                             if isinstance(v, dict) and isinstance(v.get("file"), str)}
            except ValueError:
                log.warning("ikon.json rusak; diabaikan")
        return self

    def _save(self):
        if self._index is None:
            return
        from olympus_launcher.state import atomic_write_text
        atomic_write_text(self._index, json.dumps(self._map, ensure_ascii=False, indent=1))

    # ------------------------------------------------------------ baca
    def has(self, key: str) -> bool:
        return key in self._map

    def keys(self) -> list[str]:
        return list(self._map)

    def image(self, key: str) -> QImage | None:
        with self._lock:
            if key in self._cache:
                return self._cache[key]
        entry = self._map.get(key)
        if entry is None or self.dir is None:
            return None
        img = QImage(str(self.dir / "ikon" / entry["file"]))
        if img.isNull():
            log.warning("ikon pilihan hilang: %s", entry["file"])
            return None
        with self._lock:
            self._cache[key] = img
        return img

    def image_for_app(self, key: str, name: str) -> QImage | None:
        """Untuk Menu Mulai: cocokkan kunci, atau nama aplikasi."""
        if key in self._map:
            return self.image(key)
        folded = name.casefold()
        for k, v in self._map.items():
            if str(v.get("nama", "")).casefold() == folded:
                return self.image(k)
        return None

    # ------------------------------------------------------------ ubah
    def set(self, key: str, name: str, img: QImage) -> bool:
        if img is None or img.isNull() or self.dir is None:
            return False
        img = _normalize(img)
        data = png_bytes(img)
        fname = hashlib.sha1(key.encode("utf-8")).hexdigest()[:16] + ".png"
        folder = self.dir / "ikon"
        folder.mkdir(parents=True, exist_ok=True)
        tmp = folder / (fname + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(folder / fname)
        self._map[key] = {"nama": name, "file": fname}
        with self._lock:
            self._cache[key] = img
        self._save()
        log.info("ikon pilihan untuk %s disimpan", name)
        self.changed.emit(key)
        return True

    def reset(self, key: str):
        entry = self._map.pop(key, None)
        if entry is None:
            return
        with self._lock:
            self._cache.pop(key, None)
        if self.dir is not None:
            (self.dir / "ikon" / entry["file"]).unlink(missing_ok=True)
        self._save()
        log.info("ikon asli dikembalikan untuk %s", entry.get("nama", key))
        self.changed.emit(key)

    # ------------------------------------------------------------ ekspor / impor
    def export(self) -> dict:
        out = {}
        for key in self._map:
            img = self.image(key)
            if img is not None:
                out[key] = {"nama": self._map[key].get("nama", ""),
                            "png": base64.b64encode(png_bytes(img)).decode("ascii")}
        return out

    def import_(self, data: dict) -> int:
        n = 0
        for key, v in (data or {}).items():
            try:
                img = QImage.fromData(base64.b64decode(v["png"]), "PNG")
            except (KeyError, TypeError, ValueError):
                continue
            if self.set(key, str(v.get("nama", "")), img):
                n += 1
        return n


def load_icon_file(path: str) -> list[QImage]:
    """Ikon dari file pilihan pengguna: gambar (.png .ico .jpg) atau semua ikon di .exe/.dll."""
    low = path.lower()
    if low.endswith((".exe", ".dll", ".icl")):
        from .shellicon import file_icons
        return file_icons(path)
    img = QImage(path)
    if img.isNull():
        from .shellicon import icon_image
        img = icon_image(path) or QImage()
    return [img] if not img.isNull() else []
