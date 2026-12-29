"""Pratinjau jendela di atas ikon taskbar: thumbnail langsung dari DWM + judul.

Klik pratinjau untuk pindah ke jendela itu. Tombol × (muncul saat kursor di atas pratinjau)
atau klik tengah menutup jendelanya.
Jendela ini sengaja tidak transparan (lihat thumbs.py).
"""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPainterPath, QPen, QRegion
from PySide6.QtWidgets import QWidget

from ..notch.paint import FG, FG_DIM, font
from ..ui.motion import WindowMotion
from . import winapi
from .model import AppEntry
from .thumbs import Thumbnail

THUMB_H, TITLE_H, PAD = 132, 26, 10
MAX_ITEMS = 6
# Lebar tiap pratinjau ikut bentuk jendelanya (tinggi tetap), seperti taskbar Windows:
# jendela tinggi (Telegram) jadi kartu sempit, jendela lebar memakai ruang penuh.
ITEM_MIN_W, ITEM_MAX_W = 150, 300
DEFAULT_ASPECT = 16 / 10


def item_width(aspect: float | None) -> int:
    """Lebar kartu untuk jendela dengan rasio lebar/tinggi `aspect`."""
    a = aspect if aspect and 0.2 < aspect < 6 else DEFAULT_ASPECT
    return int(min(ITEM_MAX_W, max(ITEM_MIN_W, round((THUMB_H - 4) * a + 8))))


class PreviewPopup(QWidget):
    closed = Signal()
    close_requested = Signal(int, str)       # hwnd, judul: islands menutup dan memeriksa hasilnya

    def __init__(self, entry: AppEntry, api, anchor: QPoint, screen):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setMouseTracking(True)
        self.entry, self.api, self.screen_ = entry, api, screen
        self.activate = api.activate         # islands menggantinya: buka kembali beranimasi
        self.windows = entry.windows[:MAX_ITEMS]
        self.hover = -1
        self.hover_close = False             # kursor di tombol × pratinjau yang disorot
        self.thumbs: list[Thumbnail] = []
        self.widths = [item_width(self._aspect(w)) for w in self.windows]
        w = PAD + sum(iw + PAD for iw in self.widths)
        h = PAD * 2 + THUMB_H + TITLE_H
        geo = screen.geometry()
        x = min(max(geo.x() + 8, anchor.x() - w // 2), geo.right() - w - 8)
        self.setGeometry(x, anchor.y() - h - 8, w, h)
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, w, h), 14, 14)
        self.setMask(QRegion(path.toFillPolygon().toPolygon()))
        # Naik halus saat muncul. Tanpa memudar: DWM tidak menggambar thumbnail di jendela berlapis.
        self.motion = WindowMotion(self, dy=8, fade=False)
        self._leave = QTimer(self, singleShot=True, interval=350)
        self._leave.timeout.connect(self.close_popup)

    def _aspect(self, win) -> float | None:
        """Rasio jendela dari ukurannya sekarang. Diminimalkan: ukurannya tidak berarti."""
        rect = getattr(self.api, "window_rect", None)
        if rect is None or getattr(win, "minimized", False):
            return None
        l, t, r, b = rect(win.hwnd)
        return (r - l) / (b - t) if r - l > 100 and b - t > 100 else None

    def keep(self):
        """Kursor kembali ke ikon aplikasinya: jangan tutup."""
        self._leave.stop()

    def item_rect(self, i: int) -> QRect:
        x = PAD + sum(self.widths[k] + PAD for k in range(i))
        return QRect(x, PAD, self.widths[i], THUMB_H + TITLE_H)

    def close_rect(self, i: int) -> QRect:
        """Tombol × di pojok kanan baris judul."""
        r = self.item_rect(i)
        return QRect(r.right() - TITLE_H + 2, r.y() + 2, TITLE_H - 4, TITLE_H - 4)

    def showEvent(self, e):
        if winapi.IS_WINDOWS and not self.thumbs:
            dpr = self.screen_.devicePixelRatio()
            dest = int(self.winId())
            for i, w in enumerate(self.windows):
                t = Thumbnail(dest, w.hwnd)
                r = self.item_rect(i)
                t.show((round((r.x() + 4) * dpr), round((r.y() + TITLE_H) * dpr),
                        round((r.right() - 3) * dpr), round((r.y() + TITLE_H + THUMB_H - 4) * dpr)))
                self.thumbs.append(t)

    def close_popup(self):
        for t in self.thumbs:
            t.close()
        self.thumbs = []
        self.closed.emit()
        self.close()

    def _index(self, pos) -> int:
        return next((i for i in range(len(self.windows)) if self.item_rect(i).contains(pos)), -1)

    def mouseMoveEvent(self, e):
        pos = e.position().toPoint()
        i = self._index(pos)
        on_close = i >= 0 and self.close_rect(i).contains(pos)
        if i != self.hover or on_close != self.hover_close:
            self.hover, self.hover_close = i, on_close
            self.update()

    def enterEvent(self, e):
        self._leave.stop()

    def leaveEvent(self, e):
        self._leave.start()

    def mouseReleaseEvent(self, e):
        i = self._index(e.position().toPoint())
        if i < 0:
            return
        if e.button() == Qt.LeftButton and self.close_rect(i).contains(e.position().toPoint()):
            self.close_requested.emit(self.windows[i].hwnd, self.windows[i].title)
            self.close_popup()
        elif e.button() == Qt.LeftButton:
            self.activate(self.windows[i].hwnd)
            self.close_popup()
        elif e.button() == Qt.MiddleButton:
            self.close_requested.emit(self.windows[i].hwnd, self.windows[i].title)
            self.close_popup()

    @staticmethod
    def _paint_close(p: QPainter, c: QRect, hot: bool):
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#c42b1c") if hot else QColor(255, 255, 255, 28))
        p.drawRoundedRect(QRectF(c), 6, 6)
        pen = QPen(QColor("#ffffff") if hot else FG, 1.6)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        m = c.width() * 0.32
        cr = QRectF(c).adjusted(m, m, -m, -m)
        p.drawLine(cr.topLeft(), cr.bottomRight())
        p.drawLine(cr.topRight(), cr.bottomLeft())
        p.restore()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(24, 26, 40))
        edge = QPainterPath()                        # tepi tipis: tidak menyatu dengan jendela gelap
        edge.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 14, 14)
        p.setPen(QPen(QColor(255, 255, 255, 34), 1))
        p.setBrush(Qt.NoBrush)
        p.drawPath(edge)
        for i, w in enumerate(self.windows):
            r = self.item_rect(i)
            if i == self.hover:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(255, 255, 255, 24))
                p.drawRoundedRect(QRectF(r), 10, 10)
            p.setPen(FG)
            p.setFont(font(9))
            fm = QFontMetrics(p.font())
            room = r.width() - 16 - (TITLE_H if i == self.hover else 0)
            p.drawText(QRectF(r.x() + 8, r.y(), room, TITLE_H), Qt.AlignLeft | Qt.AlignVCenter,
                       fm.elidedText(w.title, Qt.ElideRight, room))
            if i == self.hover:
                self._paint_close(p, self.close_rect(i), self.hover_close)
            if not self.thumbs:  # tanpa DWM (mis. tes): kotak abu-abu
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(40, 44, 64))
                p.drawRoundedRect(QRectF(r.x() + 4, r.y() + TITLE_H, r.width() - 8, THUMB_H - 4), 8, 8)
                p.setPen(FG_DIM)
                p.drawText(QRectF(r.x(), r.y() + TITLE_H, r.width(), THUMB_H), Qt.AlignCenter,
                           "Diminimalkan" if w.minimized else "")
