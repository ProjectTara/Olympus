"""Menyembunyikan taskbar Windows asli dengan aman, dan selalu bisa mengembalikannya.

Yang diubah:
  1. Pengaturan "sembunyikan taskbar otomatis" dinyalakan, supaya ruang taskbar asli
     dilepas (jendela yang dimaksimalkan bisa memakai tinggi penuh di atas pulau).
  2. Jendela taskbar disembunyikan (ShowWindow SW_HIDE), supaya tidak muncul saat
     kursor menyentuh tepi bawah.

Nilai asli pengaturan (1) dicatat di state/taskbar.json SEBELUM diubah. File itu
dibaca lagi untuk pemulihan oleh:
  - aplikasi ini saat keluar normal atau lewat pintasan darurat Ctrl+Alt+Shift+T,
  - peluncur setiap kali aplikasi berhenti (termasuk crash),
  - boot saat Olympus dijalankan berikutnya (kalau peluncur juga mati),
  - installer/uninstaller (boot.pyw --restore-taskbar).
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

from . import winapi

log = logging.getLogger("olympus.shell.taskbar")

STATE_FILE = "taskbar.json"


class NativeTaskbar:
    def __init__(self, state_dir: Path | None, api=winapi, primary_only: bool = True):
        self.state_dir = Path(state_dir) if state_dir else None
        self.api = api
        self.primary_only = primary_only   # False: taskbar di monitor lain juga disembunyikan
        self.active = False
        self.peeking = False
        self.forced = False
        self.original: bool | None = None

    @property
    def _file(self) -> Path | None:
        return self.state_dir / STATE_FILE if self.state_dir else None

    def _read(self) -> dict | None:
        try:
            return json.loads(self._file.read_text(encoding="utf-8")) if self._file else None
        except (FileNotFoundError, ValueError):
            return None

    def take_over(self):
        saved = self._read()
        # Kalau file masih ada (crash sebelumnya), nilai aslinya ada di file, bukan di Windows.
        original = saved["autohide_original"] if saved and "autohide_original" in saved \
            else self.api.get_autohide()
        if self._file:
            from olympus_launcher.state import atomic_write_text
            atomic_write_text(self._file, json.dumps({"active": True, "autohide_original": original}))
        if not original:
            self.api.set_autohide(True)
        self.api.set_native_taskbar_visible(False, primary_only=self.primary_only)
        self.active = True
        self.peeking = False
        self.forced = False
        self.original = original
        log.info("taskbar asli disembunyikan (autohide asli: %s)", original)

    def ensure_hidden(self):
        """Explorer kadang memunculkan taskbar lagi (mis. setelah tombol Win)."""
        if self.active and not self.peeking and self.api.native_taskbar_visible(self.primary_only):
            self.api.set_native_taskbar_visible(False, primary_only=self.primary_only)
        if self.active and self._file and not self._file.exists():
            # Dihapus proses lain (boot lama yang dibuka dua kali): tulis ulang supaya nilai
            # autohide asli pengguna tetap bisa dipulihkan.
            from olympus_launcher.state import atomic_write_text
            atomic_write_text(self._file, json.dumps({"active": True,
                                                      "autohide_original": self.original}))

    def peek(self, on: bool):
        """Tampilkan taskbar asli monitor utama sementara (tombol ^) untuk ikon tray aplikasi
        lain. Autohide TIDAK diubah: taskbar naik karena Win+B memberinya fokus, menimpa
        pulau sebentar tanpa mengubah ruang layar (jendela tidak bergeser). Kalau cara itu
        gagal, ShellManager memanggil force_reveal()."""
        if not self.active or on == self.peeking:
            return
        self.peeking = on
        if on:
            self.api.set_native_taskbar_visible(True, primary_only=True)
            return
        if self.forced:
            self.api.set_autohide(True)
            self.forced = False
        self.api.set_native_taskbar_visible(False, primary_only=True)

    def force_reveal(self):
        """Cadangan: matikan autohide sementara. Taskbar pasti terlihat, tetapi Windows
        mengatur ulang ruang layar (jendela yang dimaksimalkan bergeser ~48 px)."""
        if self.active and self.peeking and not self.forced:
            self.forced = True
            self.api.set_autohide(False)
            self.api.set_native_taskbar_visible(True, primary_only=True)
            log.info("taskbar asli tidak naik lewat Win+B; autohide dimatikan sementara")

    def release(self):
        saved = self._read()
        self.api.set_native_taskbar_visible(True, primary_only=False)   # selalu semua monitor
        original = saved.get("autohide_original") if isinstance(saved, dict) else None
        if isinstance(original, bool):
            self.api.set_autohide(original)   # juga "nyala": tombol ^ bisa mematikannya sementara
        if self._file:
            self._file.unlink(missing_ok=True)
        self.active = False
        self.peeking = False
        self.forced = False
        log.info("taskbar asli dipulihkan")
