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
CACHE_MAX = 160         # gambar 96 px (~36 KB) = paling banyak ~6 MB; yang lama dibuang lebih dulu


class IconLoader(QObject):
    ready = Signal(str)          # sumber ikon yang sudah selesai (berhasil atau gagal)

    def __init__(self, load=None):
        super().__init__()
        self._load = load or (lambda src: shellicon.icon_image(store_icon_source(src), SIZE))
        self._cache: dict[str, QImage | None] = {}      # urutan sisip = urutan pakai (LRU)
        self._queued: set[str] = set()
        self._lock = threading.Lock()
        self._q: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None

    def get(self, source: str):
        """QImage, None (gagal: pakai cadangan), atau ... (belum selesai)."""
        with self._lock:
            if source in self._cache:
                img = self._cache.pop(source)
                self._cache[source] = img                 # baru dipakai: pindah ke belakang
                return img
            return ...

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
                while len(self._cache) > CACHE_MAX:       # buang yang paling lama tidak dipakai
                    self._cache.pop(next(iter(self._cache)))
            self.ready.emit(source)       # antar-thread: diantrekan ke thread GUI


def store_icon_source(source: str, ids=None) -> str:
    """Exe aplikasi Store di WindowsApps -> shell:AppsFolder\\<AppID>.

    Windows tidak memberi ikon dari exe di WindowsApps (yang keluar ikon jendela umum: kotak
    putih bergaris biru, laporan 19 Des 2026 untuk Claude dan ChatGPT). Lewat AppsFolder,
    ikonnya sama dengan di Menu Mulai. Dipanggil di thread ikon (Get-StartApps bisa ~1 detik,
    hasilnya disimpan 10 menit di launching.py)."""
    from . import launching
    from .model import package_family
    if not package_family(source):
        return source
    try:
        aumid = launching.aumid_for(source, (ids or launching.store_app_ids)())
    except Exception:
        log.exception("AppID untuk ikon gagal dicari: %s", source)
        return source
    return f"shell:AppsFolder\\{aumid}" if aumid else source


_shared: IconLoader | None = None


def shared() -> IconLoader:
    global _shared
    if _shared is None:
        _shared = IconLoader()
    return _shared
