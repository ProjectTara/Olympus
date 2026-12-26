"""Satu jendela notch di tengah atas SATU monitor: notch kecil, jam, kartu media/jam.

Semua isi digambar dengan QPainter (tanpa widget anak), supaya animasi ukuran
mulus dan jendela selalu persis sebesar bentuk notch. Area di luar bentuk
tidak menghalangi klik ke aplikasi lain.

Status:
  expand  0..1   notch kecil -> kartu (media, atau jam kalau tidak ada media)
  yield_  0..1   normal -> garis tipis (mode Mengalah)
  mode           normal / mengalah / sembunyi (dari avoid.py, per monitor)

Jendela ini tidak memiliki backend media. NotchManager membagikan status
media ke semua jendela (satu per monitor) dan meneruskan perintah tombol.
"""
from __future__ import annotations

import logging
import math
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from PySide6.QtCore import (QEasingCurve, QPoint, QPointF, QRectF, Qt, QTimer,
                            QVariantAnimation, Signal)
from PySide6.QtGui import QColor, QCursor, QFont, QFontMetrics, QPainter, QPixmap
from PySide6.QtWidgets import QWidget

from ..media.model import MediaState, format_time
from ..ui import theme
from . import avoid
from .clock import CLOCK_ALWAYS, CLOCK_OFF, format_clock, format_date, ms_until_next_tick, show_clock
from .geometry import COMPACT, expanded_buttons, hit_button, notch_shape
from .paint import notch_path, paint_art, paint_button, paint_icon

log = logging.getLogger("olympus.notch")

HOVER_DWELL_S = 0.30      # kursor diam sekian lama di notch sebelum kartu terbuka
HOVER_STILL_PX = 6        # gerakan kecil masih dianggap diam
HOVER_CLOSE_MS = 350
HOT_ZONE_DWELL_S = 0.30
PEEK_LEAVE_S = 0.45
ANIM_MS = 220

FG = QColor("#f2f2f7")
FG_DIM = QColor("#9a9db5")
LIP_COLOR = QColor(120, 126, 150)


@dataclass
class NotchSettings:
    behavior: str = avoid.YIELD      # "mengalah" atau "selalu_di_atas"
    clock: str = CLOCK_ALWAYS        # "selalu", "tanpa_media", "mati"
    seconds: bool = False
    open_on: str = "arahkan"         # "arahkan" (hover) atau "klik"


def _font(size: float, bold: bool = False) -> QFont:
    f = QFont()
    f.setFamilies(["Segoe UI Variable Text", "Segoe UI", "Inter", "Roboto", "sans-serif"])
    f.setPointSizeF(size)
    f.setWeight(QFont.DemiBold if bold else QFont.Normal)
    return f


