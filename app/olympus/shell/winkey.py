"""Opsi: tombol Win di keyboard membuka Menu Mulai Olympus (mati secara bawaan).

Tanpa opsi ini, menekan Win membuka Start Windows, dan Start Windows selalu
memunculkan taskbar asli (lalu disembunyikan lagi dalam 1 detik: terlihat berkedip).

Cara kerja: hook keyboard tingkat rendah (WH_KEYBOARD_LL) di thread GUI.
  - Win ditekan lalu dilepas TANPA tombol lain di antaranya = "ketukan Win".
  - Sebelum pelepasan Win diteruskan, kirim tombol semu vk 0xE8 (tidak dipakai
    Windows). Windows menganggap Win dipakai sebagai kombinasi, jadi Start tidak
    terbuka. Teknik yang sama dipakai AutoHotkey ("menu mask").
  - Kombinasi (Win+E, Win+L, Win+Shift+S, ...) tidak diubah sama sekali.
  - Ketikan tidak dibaca, disimpan, atau dikirim ke mana pun; hanya kode tombol
    Win dan "ada tombol lain atau tidak" yang dilihat.

Kenapa mati secara bawaan: antivirus ketat bisa mencurigai hook keyboard, dan
kalau thread GUI sibuk, Windows bisa melepas hook secara diam-diam (Win kembali
membuka Start Windows; tidak ada yang rusak).
"""
from __future__ import annotations

import logging
import sys

from PySide6.QtCore import QObject, QTimer, Signal

log = logging.getLogger("olympus.shell.winkey")

VK_LWIN, VK_RWIN = 0x5B, 0x5C
VK_MASK = 0xE8                      # tidak dipakai Windows
WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x100, 0x101, 0x104, 0x105
LLKHF_INJECTED = 0x10
_KEEPALIVE: list = []               # callback ctypes tidak boleh dibuang selama proses hidup


class WinTapDetector:
    """Logika murni (dites di semua OS). feed() mengembalikan True saat pelepasan Win
    ini adalah ketukan tunggal (harus di-mask dan membuka Menu Mulai Olympus)."""

    def __init__(self):
        self.win_down = False
        self.combo = False

    def feed(self, vk: int, down: bool, injected: bool = False) -> bool:
        if injected:
            return False
        is_win = vk in (VK_LWIN, VK_RWIN)
        if down:
            if is_win:
                if not self.win_down:        # tahan Win = auto-repeat: abaikan
                    self.win_down, self.combo = True, False
            elif self.win_down:
                self.combo = True
            return False
        if is_win and self.win_down:
            tap = not self.combo
            self.win_down = self.combo = False
            return tap
        return False


class WinKeyHook(QObject):
    tapped = Signal()

    def __init__(self):
        super().__init__()
        self.detector = WinTapDetector()
        self._hook = None
        self._proc = None

    @property
    def installed(self) -> bool:
        return self._hook is not None

    def install(self) -> bool:
        if self._hook is not None or sys.platform != "win32":
            return self._hook is not None
        import ctypes
        from ctypes import wintypes as wt

        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32

        class KBDLLHOOKSTRUCT(ctypes.Structure):
            _fields_ = [("vkCode", wt.DWORD), ("scanCode", wt.DWORD), ("flags", wt.DWORD),
                        ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

        LRESULT = ctypes.c_ssize_t
        HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wt.WPARAM, wt.LPARAM)
        call_next = ctypes.WINFUNCTYPE(LRESULT, wt.HHOOK, ctypes.c_int, wt.WPARAM, wt.LPARAM)(
            ("CallNextHookEx", user32))
        set_hook = ctypes.WINFUNCTYPE(wt.HHOOK, ctypes.c_int, HOOKPROC, wt.HINSTANCE, wt.DWORD)(
            ("SetWindowsHookExW", user32))
        keybd = ctypes.WINFUNCTYPE(None, wt.BYTE, wt.BYTE, wt.DWORD, ctypes.c_size_t)(
            ("keybd_event", user32))
        module = ctypes.WINFUNCTYPE(wt.HMODULE, wt.LPCWSTR)(("GetModuleHandleW", kernel32))

        def proc(code, wparam, lparam):
            try:
                if code == 0:
                    k = KBDLLHOOKSTRUCT.from_address(lparam)
                    down = wparam in (WM_KEYDOWN, WM_SYSKEYDOWN)
                    if self.detector.feed(k.vkCode, down, bool(k.flags & LLKHF_INJECTED)):
                        keybd(VK_MASK, 0, 0, 0)       # tombol semu: Start Windows tidak terbuka
                        keybd(VK_MASK, 0, 2, 0)
                        QTimer.singleShot(0, self.tapped.emit)
            except Exception:   # hook tidak boleh pernah melempar
                log.exception("hook tombol Win")
            return call_next(None, code, wparam, lparam)

        self._unhook = ctypes.WINFUNCTYPE(wt.BOOL, wt.HHOOK)(("UnhookWindowsHookEx", user32))
        self._proc = HOOKPROC(proc)
        _KEEPALIVE.append(self._proc)
        self._hook = set_hook(13, self._proc, module(None), 0)   # WH_KEYBOARD_LL
        if not self._hook:
            log.warning("hook tombol Win ditolak Windows (err %s)", ctypes.get_last_error())
            self._hook = None
            return False
        log.info("tombol Win membuka Menu Mulai Olympus")
        return True

    def uninstall(self):
        if self._hook is None:
            return
        self._unhook(self._hook)
        self._hook = None
        self.detector = WinTapDetector()
        log.info("hook tombol Win dilepas")
