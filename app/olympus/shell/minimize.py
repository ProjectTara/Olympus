"""Animasi minimalkan seperti macOS: Scale atau Genie, ke ikon aplikasi di taskbar Olympus.

Windows menganimasikan jendela yang diminimalkan ke tombol taskbar Windows (yang disembunyikan
Olympus). Olympus menjawab pertanyaan posisi tombol itu (HSHELL_GETMINRECT, di islands.py);
akibatnya animasi bawaan Windows tinggal pudar sekejap. Animasi yang terlihat digambar di sini:

* Gambar jendela diambil langsung dari DWM (DwmRegisterThumbnail): gambar yang sama dengan
  pratinjau taskbar, tetap ada walau jendelanya sudah diminimalkan. Tanpa tangkapan layar.
* Gambar itu diletakkan di jendela kecil tanpa bingkai milik Olympus ("pita"), lalu pita
  digeser dan diperkecil tiap frame. Scale: satu pita. Genie: banyak pita horizontal yang
  masing-masing dipersempit, sehingga bersama-sama membentuk corong ke arah ikon.
* Pita tidak boleh jendela berlapis (DWM tidak menggambar thumbnail di jendela berlapis) dan
  selalu tepat seukuran gambarnya, jadi latar hitamnya tidak pernah terlihat.
* Pita dibuat dan ditampilkan sekali saat Olympus mulai, lalu menunggu di luar layar. Membuat
  dan menampilkan puluhan jendela saat jendela diminimalkan butuh ±0,2 detik: jendelanya
  sempat hilang lalu muncul lagi (berkedip) sebelum animasi berjalan.

Saat jendela dipulihkan tidak ada animasi: Windows langsung menampilkan jendela utuh, dan
Olympus tidak bisa menyembunyikan jendela aplikasi lain selama animasi berjalan.

Geometri (scale_rects, genie_strips) murni Python supaya bisa dites di luar Windows.
"""
from __future__ import annotations

import logging
import math
import os
import time

from PySide6.QtCore import QObject, QRect, Qt, QTimer
from PySide6.QtWidgets import QWidget

from . import winapi

log = logging.getLogger("olympus.shell.minimize")

EFFECTS = ("scale", "genie", "bawaan")
DURATION_MS = {"scale": 300, "genie": 450}
GENIE_STRIPS = 72          # lebih banyak pita = tepi corong lebih halus
OFFSCREEN = -32000         # pita yang tidak dipakai menunggu di luar layar (tetap tampil)
FRAME_MS = 15

Rect = tuple[int, int, int, int]            # (left, top, right, bottom), piksel fisik


