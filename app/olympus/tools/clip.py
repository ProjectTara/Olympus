"""Riwayat clipboard (teks saja), hanya di memori.

Privasi:
- Tidak pernah ditulis ke disk atau ke log.
- Isi yang ditandai password manager sebagai rahasia dilewati
  (format clipboard ExcludeClipboardContentFromMonitorProcessing, atau
  CanIncludeInClipboardHistory = 0). Pemeriksaan format ada di halaman Clip (Qt).
- Item kedaluwarsa otomatis setelah MAX_AGE_S.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

MAX_ITEMS = 30
MAX_CHARS = 100_000
MAX_AGE_S = 8 * 3600

SECRET_FORMATS = ("ExcludeClipboardContentFromMonitorProcessing", "Clipboard Viewer Ignore")


def is_secret_formats(formats: list[str]) -> bool:
    """True kalau daftar format MIME clipboard menandai isi rahasia."""
    for f in formats:
        if any(s in f for s in SECRET_FORMATS):
            return True
    return False


@dataclass
class ClipItem:
    text: str
    at: float

    def preview(self, width: int = 80) -> str:
        one_line = " ".join(self.text.split())
        return one_line if len(one_line) <= width else one_line[: width - 1] + "…"


class ClipModel:
    def __init__(self, clock=time.time):
        self._clock = clock
        self.items: list[ClipItem] = []

    def add(self, text: str) -> bool:
        """Tambah di atas. Duplikat dipindah ke atas. False kalau diabaikan."""
        if not text or not text.strip() or len(text) > MAX_CHARS:
            return False
        self.items = [i for i in self.items if i.text != text]
        self.items.insert(0, ClipItem(text, self._clock()))
        del self.items[MAX_ITEMS:]
        return True

    def expire(self):
        cutoff = self._clock() - MAX_AGE_S
        self.items = [i for i in self.items if i.at >= cutoff]

    def remove(self, index: int):
        if 0 <= index < len(self.items):
            del self.items[index]

    def clear(self):
        self.items = []
