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


class SessionWindow:
    """Jendela tersembunyi milik Olympus sendiri yang menerima WM_QUERYENDSESSION dan
    WM_ENDSESSION LANGSUNG di window procedure-nya.

    Qt menangani dua pesan itu sebelum native event filter (filter tidak pernah melihatnya)
    lalu menutup aplikasi SETELAH menjawab WM_ENDSESSION, padahal sesudah jawaban itu
    Windows boleh langsung menghentikan proses (laporan 19 Des 2026: taskbar asli tidak
    sempat dikembalikan). Di sini beres-beres selesai SEBELUM WM_ENDSESSION dijawab.
    Jendela biasa (bukan HWND_MESSAGE): jendela khusus pesan tidak menerima pesan sesi."""

    def __init__(self, handler: "SessionEndFilter"):
        import sys
        self.handler = handler
        self.hwnd = None
        if sys.platform != "win32":
            return
        from ctypes import wintypes as wt
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        LRESULT = ctypes.c_ssize_t
        WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
        user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
        user32.DefWindowProcW.restype = LRESULT

        class WNDCLASSW(ctypes.Structure):
            _fields_ = [("style", wt.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                        ("cbWndExtra", ctypes.c_int), ("hInstance", wt.HINSTANCE), ("hIcon", wt.HICON),
                        ("hCursor", wt.HANDLE), ("hbrBackground", wt.HBRUSH),
                        ("lpszMenuName", wt.LPCWSTR), ("lpszClassName", wt.LPCWSTR)]

        def proc(hwnd, msg, wparam, lparam):
            if msg in (WM_QUERYENDSESSION, WM_ENDSESSION):
                try:
                    self.handler.handle(msg, wparam)
                except Exception:
                    log.exception("pesan sesi gagal ditangani")
                return 1 if msg == WM_QUERYENDSESSION else 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        self._proc = WNDPROC(proc)            # simpan: jangan sampai dibersihkan GC
        # restype WAJIB: tanpa itu ctypes memotong handle 64-bit ke 32-bit, dan Windows lalu
        # membaca alamat modul yang salah (pratinjau.48: "access violation" di crash.log).
        kernel32.GetModuleHandleW.restype = wt.HMODULE
        kernel32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
        hinst = kernel32.GetModuleHandleW(None)
        self._hinst = hinst
        wc = WNDCLASSW()
        wc.lpfnWndProc = self._proc
        wc.hInstance = hinst
        wc.lpszClassName = "OlympusSesiWindows"
        user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
        if not user32.RegisterClassW(ctypes.byref(wc)) and ctypes.get_last_error() != 1410:
            log.warning("kelas jendela sesi gagal didaftarkan (%d)", ctypes.get_last_error())
            return
        user32.CreateWindowExW.restype = wt.HWND
        user32.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int,
                                           ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HWND,
                                           wt.HMENU, wt.HINSTANCE, wt.LPVOID]
        WS_POPUP, WS_EX_TOOLWINDOW = 0x80000000, 0x00000080
        self.hwnd = user32.CreateWindowExW(WS_EX_TOOLWINDOW, "OlympusSesiWindows", "Olympus sesi",
                                           WS_POPUP, 0, 0, 0, 0, None, None, hinst, None)
        if not self.hwnd:
            log.warning("jendela sesi gagal dibuat (%d)", ctypes.get_last_error())
        self._user32 = user32

    def close(self):
        if self.hwnd:
            self._user32.DestroyWindow(self.hwnd)
            self.hwnd = None