def _smooth(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def _ease_in_out(t: float) -> float:
    t = min(1.0, max(0.0, t))
    return 4 * t * t * t if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


def scale_rects(src: Rect, dst: Rect, t: float) -> Rect:
    """Scale: jendela mengecil seragam sambil meluncur ke ikon (t 0..1)."""
    l0, t0, r0, b0 = src
    w0, h0 = r0 - l0, b0 - t0
    cx0, cy0 = (l0 + r0) / 2, (t0 + b0) / 2
    cx1, cy1 = (dst[0] + dst[2]) / 2, (dst[1] + dst[3]) / 2
    e = _ease_in_out(t)
    end = max(1.0, dst[3] - dst[1]) / max(1, h0)        # akhirnya setinggi ikon
    s = 1 + (end - 1) * e
    w, h = max(2.0, w0 * s), max(2.0, h0 * s)
    cx, cy = cx0 + (cx1 - cx0) * e, cy0 + (cy1 - cy0) * e
    return (round(cx - w / 2), round(cy - h / 2), round(cx + w / 2), round(cy + h / 2))


def genie_strips(src: Rect, dst: Rect, t: float, n: int = GENIE_STRIPS
                 ) -> list[tuple[Rect, tuple[float, float]] | None]:
    """Genie: tiap pita (bagian v0..v1 dari tinggi jendela) ke kotak tujuannya.

    Tahap 1 (t 0..0,45): sisi bawah jendela menyempit ke arah ikon (corong).
    Tahap 2 (t 0,3..1): isi tersedot turun ke ikon, pita bawah lebih dulu.
    None = pita sudah masuk ke ikon (tidak digambar)."""
    l0, t0, r0, b0 = src
    h0 = b0 - t0
    il, ir = dst[0], dst[2]
    iy = (dst[1] + dst[3]) / 2
    bend = _smooth(t / 0.45)
    slide = _smooth((t - 0.3) / 0.7)
    span = max(1.0, iy - t0)

    def ypos(v: float) -> float:
        y = t0 + v * h0
        s = _smooth(slide * 1.35 - (1 - v) * 0.35)
        return y + (iy - y) * s

    out: list[tuple[Rect, tuple[float, float]] | None] = []
    for k in range(n):
        v0, v1 = k / n, (k + 1) / n
        ya, yb = ypos(v0), ypos(v1)
        if yb - ya < 0.5:
            out.append(None)
            continue
        p = min(1.0, max(0.0, ((ya + yb) / 2 - t0) / span))
        f = bend * _smooth(p ** 0.8)
        left, right = l0 + (il - l0) * f, r0 + (ir - r0) * f
        if right - left < 1:
            out.append(None)
            continue
        out.append(((round(left), math.floor(ya), round(right), math.ceil(yb)), (v0, v1)))
    return out


class _Strip(QWidget):
    """Jendela kecil tanpa bingkai yang hanya memuat gambar DWM satu pita."""

    def __init__(self):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint
                         | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.thumb = None

    def paintEvent(self, _e):
        pass                                    # isinya digambar DWM


class Animator(QObject):
    """Satu animasi sekaligus; jendela pita dipakai ulang (dibuat sekali, maks GENIE_STRIPS)."""

    def __init__(self):
        super().__init__()
        self._pool: list[_Strip] = []
        self._active: list[_Strip] = []
        self._timer = QTimer(self, interval=FRAME_MS)
        self._timer.timeout.connect(self._frame)
        self._job = None

    def prewarm(self, count: int = GENIE_STRIPS):
        """Buat dan tampilkan pita di luar layar sekarang, bukan saat animasi dimulai."""
        while len(self._pool) < count:
            s = _Strip()
            s.setGeometry(QRect(OFFSCREEN, OFFSCREEN, 1, 1))
            s.show()
            self._pool.append(s)

    def _park(self, strips):
        winapi.move_windows([(int(s.winId()), OFFSCREEN, OFFSCREEN, 1, 1) for s in strips])

    @property
    def running(self) -> bool:
        return self._job is not None

    def start(self, hwnd: int, src: Rect, dst: Rect, effect: str) -> bool:
        if effect not in DURATION_MS or not winapi.IS_WINDOWS:
            return False
        if src[2] - src[0] < 40 or src[3] - src[1] < 40:
            return False
        self.stop()
        count = 1 if effect == "scale" else GENIE_STRIPS
        self.prewarm(count)
        from .thumbs import Thumbnail
        self._active = self._pool[:count]
        for s in self._active:
            s.winId()                           # hwnd ada sebelum didaftarkan ke DWM
            s.thumb = Thumbnail(int(s.winId()), hwnd)
        if self._active[0].thumb.handle is None:
            self.stop()
            return False
        self._job = {"hwnd": hwnd, "src": src, "dst": dst, "effect": effect,
                     "t0": time.monotonic(), "ms": DURATION_MS[effect],
                     "size": self._active[0].thumb.source_size()}
        self._frame()
        self._timer.start()
        return True

    def _frame(self):
        job = self._job
        if job is None:
            return
        t = (time.monotonic() - job["t0"]) * 1000 / job["ms"]
        if t >= 1.0:
            self.stop()
            return
        sw, sh = job["size"]
        if job["effect"] == "scale":
            plan = [(scale_rects(job["src"], job["dst"], t), (0.0, 1.0))]
        else:
            plan = genie_strips(job["src"], job["dst"], t, len(self._active))
        moves = []
        for strip, item in zip(self._active, plan):
            if item is None:                        # pita sudah masuk ikon: tunggu di luar layar
                moves.append((int(strip.winId()), OFFSCREEN, OFFSCREEN, 1, 1))
                continue
            (l, tp, r, b), (v0, v1) = item
            strip.thumb.place((0, 0, r - l, b - tp), (0, round(v0 * sh), sw, round(v1 * sh)))
            moves.append((int(strip.winId()), l, tp, r - l, b - tp))
        winapi.move_windows(moves)

    def stop(self):
        self._timer.stop()
        if self._active:
            self._park(self._active)
        for s in self._active:
            if s.thumb is not None:
                s.thumb.close()
                s.thumb = None
        self._active = []
        self._job = None

    def close(self):
        self.stop()
        for s in self._pool:
            s.close()
            s.deleteLater()
        self._pool = []


class MinimizeWatcher:
    """Menangkap jendela yang mulai diminimalkan (SetWinEventHook) dan menjalankan animasi.

    `target(hwnd) -> Rect | None`: kotak ikon tujuan (piksel fisik), dari pulau taskbar.
    `effect() -> str`: "scale", "genie", atau "bawaan" (Windows, tanpa animasi Olympus)."""

    def __init__(self, target, effect, animations_on):
        self.target, self.effect, self.animations_on = target, effect, animations_on
        self.animator = Animator()
        self._hook = None
        self._own_pid = os.getpid()
        if winapi.IS_WINDOWS:
            self._hook = winapi.hook_minimize_start(self._on_minimize)
            if not self._hook:
                log.warning("hook minimalkan tidak bisa dipasang; animasi Olympus mati")
            else:
                self.animator.prewarm()

    def _on_minimize(self, hwnd: int):
        try:
            effect = self.effect()
            if effect not in DURATION_MS or not self.animations_on():
                return
            if winapi.window_pid(hwnd) == self._own_pid:
                return
            dst = self.target(hwnd)
            src = winapi.restored_rect(hwnd)
            if dst is None or src is None:
                return
            self.animator.start(hwnd, src, dst, effect)
        except Exception:
            log.exception("animasi minimalkan gagal")

    def close(self):
        self.animator.close()
        if self._hook:
            winapi.unhook_win_event(self._hook)
            self._hook = None
