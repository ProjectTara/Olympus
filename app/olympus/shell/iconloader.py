"""Pemuat ikon di thread latar.

Mengambil ikon dari shell Windows bisa lambat (membaca resource exe di disk yang dingin,
pintasan ke drive jaringan yang tidak tersambung, aplikasi Store). Dulu dikerjakan di
thread GUI, sehingga panel Mulai dan pulau bisa macet beberapa detik. Sekarang thread GUI
hanya menerima hasil jadi (QImage) lewat sinyal; selama menunggu, ikon huruf ditampilkan.
"""
from __future__ import annotations

import logging
import queue
import sys
import threading

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QImage

from . import shellicon

log = logging.getLogger("olympus.shell.icon")
SIZE = 96


class IconLoader(QObject):
    ready = Signal(str)          # sumber ikon yang sudah selesai (berhasil atau gagal)

    def __init__(self, load=None):
        super().__init__()
        self._load = load or (lambda src: shellicon.icon_image(src, SIZE))
        self._cache: dict[str, QImage | None] = {}
        self._queued: set[str] = set()
        self._lock = threading.Lock()
        self._q: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None

    def get(self, source: str):
        """QImage, None (gagal: pakai cadangan), atau ... (belum selesai)."""
        with self._lock:
            return self._cache.get(source, ...)

    def request(self, source: str):
        with self._lock:
            if source in self._cache or source in self._queued:
                return
            self._queued.add(source)
        self._q.put(source)
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="olympus-ikon", daemon=True)
            self._thread.start()

    def pending(self) -> int:
        with self._lock:
            return len(self._queued)

    def _run(self):
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.ole32.CoInitializeEx(None, 0x2)   # COINIT_APARTMENTTHREADED
        while True:
            source = self._q.get()
            try:
                img = self._load(source)
            except Exception:
                log.exception("ikon gagal: %s", source)
                img = None
            with self._lock:
                self._cache[source] = img if img is not None and not img.isNull() else None
                self._queued.discard(source)
            self.ready.emit(source)       # antar-thread: diantrekan ke thread GUI


_shared: IconLoader | None = None


def shared() -> IconLoader:
    global _shared
    if _shared is None:
        _shared = IconLoader()
    return _shared
