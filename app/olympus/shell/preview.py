"""Pratinjau jendela di atas ikon taskbar: thumbnail langsung dari DWM + judul.

Klik pratinjau untuk pindah ke jendela itu, klik tengah untuk menutupnya.
Jendela ini sengaja tidak transparan (lihat thumbs.py).
"""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPainterPath, QRegion
from PySide6.QtWidgets import QWidget

from ..notch.paint import FG, FG_DIM, font
from ..ui.motion import WindowMotion
from . import winapi
from .model import AppEntry
from .thumbs import Thumbnail

ITEM_W, THUMB_H, TITLE_H, PAD = 232, 132, 26, 10
MAX_ITEMS = 6


class PreviewPopup(QWidget):
    closed = Signal()

    def __init__(self, entry: AppEntry, api, anchor: QPoint, screen):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setMouseTracking(True)
        self.entry, self.api, self.screen_ = entry, api, screen
        self.windows = entry.windows[:MAX_ITEMS]
        self.hover = -1
        self.thumbs: list[Thumbnail] = []
        w = PAD + len(self.windows) * (ITEM_W + PAD)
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

    def keep(self):
        """Kursor kembali ke ikon aplikasinya: jangan tutup."""
        self._leave.stop()

    def item_rect(self, i: int) -> QRect:
        return QRect(PAD + i * (ITEM_W + PAD), PAD, ITEM_W, THUMB_H + TITLE_H)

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
        i = self._index(e.position().toPoint())
        if i != self.hover:
            self.hover = i
            self.update()

    def enterEvent(self, e):
        self._leave.stop()

    def leaveEvent(self, e):
        self._leave.start()

    def mouseReleaseEvent(self, e):
        i = self._index(e.position().toPoint())
        if i < 0:
            return
        if e.button() == Qt.LeftButton:
            self.api.activate(self.windows[i].hwnd)
            self.close_popup()
        elif e.button() == Qt.MiddleButton:
            self.api.close_window(self.windows[i].hwnd)
            self.close_popup()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(24, 26, 40))
        for i, w in enumerate(self.windows):
            r = self.item_rect(i)
            if i == self.hover:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(255, 255, 255, 24))
                p.drawRoundedRect(QRectF(r), 10, 10)
            p.setPen(FG)
            p.setFont(font(9))
            fm = QFontMetrics(p.font())
            p.drawText(QRectF(r.x() + 8, r.y(), r.width() - 16, TITLE_H), Qt.AlignLeft | Qt.AlignVCenter,
                       fm.elidedText(w.title, Qt.ElideRight, r.width() - 16))
            if not self.thumbs:  # tanpa DWM (mis. tes): kotak abu-abu
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(40, 44, 64))
                p.drawRoundedRect(QRectF(r.x() + 4, r.y() + TITLE_H, r.width() - 8, THUMB_H - 4), 8, 8)
                p.setPen(FG_DIM)
                p.drawText(QRectF(r.x(), r.y() + TITLE_H, r.width(), THUMB_H), Qt.AlignCenter,
                           "Diminimalkan" if w.minimized else "")