class NotchWindow(QWidget):
    context_menu = Signal(QPoint)
    open_big = Signal(str)   # minta notch besar dibuka di tab ini ("" = tab terakhir/otomatis)

    def __init__(self, screen, settings: NotchSettings | None = None,
                 send_command: Callable[[str], None] | None = None):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.setWindowTitle("Olympus Notch")

        self.screen_ = screen
        self.settings = settings or NotchSettings()
        self.send_command = send_command or (lambda name: None)
        self.state: MediaState | None = None
        self._art: QPixmap | None = None
        self._art_bytes: bytes | None = None
        self.expand = 0.0
        self.yield_ = 0.0
        self.mode = avoid.NORMAL
        self.peek = False
        self.enabled = True
        self._pressed: str | None = None
        self._hot_since: float | None = None
        self._away_since: float | None = None
        self._intent_pos: QPointF | None = None
        self._intent_since = 0.0
        self._avoider = None
        self.activity = None        # Live Activity yang sedang tampil (live/detector.Activity)
        self.live = 0.0
        self.timer = None           # TimerModel bersama (dari NotchManager)

        self._anim_expand = self._make_anim("expand")
        self._anim_yield = self._make_anim("yield_")
        self._anim_live = self._make_anim("live")
        self.setAcceptDrops(True)

        self._intent = QTimer(self, interval=40)      # niat hover: kursor diam di notch
        self._intent.timeout.connect(self._check_intent)
        self._close_timer = QTimer(self, singleShot=True, interval=HOVER_CLOSE_MS)
        self._close_timer.timeout.connect(lambda: self.set_expanded(False))
        self._tick = QTimer(self, interval=60)        # equalizer + progres
        self._tick.timeout.connect(self.update)
        self._clock_timer = QTimer(self, singleShot=True)
        self._clock_timer.timeout.connect(self._on_clock)
        self._hot = QTimer(self, interval=100)        # zona panas saat Mengalah (diam 300 ms)
        self._hot.timeout.connect(self._poll_hot_zone)
        self._debounce = QTimer(self, singleShot=True, interval=80)
        self._debounced = None
        self._debounce.timeout.connect(lambda: self._debounced and self._debounced())

        screen.geometryChanged.connect(lambda _g: self._relayout())
        self._relayout()
        self._on_clock()

    # ------------------------------------------------------------ siklus hidup
    def start(self):
        if self.enabled:
            self.show()
        if avoid.WinAvoider is not None and self._avoider is None:
            self._avoider = avoid.WinAvoider(int(self.winId()), self.normal_rect_physical,
                                             self.set_mode, self._schedule)

    def shutdown(self):
        for t in (self._intent, self._close_timer, self._tick, self._clock_timer, self._hot,
                  self._debounce):
            t.stop()
        if self._avoider:
            self._avoider.close()
            self._avoider = None
        self.hide()

    def _schedule(self, fn):
        self._debounced = fn
        self._debounce.start()

    def set_enabled(self, on: bool):
        """Tampilkan/sembunyikan notch dari menu."""
        self.enabled = on
        if not on:
            self.set_expanded(False)
            self.hide()
        elif self.mode != avoid.HIDDEN:
            self.show()
            self._relayout()
        self._update_timers()

    def apply_settings(self, settings: NotchSettings):
        old = self.settings
        self.settings = settings
        if settings.behavior != old.behavior:
            if self._avoider:
                self._avoider.mode = None  # paksa hitung ulang
                self._avoider.check()
            elif settings.behavior != avoid.YIELD:
                self.set_mode(avoid.NORMAL)
        if not self._can_expand():
            self.set_expanded(False)
        self._on_clock()
        self._relayout()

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

    def _can_expand(self) -> bool:
        return self.state is not None or self.settings.clock != CLOCK_OFF

    def set_expanded(self, on: bool):
        if on and not self._can_expand():
            on = False
        self._animate(self._anim_expand, self.expand, 1.0 if on else 0.0)
        self._update_timers()
        self._update_timers()

    def _target_yield(self) -> float:
        hold = self.peek or self.activity is not None
        return 1.0 if (self.mode == avoid.YIELD and not hold) else 0.0

    def set_mode(self, mode: str):
        if self.settings.behavior != avoid.YIELD and mode == avoid.YIELD:
            mode = avoid.NORMAL
        if mode == self.mode:
            return
        log.info("mode notch (%s): %s", self.screen_.name(), mode)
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

    def _apply_click_through(self):
        through = (self.mode == avoid.YIELD and not self.peek and self.activity is None
                   and self.expand < 0.01)
        handle = self.windowHandle()
        if handle is not None and bool(handle.flags() & Qt.WindowTransparentForInput) != through:
            handle.setFlag(Qt.WindowTransparentForInput, through)

    # ------------------------------------------------------------ geometri
    def shape(self):
        return notch_shape(self.state is not None, self.expand, self.yield_, self.live)

    # ------------------------------------------------------------ Live Activity
    def show_activity(self, activity):
        self.activity = activity
        self._animate(self._anim_live, self.live, 1.0)
        self._animate(self._anim_yield, self.yield_, self._target_yield())
        self._apply_click_through()
        self._update_timers()
        self.update()

    def clear_activity(self):
        self.activity = None
        self._animate(self._anim_live, self.live, 0.0)
        self._animate(self._anim_yield, self.yield_, self._target_yield())
        self._apply_click_through()
        self._update_timers()

    def _relayout(self):
        s = self.shape()
        geo = self.screen_.geometry()
        x = geo.x() + (geo.width() - s.width) // 2
        if (self.width(), self.height(), self.x(), self.y()) != (s.width, s.height, x, geo.y()):
            self.setGeometry(x, geo.y(), s.width, s.height)
        self.update()

    def normal_rect_physical(self):
        """Kotak notch kecil (bukan garis) dalam piksel fisik, untuk cek tabrakan.

        Di Windows dihitung dari kotak monitor asli, supaya benar juga pada
        monitor kedua dengan skala DPI berbeda.
        """
        dpr = self.screen_.devicePixelRatio()
        w, h = round(COMPACT[0] * dpr), round(COMPACT[1] * dpr)
        if avoid.monitor_rect is not None:
            return avoid.centered_top(avoid.monitor_rect(int(self.winId())), w, h)
        geo = self.screen_.geometry()
        mon = (round(geo.x() * dpr), round(geo.y() * dpr),
               round((geo.x() + geo.width()) * dpr), round((geo.y() + geo.height()) * dpr))
        return avoid.centered_top(mon, w, h)

    # ------------------------------------------------------------ media & jam
    def set_state(self, state: MediaState | None):
        had = self.state is not None
        self.state = state
        if state is not None and state.art is not self._art_bytes:
            self._art_bytes = state.art
            pm = QPixmap()
            self._art = pm if state.art and pm.loadFromData(state.art) else None
        if state is None:
            self._art, self._art_bytes = None, None
            if not self._can_expand():
                self.set_expanded(False)
        if had != (state is not None):
            self._relayout()
        self._update_timers()
        self.update()

    def _on_clock(self):
        """Gambar ulang tepat saat menit (atau detik) berganti."""
        self.update()
        if self.settings.clock == CLOCK_OFF:
            self._clock_timer.stop()
            return
        self._clock_timer.start(ms_until_next_tick(datetime.now(), self.settings.seconds))

    def _update_timers(self):
        # Mengalah = garis tipis: equalizer tidak terlihat, jadi tidak perlu digambar ulang.
        animating = self.state is not None and self.state.playing and self.isVisible() \
            and (self._target_yield() < 1.0 or self.expand > 0.0)
        if animating and not self._tick.isActive():
            self._tick.start()
        elif not animating and self._tick.isActive():
            self._tick.stop()
        want_hot = self.mode == avoid.YIELD
        if want_hot and not self._hot.isActive():
            self._hot.start()
        elif not want_hot and self._hot.isActive():
            self._hot.stop()

    # ------------------------------------------------------------ zona panas
    def _poll_hot_zone(self):
        """Saat Mengalah: kursor diam di tepi atas tengah memunculkan notch sementara."""
        pos = QCursor.pos()
        geo = self.screen_.geometry()
        cx = geo.x() + geo.width() / 2
        now = time.monotonic()
        on_screen = geo.x() <= pos.x() < geo.x() + geo.width()
        if not self.peek:
            in_zone = on_screen and abs(pos.x() - cx) <= COMPACT[0] / 2 and pos.y() <= geo.y() + 2
            if in_zone:
                self._hot_since = self._hot_since or now
                if now - self._hot_since >= HOT_ZONE_DWELL_S:
                    self._set_peek(True)
            else:
                self._hot_since = None
        else:
            s = self.shape()
            margin = 24
            inside = (on_screen and abs(pos.x() - cx) <= s.width / 2 + margin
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
        self._update_timers()

    # ------------------------------------------------------------ mouse
    def enterEvent(self, e):
        self._close_timer.stop()
        if self.settings.open_on == "arahkan" and self._can_expand() and self.expand < 1:
            self._intent_pos = QPointF(QCursor.pos())
            self._intent_since = time.monotonic()
            self._intent.start()

    def _check_intent(self):
        """Buka kartu hanya kalau kursor diam di notch, bukan sekadar lewat menuju tab."""
        pos = QPointF(QCursor.pos())
        now = time.monotonic()
        if self._intent_pos is None or (pos - self._intent_pos).manhattanLength() > HOVER_STILL_PX:
            self._intent_pos, self._intent_since = pos, now
            return
        if now - self._intent_since >= HOVER_DWELL_S:
            self._intent.stop()
            self.set_expanded(True)

    def leaveEvent(self, e):
        self._intent.stop()
        self._pressed = None
        if self.expand > 0:
            self._close_timer.start()

    def mousePressEvent(self, e):
        if e.button() == Qt.RightButton:
            self.context_menu.emit(e.globalPosition().toPoint())
            return
        if e.button() != Qt.LeftButton:
            return
        if self.expand > 0.95 and self.state is not None:
            self._pressed = hit_button(e.position().x(), e.position().y(),
                                       expanded_buttons(self.width()))
            self.update()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        self._intent.stop()
        if self.expand > 0.95:
            name = None
            if self.state is not None:
                name = hit_button(e.position().x(), e.position().y(),
                                  expanded_buttons(self.width()))
                if name and name == self._pressed and self._enabled(name):
                    self.send_command(name)
            if name is None:
                # klik di luar tombol kartu: buka notch besar
                self.open_big.emit("musik" if self.state is not None else "")
            self._pressed = None
            self.update()
        elif self.settings.open_on == "klik" and self._can_expand():
            self.set_expanded(True)    # mode klik: klik pertama = kartu, klik kedua = notch besar
        else:
            self.open_big.emit("")

    # ------------------------------------------------------------ seret file
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self.open_big.emit("rak")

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
        path = notch_path(float(s.width), float(s.height), s.radius)
        lip = self.yield_ * (1 - self.expand)
        body = QColor(0, 0, 0)
        if lip > 0:
            body = QColor(round(LIP_COLOR.red() * lip), round(LIP_COLOR.green() * lip),
                          round(LIP_COLOR.blue() * lip))
        p.fillPath(path, body)
        p.setClipPath(path)

        compact_alpha = (1 - self.expand) * (1 - min(1.0, self.yield_ * 2))
        live_alpha = compact_alpha * self.live if self.activity is not None else 0.0
        if compact_alpha * (1 - self.live) > 0.01:
            p.setOpacity(compact_alpha * (1 - self.live))
            self._paint_compact(p, s)
        if live_alpha > 0.01:
            p.setOpacity(live_alpha)
            self._paint_activity(p, s)
        if self.expand > 0.35:
            p.setOpacity(min(1.0, (self.expand - 0.35) / 0.65))
            if self.state is not None:
                self._paint_media_card(p, s)
            else:
                self._paint_clock_card(p, s)
        p.end()

    def _clock_text(self) -> str:
        return format_clock(datetime.now(), self.settings.seconds)

    def _paint_art(self, p: QPainter, rect: QRectF, radius: float):
        paint_art(p, rect, radius, self._art)

    def _paint_activity(self, p: QPainter, s):
        a = self.activity
        color = QColor(a.color)
        paint_icon(p, a.icon, QRectF(16, (s.height - 16) / 2, 16, 16), color)
        p.setPen(color)
        p.setFont(_font(10, bold=True))
        p.drawText(QRectF(40, 0, s.width - 56, s.height), Qt.AlignLeft | Qt.AlignVCenter, a.text)
        if a.detail:
            fm = QFontMetrics(p.font())
            p.drawText(QRectF(40, 0, s.width - 56, s.height), Qt.AlignRight | Qt.AlignVCenter,
                       fm.elidedText(a.detail, Qt.ElideRight, int(s.width / 2 - 40)))

    def _paint_compact(self, p: QPainter, s):
        has_media = self.state is not None
        if self.timer is not None and self.timer.active:
            p.setPen(theme.accent())
            p.setFont(_font(10, bold=True))
            p.drawText(QRectF(0, 0, s.width, s.height), Qt.AlignCenter, self.timer.display())
        elif show_clock(self.settings.clock, has_media):
            p.setPen(FG)
            p.setFont(_font(10, bold=True))
            p.drawText(QRectF(0, 0, s.width, s.height), Qt.AlignCenter, self._clock_text())
        elif not has_media:
            # tanpa media dan tanpa jam: titik kecil penanda notch
            p.setBrush(QColor("#2b2e3d"))
            p.setPen(Qt.NoPen)
            p.drawEllipse(QPointF(s.width - 18, s.height / 2), 3.5, 3.5)
        if not has_media:
            return
        size = s.height - 12
        self._paint_art(p, QRectF(12, 6, size, size), 6)
        # equalizer: diam saat jeda
        bars, bw, gap = 4, 3, 3
        x0 = s.width - 14 - bars * bw - (bars - 1) * gap
        base_y = s.height - 10
        t = time.monotonic()
        p.setPen(Qt.NoPen)
        p.setBrush(theme.accent() if self.state.playing else FG_DIM)
        for i in range(bars):
            amp = 0.35 + 0.65 * abs(math.sin(t * 5.3 + i * 1.7)) if self.state.playing else 0.25
            bh = max(3.0, (s.height - 20) * amp)
            p.drawRoundedRect(QRectF(x0 + i * (bw + gap), base_y - bh, bw, bh), 1.5, 1.5)

    def _paint_clock_card(self, p: QPainter, s):
        now = datetime.now()
        p.setPen(FG)
        p.setFont(_font(24, bold=True))
        p.drawText(QRectF(24, 10, s.width - 48, 40), Qt.AlignLeft | Qt.AlignVCenter,
                   format_clock(now, self.settings.seconds))
        p.setPen(FG_DIM)
        p.setFont(_font(10))
        p.drawText(QRectF(24, 50, s.width - 48, 20), Qt.AlignLeft | Qt.AlignVCenter,
                   format_date(now))

    def _paint_media_card(self, p: QPainter, s):
        st = self.state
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

        for name, (bx, by, bw, bh) in (("previous", buttons.previous),
                                       ("play_pause", buttons.play_pause),
                                       ("next", buttons.next)):
            self._paint_button(p, name, QRectF(bx, by, bw, bh))

        bar = QRectF(text_x, 80, s.width - 18 - text_x, 4)
        prog = st.progress_at()
        p.setFont(_font(8))
        if prog is not None:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 40))
            p.drawRoundedRect(bar, 2, 2)
            p.setBrush(FG)
            p.drawRoundedRect(QRectF(bar.x(), bar.y(), bar.width() * prog, bar.height()), 2, 2)
            p.setPen(FG_DIM)
            p.drawText(QRectF(bar.x(), 86, 60, 14), Qt.AlignLeft | Qt.AlignVCenter,
                       format_time(st.position_at()))
            p.drawText(QRectF(bar.right() - 60, 86, 60, 14), Qt.AlignRight | Qt.AlignVCenter,
                       format_time(st.duration))
        else:
            # tanpa timeline (banyak browser): tampilkan status + jam, bukan bar kosong
            p.setPen(FG_DIM)
            status = "Sedang diputar" if st.playing else "Dijeda"
            p.drawText(QRectF(bar.x(), 76, bar.width(), 16), Qt.AlignLeft | Qt.AlignVCenter, status)
            if self.settings.clock != CLOCK_OFF:
                p.drawText(QRectF(bar.x(), 76, bar.width(), 16), Qt.AlignRight | Qt.AlignVCenter,
                           self._clock_text())

    def _paint_button(self, p: QPainter, name: str, r: QRectF):
        playing = bool(self.state and self.state.playing)
        paint_button(p, name, r, playing, self._enabled(name), self._pressed == name)
