"""Jendela notch di tengah atas layar: notch kecil + kartu media.

Semua isi digambar dengan QPainter (tanpa widget anak), supaya animasi ukuran
mulus dan jendela selalu persis sebesar bentuk notch. Area di luar bentuk
tidak menghalangi klik ke aplikasi lain.

Status:
  expand  0..1   notch kecil -> kartu media (hover atau klik)
  yield_  0..1   normal -> garis tipis (mode Mengalah)
  mode           normal / mengalah / sembunyi (dari avoid.py)
"""
from __future__ import annotations

import logging
import math
import time

from PySide6.QtCore import (QEasingCurve, QObject, QPointF, QRectF, Qt, QTimer,
                            QVariantAnimation, Signal)
from PySide6.QtGui import (QColor, QCursor, QFont, QFontMetrics, QGuiApplication, QPainter,
                           QPainterPath, QPixmap)
from PySide6.QtWidgets import QWidget

from ..media.backend import MediaBackend
from ..media.model import MediaState, format_time
from . import avoid
from .geometry import COMPACT, expanded_buttons, hit_button, notch_shape

log = logging.getLogger("olympus.notch")

HOVER_OPEN_MS = 160
HOVER_CLOSE_MS = 450
HOT_ZONE_DWELL_S = 0.30
PEEK_LEAVE_S = 0.45
ANIM_MS = 220

FG = QColor("#f2f2f7")
FG_DIM = QColor("#9a9db5")
ACCENT = QColor("#ff8a5c")
LIP_COLOR = QColor(120, 126, 150)


class _Bridge(QObject):
    state = Signal(object)


def _font(size: float, bold: bool = False) -> QFont:
    f = QFont()
    f.setFamilies(["Segoe UI Variable Text", "Segoe UI", "Inter", "Roboto", "sans-serif"])
    f.setPointSizeF(size)
    f.setWeight(QFont.DemiBold if bold else QFont.Normal)
    return f


