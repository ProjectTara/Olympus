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
    "notch_aktif": True,
    "perilaku_notch": "mengalah",
    "jam_notch": "selalu",
    "jam_detik": False,
    "monitor_notch": "utama",
    "buka_kartu": "arahkan",
    "bentuk_notch": "notch",     # "notch" (menempel di tepi atas) atau "island" (mengambang)
    "lirik_lagu": True,
    "animasi_minimalkan": "scale",   # "scale" | "genie" | "bawaan" (Windows)          # lirik dari lrclib.net (judul/artis dikirim, tidak disimpan)
    "sudah_lihat_petunjuk": False,
    "live_activity": True,
    "riwayat_clip": True,
    "taskbar_aktif": False,
    "sudah_lihat_petunjuk_taskbar": False,
    "monitor_taskbar": "semua",
    "tombol_win_mulai": False,   # tombol Win di keyboard membuka Menu Mulai Olympus
    "ukuran_taskbar": "sedang",
    "posisi_ikon_taskbar": "tengah",
    "taskbar_sembunyi_otomatis": False,
    "jam_taskbar_detik": False,
    "ikut_pratinjau": False,     # Cek update juga melihat versi pratinjau bertanda tangan
    "kaca_buram": False,         # latar kaca buram (acrylic) di pulau taskbar dan Menu Mulai
}

# Nilai yang diizinkan untuk pengaturan berbentuk pilihan.
CHOICES: dict[str, tuple] = {
    "perilaku_notch": ("mengalah", "selalu_di_atas", "pesan_ruang"),
    "jam_notch": ("selalu", "tanpa_media", "mati"),
    "monitor_notch": ("utama", "semua"),
    "buka_kartu": ("arahkan", "klik"),
    "bentuk_notch": ("notch", "island"),
    "animasi_minimalkan": ("scale", "genie", "bawaan"),
    "monitor_taskbar": ("utama", "semua"),
    "ukuran_taskbar": ("kecil", "sedang", "besar"),
    "posisi_ikon_taskbar": ("tengah", "kiri"),
}


def _valid(key, value) -> bool:
    if type(value) is not type(DEFAULTS[key]):
        return False
    return key not in CHOICES or value in CHOICES[key]


class Config:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.values = dict(DEFAULTS)
        self.existed = False   # True kalau settings.json sudah ada saat dimuat (bukan pertama kali)

    def load(self) -> "Config":
        self.existed = self.path.exists()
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
            if _valid(key, value):
                self.values[key] = value
            else:
                log.warning("nilai '%s' tidak sah; memakai bawaan", key)
        return self

    def save(self):
        atomic_write_text(self.path, json.dumps(self.values, indent=2, ensure_ascii=False))

    def __getitem__(self, key):
        return self.values[key]

    def __setitem__(self, key, value):
        if key not in DEFAULTS or not _valid(key, value):
            raise KeyError(f"pengaturan tidak dikenal atau nilai salah: {key}")
        self.values[key] = value
