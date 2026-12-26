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
BIG = (720, 320)        # notch besar bertab
LYRIC_CARD = (520, 196) # kartu media + 3 baris lirik
ISLAND_TOP = 9          # Dynamic Island: jarak dari tepi atas layar

# Notch kecil berlirik: sampul | lirik | equalizer, lebar mengikuti panjang baris.
ART_X, ART_PAD = 12, 6
EQ_W = 4 * 3 + 3 * 3    # 4 batang 3 px, celah 3 px
LYRIC_GAP = 10
LYRIC_TEXT_MAX = 380
LYRIC_MIN_W = 160

RADIUS_COMPACT = 17
RADIUS_EXPANDED = 30
RADIUS_LIP = 3


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def ease_out_cubic(t: float) -> float:
    t = min(1.0, max(0.0, t))
    return 1 - (1 - t) ** 3


def lyric_compact_width(text_w: float) -> float:
    """Lebar notch kecil yang memuat satu baris lirik selebar text_w."""
    art = COMPACT[1] - 2 * ART_PAD
    text_w = min(LYRIC_TEXT_MAX, max(0.0, text_w))
    return max(LYRIC_MIN_W, ART_X + art + LYRIC_GAP + text_w + LYRIC_GAP + EQ_W + 14)


@dataclass(frozen=True)
class Shape:
    width: int
    height: int
    radius: float
    top: int = 0            # jarak dari tepi atas layar (Dynamic Island)
    top_radius: float = 0.0  # sudut atas (0 = rata dengan tepi layar, bentuk notch)

    def contains(self, x: float, y: float) -> bool:
        return 0 <= x < self.width and 0 <= y < self.height


def notch_shape(has_media: bool, expand: float, yield_: float, live: float = 0.0,
                island: float = 0.0, lyric: float = 0.0, lyric_w: float = 0.0,
                card_lyric: float = 0.0) -> Shape:
    """Bentuk notch untuk kombinasi kemajuan animasi.

    expand: 0 = kecil, 1 = kartu terbuka (kartu media, atau kartu jam kalau tidak ada media).
    yield_: 0 = normal, 1 = garis tipis (hanya berlaku saat tidak terbuka).
    live:   0..1 = notch melebar untuk Live Activity (hanya saat tidak terbuka).
    island: 0 = notch (menempel di tepi atas), 1 = Dynamic Island (mengambang, bulat penuh).
    lyric:  0..1 = notch kecil memuat baris lirik selebar lyric_w (lihat lyric_compact_width).
    card_lyric: 0..1 = kartu media diperbesar untuk 3 baris lirik.
    """
    card = EXPANDED if has_media else CLOCK_CARD
    card_lyric = min(1.0, max(0.0, card_lyric)) if has_media else 0.0
    card = (lerp(card[0], LYRIC_CARD[0], card_lyric), lerp(card[1], LYRIC_CARD[1], card_lyric))
    expand = min(1.0, max(0.0, expand))
    yield_ = min(1.0, max(0.0, yield_)) * (1 - expand)
    base = COMPACT if has_media else IDLE
    lyric = min(1.0, max(0.0, lyric)) if has_media else 0.0
    if lyric > 0:
        base = (lerp(base[0], lyric_w, lyric), base[1])
    live = min(1.0, max(0.0, live))
    base = (lerp(base[0], max(base[0], LIVE[0]), live), lerp(base[1], max(base[1], LIVE[1]), live))
    w = lerp(base[0], card[0], expand)
    h = lerp(base[1], card[1], expand)
    r = lerp(RADIUS_COMPACT, RADIUS_EXPANDED, expand)
    w = lerp(w, LIP[0], yield_)
    h = lerp(h, LIP[1], yield_)
    r = lerp(r, RADIUS_LIP, yield_)
    # Island: sudut atas ikut membulat (kecil = pil, kartu = sudut 30 di keempat sisi).
    # Garis Mengalah tetap menempel di tepi atas.
    island = min(1.0, max(0.0, island))
    r = min(r, h / 2)
    top = round(ISLAND_TOP * island * (1 - yield_))
    return Shape(round(w), max(1, round(h)), r, top, r * island * (1 - yield_))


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