class NotchWindow(QWidget):
    def __init__(self, backend: MediaBackend, behavior: str = avoid.YIELD, screen=None):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.setWindowTitle("Olympus Notch")

        self.backend = backend
        self.behavior = behavior          # "mengalah" atau "selalu_di_atas"
        self._screen = screen or QGuiApplication.primaryScreen()
        self.state: MediaState | None = None
        self._art: QPixmap | None = None
        self._art_bytes: bytes | None = None
        self.expand = 0.0
        self.yield_ = 0.0
        self.mode = avoid.NORMAL
        self.peek = False
        self._pressed: str | None = None
        self._hot_since: float | None = None
        self._away_since: float | None = None
        self._avoider = None
        self._started = False
        self.enabled = True

        self._bridge = _Bridge()
        self._bridge.state.connect(self._on_state)

        self._anim_expand = self._make_anim("expand")
        self._anim_yield = self._make_anim("yield_")

        self._open_timer = QTimer(self, singleShot=True, interval=HOVER_OPEN_MS)
        self._open_timer.timeout.connect(lambda: self.set_expanded(True))
        self._close_timer = QTimer(self, singleShot=True, interval=HOVER_CLOSE_MS)
        self._close_timer.timeout.connect(lambda: self.set_expanded(False))
        self._tick = QTimer(self, interval=60)       # equalizer + progres
        self._tick.timeout.connect(self._on_tick)
        self._hot = QTimer(self, interval=50)        # zona panas saat Mengalah
        self._hot.timeout.connect(self._poll_hot_zone)
        self._debounce = QTimer(self, singleShot=True, interval=80)
        self._debounced = None
        self._debounce.timeout.connect(lambda: self._debounced and self._debounced())

        self._relayout()

    # ------------------------------------------------------------ siklus hidup
    def start(self):
        if self._started:
            return
        self._started = True
        if self.enabled:
            self.show()
        self.backend.start(self._bridge.state.emit)  # dipanggil dari thread backend
        if avoid.WinAvoider is not None:
            self._avoider = avoid.WinAvoider(int(self.winId()), self.normal_rect_physical,
                                             self.set_mode, self._schedule)

    def shutdown(self):
        if self._avoider:
            self._avoider.close()
            self._avoider = None
        self.backend.stop()
        self.hide()

    def set_enabled(self, on: bool):
        """Tampilkan/sembunyikan notch dari menu tray (backend tetap berjalan)."""
        self.enabled = on
        if not on:
            self.set_expanded(False)
            self.hide()
        elif self.mode != avoid.HIDDEN:
            self.show()
            self._relayout()
        self._update_timers()

    def _schedule(self, fn):
        self._debounced = fn
        self._debounce.start()

    # ------------------------------------------------------------ animasi
    def _make_anim(self, attr: str) -> QVariantAnimation:
        a = QVariantAnimation(self)
        a.setDuration(ANIM_MS)
        a.setEasingCurve(QEasingCurve.OutCubic)

        def apply(v, attr=attr):
            setattr(self, attr, float(v))
            self._relayout()
        a.valueChanged.connect(apply)
        return a

    def _animate(self, anim: QVariantAnimation, current: float, target: float):
        anim.stop()
        if abs(current - target) < 1e-3:
            return
        anim.setStartValue(current)
        anim.setEndValue(target)
        anim.start()

    def set_expanded(self, on: bool):
        if on and self.state is None:
            on = False
        self._animate(self._anim_expand, self.expand, 1.0 if on else 0.0)
        self._update_timers()

    def _target_yield(self) -> float:
        return 1.0 if (self.mode == avoid.YIELD and not self.peek) else 0.0

    def set_mode(self, mode: str):
        if self.behavior == "selalu_di_atas" and mode == avoid.YIELD:
            mode = avoid.NORMAL
        if mode == self.mode:
            return
        log.info("mode notch: %s", mode)
        self.mode = mode
        self.peek = False
        self._hot_since = self._away_since = None
        if mode == avoid.HIDDEN:
            self.set_expanded(False)
            self.hide()
        elif not self.isVisible() and self.enabled:
            self.show()
        self._animate(self._anim_yield, self.yield_, self._target_yield())
        self._apply_click_through()
        self._update_timers()

    def set_behavior(self, behavior: str):
        self.behavior = behavior
        if self._avoider:
            self._avoider.mode = None  # paksa hitung ulang
            self._avoider.check()
        elif behavior == "selalu_di_atas":
            self.set_mode(avoid.NORMAL)

    def _apply_click_through(self):
        through = self.mode == avoid.YIELD and not self.peek and self.expand < 0.01
        handle = self.windowHandle()
        if handle is not None and bool(handle.flags() & Qt.WindowTransparentForInput) != through:
            handle.setFlag(Qt.WindowTransparentForInput, through)

    # ------------------------------------------------------------ geometri
    def shape(self):
        return notch_shape(self.state is not None, self.expand, self.yield_)

    def _relayout(self):
        s = self.shape()
        geo = self._screen.geometry()
        x = geo.x() + (geo.width() - s.width) // 2
        if (self.width(), self.height(), self.x(), self.y()) != (s.width, s.height, x, geo.y()):
            self.setGeometry(x, geo.y(), s.width, s.height)
        self.update()

    def normal_rect_physical(self):
        """Kotak notch kecil (bukan garis) dalam piksel fisik, untuk cek tabrakan."""
        geo, dpr = self._screen.geometry(), self._screen.devicePixelRatio()
        w, h = COMPACT
        left = geo.x() + (geo.width() - w) / 2
        return (round(left * dpr), round(geo.y() * dpr),
                round((left + w) * dpr), round((geo.y() + h) * dpr))

    # ------------------------------------------------------------ media
    def _on_state(self, state: MediaState | None):
        had = self.state is not None
        self.state = state
        if state is not None and state.art is not self._art_bytes:
            self._art_bytes = state.art
            pm = QPixmap()
            self._art = pm if state.art and pm.loadFromData(state.art) else None
        if state is None:
            self._art, self._art_bytes = None, None
            if self.expand > 0:
                self.set_expanded(False)
        if had != (state is not None):
            self._relayout()
        self._update_timers()
        self.update()

    def _update_timers(self):
        animating = self.state is not None and self.state.playing and self.isVisible()
        if animating and not self._tick.isActive():
            self._tick.start()
        elif not animating and self._tick.isActive():
            self._tick.stop()
        want_hot = self.mode == avoid.YIELD
        if want_hot and not self._hot.isActive():
            self._hot.start()
        elif not want_hot and self._hot.isActive():
            self._hot.stop()

    def _on_tick(self):
        self.update()

    # ------------------------------------------------------------ zona panas
    def _poll_hot_zone(self):
        """Saat Mengalah: kursor diam di tepi atas tengah memunculkan notch sementara."""
        pos = QCursor.pos()
        geo = self._screen.geometry()
        cx = geo.x() + geo.width() / 2
        now = time.monotonic()
        if not self.peek:
            in_zone = abs(pos.x() - cx) <= COMPACT[0] / 2 and pos.y() <= geo.y() + 2
            if in_zone:
                self._hot_since = self._hot_since or now
                if now - self._hot_since >= HOT_ZONE_DWELL_S:
                    self._set_peek(True)
            else:
                self._hot_since = None
        else:
            s = self.shape()
            margin = 24
            inside = (abs(pos.x() - cx) <= s.width / 2 + margin
                      and pos.y() <= geo.y() + s.height + margin)
            if inside:
                self._away_since = None
            else:
                self._away_since = self._away_since or now
                if now - self._away_since >= PEEK_LEAVE_S:
                    self._set_peek(False)

    def _set_peek(self, on: bool):
        self.peek = on
        self._hot_since = self._away_since = None
        if not on:
            self.set_expanded(False)
        self._animate(self._anim_yield, self.yield_, self._target_yield())
        self._apply_click_through()

    # ------------------------------------------------------------ mouse
    def enterEvent(self, e):
        self._close_timer.stop()
        if self.state is not None and self.expand < 1:
            self._open_timer.start()

    def leaveEvent(self, e):
        self._open_timer.stop()
        self._pressed = None
        if self.expand > 0:
            self._close_timer.start()

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        if self.expand > 0.95:
            self._pressed = hit_button(e.position().x(), e.position().y(),
                                       expanded_buttons(self.width()))
            self.update()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        if self.expand > 0.95:
            name = hit_button(e.position().x(), e.position().y(), expanded_buttons(self.width()))
            if name and name == self._pressed and self._enabled(name):
                self.backend.command(name)
            self._pressed = None
            self.update()
        elif self.state is not None:
            self._open_timer.stop()
            self.set_expanded(True)

    def _enabled(self, name: str) -> bool:
        s = self.state
        if s is None:
            return False
        return {"previous": s.can_prev, "next": s.can_next, "play_pause": s.can_play_pause}[name]

    # ------------------------------------------------------------ gambar
    def paintEvent(self, _e):
        s = self.shape()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        w, h, r = float(s.width), float(s.height), s.radius
        path.moveTo(0, 0)
        path.lineTo(w, 0)
        path.lineTo(w, h - r)
        path.quadTo(w, h, w - r, h)
        path.lineTo(r, h)
        path.quadTo(0, h, 0, h - r)
        path.closeSubpath()
        lip = self.yield_ * (1 - self.expand)
        body = QColor(0, 0, 0)
        if lip > 0:
            body = QColor(round(LIP_COLOR.red() * lip), round(LIP_COLOR.green() * lip),
                          round(LIP_COLOR.blue() * lip))
        p.fillPath(path, body)
        p.setClipPath(path)

        compact_alpha = (1 - self.expand) * (1 - min(1.0, self.yield_ * 2))
        if compact_alpha > 0.01:
            p.setOpacity(compact_alpha)
            self._paint_compact(p, s)
        if self.expand > 0.35:
            p.setOpacity(min(1.0, (self.expand - 0.35) / 0.65))
            self._paint_expanded(p, s)
        p.end()

    def _paint_art(self, p: QPainter, rect: QRectF, radius: float):
        clip = QPainterPath()
        clip.addRoundedRect(rect, radius, radius)
        p.save()
        p.setClipPath(clip, Qt.IntersectClip)
        if self._art is not None and not self._art.isNull():
            pm = self._art.scaled(round(rect.width() * 2), round(rect.height() * 2),
                                  Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            p.drawPixmap(rect, pm, QRectF(0, 0, pm.width(), pm.height()))
        else:
            p.fillRect(rect, QColor("#2a2d3e"))
            p.setPen(FG_DIM)
            p.setFont(_font(rect.height() * 0.42))
            p.drawText(rect, Qt.AlignCenter, "♪")
        p.restore()

    def _paint_compact(self, p: QPainter, s):
        if self.state is None:
            # tanpa media: titik kecil penanda notch
            p.setBrush(QColor("#2b2e3d"))
            p.setPen(Qt.NoPen)
            p.drawEllipse(QPointF(s.width - 18, s.height / 2), 3.5, 3.5)
            return
        size = s.height - 12
        self._paint_art(p, QRectF(12, 6, size, size), 6)
        # equalizer: diam saat jeda
        bars, bw, gap = 4, 3, 3
        x0 = s.width - 14 - bars * bw - (bars - 1) * gap
        base_y = s.height - 10
        t = time.monotonic()
        p.setPen(Qt.NoPen)
        p.setBrush(ACCENT if self.state.playing else FG_DIM)
        for i in range(bars):
            if self.state.playing:
                amp = 0.35 + 0.65 * abs(math.sin(t * 5.3 + i * 1.7))
            else:
                amp = 0.25
            bh = max(3.0, (s.height - 20) * amp)
            p.drawRoundedRect(QRectF(x0 + i * (bw + gap), base_y - bh, bw, bh), 1.5, 1.5)

    def _paint_expanded(self, p: QPainter, s):
        st = self.state
        if st is None:
            return
        self._paint_art(p, QRectF(16, 16, 64, 64), 12)
        buttons = expanded_buttons(s.width)
        text_x, text_right = 94, buttons.previous[0] - 12
        tw = max(10, text_right - text_x)

        p.setPen(FG)
        p.setFont(_font(11.5, bold=True))
        fm = QFontMetrics(p.font())
        p.drawText(QRectF(text_x, 18, tw, 22), Qt.AlignLeft | Qt.AlignVCenter,
                   fm.elidedText(st.title or "Tanpa judul", Qt.ElideRight, tw))
        p.setPen(FG_DIM)
        p.setFont(_font(9.5))
        fm = QFontMetrics(p.font())
        sub = " · ".join(x for x in (st.artist, st.source) if x)
        p.drawText(QRectF(text_x, 40, tw, 18), Qt.AlignLeft | Qt.AlignVCenter,
                   fm.elidedText(sub, Qt.ElideRight, tw))

        # tombol
        for name, (bx, by, bw, bh) in (("previous", buttons.previous),
                                       ("play_pause", buttons.play_pause),
                                       ("next", buttons.next)):
            self._paint_button(p, name, QRectF(bx, by, bw, bh))

        # progres
        bar = QRectF(text_x, 80, s.width - 18 - text_x, 4)
        prog = st.progress_at()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 40))
        p.drawRoundedRect(bar, 2, 2)
        if prog is not None:
            p.setBrush(FG)
            p.drawRoundedRect(QRectF(bar.x(), bar.y(), bar.width() * prog, bar.height()), 2, 2)
            p.setPen(FG_DIM)
            p.setFont(_font(8))
            p.drawText(QRectF(bar.x(), 86, 60, 14), Qt.AlignLeft | Qt.AlignVCenter,
                       format_time(st.position_at()))
            p.drawText(QRectF(bar.right() - 60, 86, 60, 14), Qt.AlignRight | Qt.AlignVCenter,
                       format_time(st.duration))
        elif st.playing:
            p.setPen(FG_DIM)
            p.setFont(_font(8))
            p.drawText(QRectF(bar.x(), 86, bar.width(), 14), Qt.AlignLeft | Qt.AlignVCenter,
                       "Sedang diputar")

    def _paint_button(self, p: QPainter, name: str, r: QRectF):
        enabled = self._enabled(name)
        primary = name == "play_pause"
        pressed = self._pressed == name
        p.setPen(Qt.NoPen)
        if primary:
            p.setBrush(QColor("#d9d9e3") if pressed else FG)
        else:
            p.setBrush(QColor(255, 255, 255, 46 if pressed else 22))
        p.drawEllipse(r)
        color = QColor("#0d0e14") if primary else QColor(FG)  # salinan: jangan ubah FG global
        if not enabled:
            color.setAlpha(90)
        p.setBrush(color)
        cx, cy, k = r.center().x(), r.center().y(), r.width() * 0.22
        path = QPainterPath()
        if name == "play_pause" and self.state and self.state.playing:
            p.drawRoundedRect(QRectF(cx - k * 0.9, cy - k, k * 0.62, 2 * k), 1.5, 1.5)
            p.drawRoundedRect(QRectF(cx + k * 0.28, cy - k, k * 0.62, 2 * k), 1.5, 1.5)
            return
        if name == "play_pause":
            path.moveTo(cx - k * 0.7, cy - k)
            path.lineTo(cx + k * 1.0, cy)
            path.lineTo(cx - k * 0.7, cy + k)
        elif name == "next":
            path.moveTo(cx - k, cy - k)
            path.lineTo(cx + k * 0.5, cy)
            path.lineTo(cx - k, cy + k)
            p.drawRect(QRectF(cx + k * 0.55, cy - k, k * 0.4, 2 * k))
        else:
            path.moveTo(cx + k, cy - k)
            path.lineTo(cx - k * 0.5, cy)
            path.lineTo(cx + k, cy + k)
            p.drawRect(QRectF(cx - k * 0.95, cy - k, k * 0.4, 2 * k))
        path.closeSubpath()
        p.drawPath(path)
