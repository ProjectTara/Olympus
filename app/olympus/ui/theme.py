"""Tema bersama: warna aksen (ikut Windows), warna dasar, dan apakah animasi dipakai.

Warna aksen dibaca dari HKCU\\Software\\Microsoft\\Windows\\DWM\\AccentColor (sama dengan
"Warna aksen" di Pengaturan Windows), lalu dicerahkan bila terlalu gelap untuk latar gelap
Olympus. Animasi mengikuti "Efek animasi" Windows (SPI_GETCLIENTAREAANIMATION); tes dan
pengguna bisa mematikannya dengan OLYMPUS_ANIMASI=0.

`Theme.poll()` dipanggil berkala (murah: satu nilai registri + satu panggilan API); sinyal
`changed` hanya dikirim kalau ada yang berubah.
"""
from __future__ import annotations

import logging
import os
import sys

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QColor

log = logging.getLogger("olympus.ui.theme")

FALLBACK_ACCENT = "#6f7dff"
POLL_MS = 5000

# Warna dasar (latar gelap). Status (hijau/merah/kuning) tetap semantik, tidak ikut aksen.
BG = QColor(22, 24, 36, 235)
BG_POPUP = QColor(24, 26, 38, 247)
BORDER = QColor(255, 255, 255, 26)
HOVER = QColor(255, 255, 255, 26)
FG = QColor("#f2f2f7")
FG_DIM = QColor("#9a9db5")


def abgr_to_color(value: int) -> QColor:
    """DWORD AccentColor Windows (0xAABBGGRR) ke QColor (alfa diabaikan)."""
    r, g, b = value & 0xFF, (value >> 8) & 0xFF, (value >> 16) & 0xFF
    return QColor(r, g, b)


def _luminance(c: QColor) -> float:
    def ch(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * ch(c.red()) + 0.7152 * ch(c.green()) + 0.0722 * ch(c.blue())


def contrast(a: QColor, b: QColor) -> float:
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def readable_on_dark(c: QColor, bg: QColor = QColor(22, 24, 36), minimum: float = 3.0) -> QColor:
    """Cerahkan warna (menuju putih) sampai kontrasnya dengan latar gelap >= minimum.
    Aksen Windows yang gelap (mis. biru tua) tetap terbaca di pulau dan menu."""
    out = QColor(c)
    for _ in range(20):
        if contrast(out, bg) >= minimum:
            break
        out = QColor(round(out.red() + (255 - out.red()) * 0.12),
                     round(out.green() + (255 - out.green()) * 0.12),
                     round(out.blue() + (255 - out.blue()) * 0.12))
    return out


def read_windows_accent() -> QColor | None:
    if sys.platform != "win32":
        return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\DWM") as k:
            value, _ = winreg.QueryValueEx(k, "AccentColor")
        return abgr_to_color(int(value) & 0xFFFFFFFF)
    except OSError:
        return None


def read_windows_animations() -> bool:
    if os.environ.get("OLYMPUS_ANIMASI", "").strip() == "0":
        return False
    if sys.platform != "win32":
        return True
    import ctypes
    SPI_GETCLIENTAREAANIMATION = 0x1042
    on = ctypes.c_int(1)
    try:
        if ctypes.windll.user32.SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(on), 0):
            return bool(on.value)
    except OSError:
        pass
    return True


class Theme(QObject):
    changed = Signal()

    def __init__(self, read_accent=read_windows_accent, read_animations=read_windows_animations):
        super().__init__()
        self._read_accent, self._read_animations = read_accent, read_animations
        self.accent = QColor(FALLBACK_ACCENT)
        self.animations = True
        self._timer: QTimer | None = None
        self.poll(emit=False)

    def poll(self, emit: bool = True) -> bool:
        raw = self._read_accent()
        accent = readable_on_dark(raw) if raw is not None else QColor(FALLBACK_ACCENT)
        anim = self._read_animations()
        if accent == self.accent and anim == self.animations:
            return False
        self.accent, self.animations = accent, anim
        log.info("tema: aksen %s, animasi %s", accent.name(), "nyala" if anim else "mati")
        if emit:
            self.changed.emit()
        return True

    def start(self):
        if self._timer is None:
            self._timer = QTimer(self, interval=POLL_MS)
            self._timer.timeout.connect(self.poll)
            self._timer.start()


_theme: Theme | None = None


def current() -> Theme:
    global _theme
    if _theme is None:
        _theme = Theme()
    return _theme


def accent() -> QColor:
    return QColor(current().accent)


def accent_alpha(alpha: int) -> QColor:
    c = accent()
    c.setAlpha(alpha)
    return c


def on_accent() -> QColor:
    """Warna teks di atas latar aksen: hitam atau putih, yang kontrasnya lebih tinggi."""
    a = accent()
    # Putih seperti tombol Windows selama cukup terbaca (>= 3:1, teks tombol tebal);
    # aksen yang sangat cerah (kuning, hijau muda) memakai teks gelap.
    return QColor("#ffffff") if contrast(a, QColor("#ffffff")) >= 3.0 else QColor("#0d0e14")


def animations_enabled() -> bool:
    return current().animations
