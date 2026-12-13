"""Ukuran dan bentuk notch. Murni Python supaya mudah dites.

Satuan: piksel logis Qt (sudah memperhitungkan skala DPI).
"""
from __future__ import annotations

from dataclasses import dataclass

IDLE = (180, 30)        # tidak ada media
COMPACT = (224, 34)     # ada media
EXPANDED = (440, 104)   # kartu media saat di-hover/diklik
CLOCK_CARD = (300, 84)  # kartu jam & tanggal saat tidak ada media
LIP = (150, 5)          # mode Mengalah: garis tipis
LIVE = (380, 34)        # Live Activity (charger, internet, VPN, timer)
BIG = (680, 300)        # notch besar bertab

RADIUS_COMPACT = 17
RADIUS_EXPANDED = 30
RADIUS_LIP = 3


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def ease_out_cubic(t: float) -> float:
    t = min(1.0, max(0.0, t))
    return 1 - (1 - t) ** 3


@dataclass(frozen=True)
class Shape:
    width: int
    height: int
    radius: float

    def contains(self, x: float, y: float) -> bool:
        return 0 <= x < self.width and 0 <= y < self.height


def notch_shape(has_media: bool, expand: float, yield_: float, live: float = 0.0) -> Shape:
    """Bentuk notch untuk kombinasi kemajuan animasi.

    expand: 0 = kecil, 1 = kartu terbuka (kartu media, atau kartu jam kalau tidak ada media).
    yield_: 0 = normal, 1 = garis tipis (hanya berlaku saat tidak terbuka).
    live:   0..1 = notch melebar untuk Live Activity (hanya saat tidak terbuka).
    """
    card = EXPANDED if has_media else CLOCK_CARD
    expand = min(1.0, max(0.0, expand))
    yield_ = min(1.0, max(0.0, yield_)) * (1 - expand)
    base = COMPACT if has_media else IDLE
    live = min(1.0, max(0.0, live))
    base = (lerp(base[0], max(base[0], LIVE[0]), live), lerp(base[1], max(base[1], LIVE[1]), live))
    w = lerp(base[0], card[0], expand)
    h = lerp(base[1], card[1], expand)
    r = lerp(RADIUS_COMPACT, RADIUS_EXPANDED, expand)
    w = lerp(w, LIP[0], yield_)
    h = lerp(h, LIP[1], yield_)
    r = lerp(r, RADIUS_LIP, yield_)
    return Shape(round(w), max(1, round(h)), min(r, h / 2))


def top_center(screen_x: int, screen_y: int, screen_w: int, width: int) -> tuple[int, int]:
    """Posisi kiri-atas jendela notch di tengah atas layar."""
    return screen_x + (screen_w - width) // 2, screen_y


@dataclass(frozen=True)
class ButtonLayout:
    previous: tuple[int, int, int, int]
    play_pause: tuple[int, int, int, int]
    next: tuple[int, int, int, int]


def expanded_buttons(width: int = EXPANDED[0]) -> ButtonLayout:
    """Kotak tombol (x, y, w, h) di kartu media yang terbuka, relatif ke jendela."""
    size, big, gap = 34, 42, 8
    cy = 40
    x_next = width - 18 - size
    x_play = x_next - gap - big
    x_prev = x_play - gap - size
    return ButtonLayout(
        previous=(x_prev, cy - size // 2, size, size),
        play_pause=(x_play, cy - big // 2, big, big),
        next=(x_next, cy - size // 2, size, size),
    )


def hit_button(x: float, y: float, layout: ButtonLayout) -> str | None:
    for name, (bx, by, bw, bh) in (("previous", layout.previous),
                                   ("play_pause", layout.play_pause),
                                   ("next", layout.next)):
        if bx <= x < bx + bw and by <= y < by + bh:
            return name
    return None
