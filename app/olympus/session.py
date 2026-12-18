"""Windows mengakhiri sesi (mati, mulai ulang, keluar akun).

Windows mengirim WM_QUERYENDSESSION (sesi AKAN berakhir, masih bisa dibatalkan, mis. ada
file belum disimpan) lalu WM_ENDSESSION (wParam TRUE: pasti berakhir; FALSE: dibatalkan).
Setelah WM_ENDSESSION, Windows bisa menghentikan proses kapan saja (kode 1073807364), jadi
hal terpenting dikerjakan saat itu juga, paling awal: kembalikan taskbar asli.

Saat baru WM_QUERYENDSESSION, Olympus hanya mencatat. Kalau taskbar asli dikembalikan di
situ lalu pengguna membatalkan, taskbar asli malah muncul di samping pulau Olympus.
"""
from __future__ import annotations

import ctypes
import logging
import time
from pathlib import Path

from PySide6.QtCore import QAbstractNativeEventFilter

log = logging.getLogger("olympus.session")

WM_QUERYENDSESSION = 0x0011
WM_ENDSESSION = 0x0016
MARK = "session-end"     # dibaca boot.pyw: berhenti karena sesi berakhir bukan kegagalan


class MSG(ctypes.Structure):
    _fields_ = [("hwnd", ctypes.c_void_p), ("message", ctypes.c_uint32),
                ("wParam", ctypes.c_size_t), ("lParam", ctypes.c_ssize_t),
                ("time", ctypes.c_uint32), ("pt_x", ctypes.c_long), ("pt_y", ctypes.c_long)]


def classify(message: int, wparam: int) -> str | None:
    if message == WM_QUERYENDSESSION:
        return "akan"
    if message == WM_ENDSESSION:
        return "berakhir" if wparam else "batal"
    return None


class SessionEndFilter(QAbstractNativeEventFilter):
    def __init__(self, on_end, state_dir: Path | None = None):
        super().__init__()
        self.on_end = on_end
        self.state_dir = Path(state_dir) if state_dir else None
        self.ended = False
        self._asked = False

    def handle(self, message: int, wparam: int):
        kind = classify(message, wparam)
        if kind == "akan":
            if not self._asked:
                self._asked = True
                log.info("Windows: sesi akan berakhir (belum pasti); menunggu")
        elif kind == "batal":
            if self._asked:
                log.info("Windows: mati/keluar akun dibatalkan; Olympus tetap berjalan")
            self._asked = False
        elif kind == "berakhir" and not self.ended:
            self.ended = True
            t0 = time.monotonic()
            self._mark()
            try:
                self.on_end()
            except Exception:
                log.exception("beres-beres saat sesi berakhir gagal")
            log.info("Windows: sesi berakhir; beres-beres selesai dalam %.0f ms",
                     (time.monotonic() - t0) * 1000)

    def _mark(self):
        if self.state_dir is None:
            return
        try:
            (self.state_dir / MARK).write_text(time.strftime("%Y-%m-%d %H:%M:%S"), encoding="utf-8")
        except OSError:
            pass

    def app_closing(self):
        """Dipanggil setelah event loop selesai. Qt sendiri menutup aplikasi saat WM_ENDSESSION
        (TRUE); kalau sebelumnya Windows bertanya (commitDataRequest), berarti sesi berakhir."""
        if self._asked and not self.ended:
            self.ended = True
            self._mark()
            log.info("Windows: sesi berakhir (aplikasi ditutup oleh Windows)")

    def nativeEventFilter(self, event_type, message):
        et = event_type.data() if hasattr(event_type, "data") else bytes(event_type)
        if et == b"windows_generic_MSG" and message:
            try:
                m = MSG.from_address(int(message))
                if m.message in (WM_QUERYENDSESSION, WM_ENDSESSION):
                    self.handle(m.message, m.wParam)
            except Exception:
                log.exception("pesan sesi Windows gagal dibaca")
        return False, 0
