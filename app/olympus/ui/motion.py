"""Animasi bersama: durasi, kurva, nilai yang bergerak halus, dan buka/tutup jendela.

Aturan (panduan UI/UX):
- Masuk melambat di akhir (out-cubic), keluar mempercepat (in-cubic) dan lebih singkat
  (sekitar 70% durasi masuk).
- Semua animasi bisa disela: target baru meneruskan dari posisi sekarang, tidak melompat.
- Kalau animasi dimatikan (Windows "Efek animasi" mati, atau OLYMPUS_ANIMASI=0), nilai
  langsung di tujuan.
"""
from __future__ import annotations

import time
from typing import Callable

from PySide6.QtCore import QObject, QPoint, QTimer, QVariantAnimation, QEasingCurve
from PySide6.QtWidgets import QWidget

from . import theme

ENTER_MS = 200
EXIT_MS = 140
HOVER_MS = 120
REFLOW_MS = 180
FRAME_MS = 16


def out_cubic(x: float) -> float:
    return 1 - (1 - x) ** 3


def in_cubic(x: float) -> float:
    return x ** 3


class Tweens(QObject):
    """Kumpulan nilai bernama yang bergerak ke targetnya. Dipakai di paintEvent:

        x = tw.to("ikon:chrome", target_x, REFLOW_MS)

    Panggilan pertama untuk sebuah nama langsung memberi target (tanpa animasi). Selama ada
    yang bergerak, `on_frame` dipanggil tiap frame (biasanya widget.update)."""

    def __init__(self, on_frame: Callable[[], None], parent=None,
                 enabled: Callable[[], bool] = theme.animations_enabled, clock=time.monotonic):
        super().__init__(parent)
        self.on_frame, self.enabled, self.clock = on_frame, enabled, clock
        self._v: dict[str, list] = {}       # nama -> [mulai, tujuan, t0, durasi, kurva]
        self._timer = QTimer(self, interval=FRAME_MS)
        self._timer.timeout.connect(self._tick)

    def _now_value(self, rec, now) -> float:
        start, end, t0, dur, ease = rec
        if dur <= 0 or now >= t0 + dur:
            return end
        return start + (end - start) * ease(max(0.0, (now - t0) / dur))

    def get(self, name: str, default: float = 0.0) -> float:
        rec = self._v.get(name)
        return default if rec is None else self._now_value(rec, self.clock())

    def jump(self, name: str, value: float):
        self._v[name] = [value, value, 0.0, 0.0, out_cubic]

    def to(self, name: str, target: float, ms: int, ease=out_cubic) -> float:
        rec = self._v.get(name)
        now = self.clock()
        if rec is None:
            self.jump(name, target)
            return target
        if rec[1] != target:
            cur = self._now_value(rec, now)
            if not self.enabled() or ms <= 0:
                self.jump(name, target)
                return target
            self._v[name] = [cur, target, now, ms / 1000, ease]
            if not self._timer.isActive():
                self._timer.start()
        return self._now_value(self._v[name], now)

    def forget(self, keep: set[str]):
        for name in [n for n in self._v if n not in keep]:
            del self._v[name]

    def moving(self) -> bool:
        now = self.clock()
        return any(dur > 0 and now < t0 + dur for _s, _e, t0, dur, _k in self._v.values())

    def _tick(self):
        self.on_frame()
        if not self.moving():
            self._timer.stop()
            self.on_frame()                 # frame terakhir tepat di tujuan


class WindowMotion(QObject):
    """Buka/tutup jendela level atas: naik sambil memudar saat dibuka, turun sambil memudar
    (lebih cepat) saat ditutup. `fade=False` untuk jendela yang tidak boleh berlapis
    (thumbnail DWM tidak digambar di jendela berlapis): hanya bergeser."""

    def __init__(self, w: QWidget, dy: int = 12, fade: bool = True):
        super().__init__(w)
        self.w, self.dy, self.fade = w, dy, fade
        self._home = QPoint()
        self._closing = False
        self._done: Callable[[], None] | None = None
        self._anim = QVariantAnimation(self)
        self._anim.valueChanged.connect(self._apply)
        self._anim.finished.connect(self._finished)

    @property
    def closing(self) -> bool:
        return self._closing and self._anim.state() == QVariantAnimation.Running

    def show_at(self, pos: QPoint):
        """Tampilkan di `pos` (posisi akhir) dengan animasi masuk."""
        self._home = QPoint(pos)
        self._closing = False
        self._done = None
        if not theme.animations_enabled():
            self._anim.stop()
            self.w.move(pos)
            if self.fade:
                self.w.setWindowOpacity(1.0)
            self.w.show()
            return
        start = self._progress() if self._anim.state() == QVariantAnimation.Running else 0.0
        self._anim.stop()
        self._run(start, 1.0, ENTER_MS, QEasingCurve.OutCubic)
        self._apply(start)
        self.w.show()
        self._anim.start()

    def hide(self, done: Callable[[], None] | None = None):
        """Tutup dengan animasi keluar, lalu hide() dan `done`."""
        if not self.w.isVisible():
            if done:
                done()
            return
        if not theme.animations_enabled():
            self._anim.stop()
            self.w.hide()
            if done:
                done()
            return
        start = self._progress() if self._anim.state() == QVariantAnimation.Running else 1.0
        self._anim.stop()
        self._closing, self._done = True, done
        self._run(start, 0.0, EXIT_MS, QEasingCurve.InCubic)
        self._anim.start()

    def _progress(self) -> float:
        v = self._anim.currentValue()
        return float(v) if v is not None else 1.0

    def _run(self, a: float, b: float, ms: int, curve):
        self._anim.setStartValue(float(a))
        self._anim.setEndValue(float(b))
        self._anim.setDuration(max(1, round(ms * abs(b - a))))
        self._anim.setEasingCurve(curve)

    def _apply(self, k):
        k = float(k)
        self.w.move(self._home.x(), self._home.y() + round(self.dy * (1 - k)))
        if self.fade:
            self.w.setWindowOpacity(max(0.0, min(1.0, k)))

    def _finished(self):
        if self._closing:
            self._closing = False
            self.w.hide()
            if self.fade:
                self.w.setWindowOpacity(1.0)
            self.w.move(self._home)
            done, self._done = self._done, None
            if done:
                done()
