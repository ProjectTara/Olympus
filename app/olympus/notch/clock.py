"""Format jam dan tanggal berbahasa Indonesia, tanpa bergantung pada locale Windows."""
from __future__ import annotations

from datetime import datetime

HARI = ("Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu")
BULAN = ("Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus",
         "September", "Oktober", "November", "Desember")

# Nilai pengaturan "jam_notch"
CLOCK_ALWAYS, CLOCK_IDLE, CLOCK_OFF = "selalu", "tanpa_media", "mati"


def format_clock(dt: datetime, seconds: bool = False) -> str:
    """'18.36' atau '18.36.05' (format 24 jam dengan titik, sesuai PUEBI)."""
    return dt.strftime("%H.%M.%S" if seconds else "%H.%M")


def format_date(dt: datetime, year: bool = True) -> str:
    """'Minggu, 13 Desember 2026'."""
    text = f"{HARI[dt.weekday()]}, {dt.day} {BULAN[dt.month - 1]}"
    return f"{text} {dt.year}" if year else text


def show_clock(mode: str, has_media: bool) -> bool:
    return mode == CLOCK_ALWAYS or (mode == CLOCK_IDLE and not has_media)


def ms_until_next_tick(dt: datetime, seconds: bool) -> int:
    """Milidetik sampai pergantian detik/menit berikutnya (supaya jam tidak telat)."""
    ms_into_second = dt.microsecond // 1000
    if seconds:
        return max(20, 1000 - ms_into_second)
    return max(20, (60 - dt.second) * 1000 - ms_into_second)
