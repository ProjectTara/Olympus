"""Pekerjaan yang bisa lambat dijalankan di thread latar, bukan di thread GUI.

Aturan Olympus: thread GUI tidak boleh menunggu proses luar (shutdown.exe, PowerShell),
jaringan (IP, VPN), atau shell Windows (membuka aplikasi/pintasan, ikon). Semua itu bisa
tertahan berdetik-detik di PC kantor (drive jaringan, antivirus), dan selama itu seluruh
Olympus tidak merespons.

    background.run(fungsi, arg, done=callback)   # callback(hasil) dipanggil di thread GUI
    background.run(fungsi, key="status")         # dilewati kalau "status" masih berjalan
"""
from __future__ import annotations

import logging
import sys
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor

from PySide6.QtCore import QCoreApplication, QObject, Signal

log = logging.getLogger("olympus.background")
SLOW_S = 5.0      # pekerjaan latar selama ini dicatat di log (petunjuk saat ada laporan lambat)


def _init_thread():
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.ole32.CoInitializeEx(None, 0x2)   # STA: ShellExecute/COM shell butuh ini


class _Relay(QObject):
    deliver = Signal(object, object)

    def __init__(self):
        super().__init__()
        self.deliver.connect(self._call)

    def _call(self, callback, value):
        try:
            callback(value)
        except RuntimeError as e:
            if "already deleted" not in str(e):     # jendelanya sudah ditutup: abaikan hasilnya
                log.exception("callback pekerjaan latar gagal")
        except Exception:
            log.exception("callback pekerjaan latar gagal")


_lock = threading.Lock()
_pool: ThreadPoolExecutor | None = None
_relay: _Relay | None = None
_running: dict[str, Future] = {}
_futures: set[Future] = set()


def _get_relay() -> _Relay:
    global _relay
    if _relay is None:
        _relay = _Relay()
        app = QCoreApplication.instance()
        if app is not None and _relay.thread() is not app.thread():
            _relay.moveToThread(app.thread())
    return _relay


def run(fn, *args, done=None, failed=None, key: str | None = None, what: str = "") -> Future | None:
    """Jalankan fn(*args) di thread latar.

    done(hasil) atau failed(galat) dipanggil di thread GUI. Dengan `key`, pekerjaan yang
    sama tidak ditumpuk: kalau masih berjalan, panggilan ini dilewati (kembali None)."""
    global _pool
    name = what or getattr(fn, "__name__", "pekerjaan")
    with _lock:
        if _pool is None:
            _pool = ThreadPoolExecutor(max_workers=6, thread_name_prefix="olympus-latar",
                                       initializer=_init_thread)
        if key is not None and key in _running and not _running[key].done():
            return None
        relay = _get_relay() if (done or failed) else None

    def job():
        t0 = time.monotonic()
        try:
            result = fn(*args)
        except Exception as e:
            log.exception("pekerjaan latar gagal: %s", name)
            if failed is not None:
                relay.deliver.emit(failed, e)
            return
        finally:
            dt = time.monotonic() - t0
            if dt > SLOW_S:
                log.warning("pekerjaan latar lambat: %s butuh %.1f detik", name, dt)
        if done is not None:
            relay.deliver.emit(done, result)

    fut = _pool.submit(job)
    with _lock:
        _futures.add(fut)
        if key is not None:
            _running[key] = fut
    fut.add_done_callback(lambda f: _forget(f))
    return fut


def _forget(fut: Future):
    with _lock:
        _futures.discard(fut)


def busy() -> int:
    with _lock:
        return len(_futures)


def wait(timeout: float = 5.0) -> bool:
    """Untuk tes: tunggu semua pekerjaan selesai dan callback-nya terkirim."""
    app = QCoreApplication.instance()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if app is not None:
            app.processEvents()
        if not busy():
            if app is not None:
                app.processEvents()
            return True
        time.sleep(0.01)
    return False


def _open(path: str):
    if sys.platform == "win32":
        import os
        os.startfile(path)  # noqa: S606 (file/folder pilihan pengguna sendiri)
    else:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))


def open_path(path: str):
    """Buka file/folder dengan aplikasi bawaannya, tanpa menahan thread GUI."""
    run(_open, path, what=f"buka {path}")
