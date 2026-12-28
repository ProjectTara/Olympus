"""Ikon garis kecil yang digambar sendiri (pengganti emoji).

Emoji di Windows tampil berwarna (Segoe UI Emoji) dan tidak senada dengan ikon garis di
taskbar. Ikon di sini digambar dengan QPainter: garis 1,6 px, ujung bulat, satu warna.
"""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

NAMES = ("speaker", "speaker-mute", "sun", "gear", "wifi", "shield", "bluetooth", "moon",
         "bolt")


def paint(p: QPainter, name: str, r: QRectF, color: QColor, width: float = 1.6):
    """Gambar ikon `name` di dalam kotak r (persegi)."""
    if name not in NAMES:                        # sebelum save(): painter tidak tertinggal aktif
        raise KeyError(name)
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    pen = QPen(color, width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    x, y, w, h = r.x(), r.y(), r.width(), r.height()
    cx, cy = x + w / 2, y + h / 2
    if name in ("speaker", "speaker-mute"):
        path = QPainterPath()
        path.moveTo(x + w * 0.10, y + h * 0.38)
        path.lineTo(x + w * 0.30, y + h * 0.38)
        path.lineTo(x + w * 0.54, y + h * 0.16)
        path.lineTo(x + w * 0.54, y + h * 0.84)
        path.lineTo(x + w * 0.30, y + h * 0.62)
        path.lineTo(x + w * 0.10, y + h * 0.62)
        path.closeSubpath()
        p.drawPath(path)
        if name == "speaker":
            p.drawArc(QRectF(x + w * 0.46, y + h * 0.30, w * 0.30, h * 0.40), -55 * 16, 110 * 16)
            p.drawArc(QRectF(x + w * 0.44, y + h * 0.16, w * 0.46, h * 0.68), -55 * 16, 110 * 16)
        else:
            p.drawLine(QPointF(x + w * 0.66, y + h * 0.38), QPointF(x + w * 0.90, y + h * 0.62))
            p.drawLine(QPointF(x + w * 0.90, y + h * 0.38), QPointF(x + w * 0.66, y + h * 0.62))
    elif name == "sun":
        rr = w * 0.18
        p.drawEllipse(QPointF(cx, cy), rr, rr)
        for i in range(8):
            a = i * math.pi / 4
            p.drawLine(QPointF(cx + math.cos(a) * w * 0.30, cy + math.sin(a) * h * 0.30),
                       QPointF(cx + math.cos(a) * w * 0.42, cy + math.sin(a) * h * 0.42))
    elif name == "gear":
        path = QPainterPath()
        teeth = 8
        for i in range(teeth * 2):
            a = i * math.pi / teeth - math.pi / 2
            rad = (0.42 if i % 2 == 0 else 0.32) * w
            pt = QPointF(cx + math.cos(a) * rad, cy + math.sin(a) * rad)
            path.moveTo(pt) if i == 0 else path.lineTo(pt)
        path.closeSubpath()
        p.drawPath(path)
        p.drawEllipse(QPointF(cx, cy), w * 0.13, h * 0.13)
    elif name == "wifi":
        base = QPointF(cx, y + h * 0.80)
        for k, rad in enumerate((0.20, 0.40, 0.60)):
            rect = QRectF(base.x() - w * rad, base.y() - h * rad, 2 * w * rad, 2 * h * rad)
            p.drawArc(rect, 50 * 16, 80 * 16)
        p.setBrush(color)
        p.drawEllipse(base, w * 0.05, h * 0.05)
    elif name == "shield":
        path = QPainterPath()
        path.moveTo(cx, y + h * 0.10)
        path.lineTo(x + w * 0.82, y + h * 0.24)
        path.cubicTo(x + w * 0.82, y + h * 0.62, x + w * 0.66, y + h * 0.80, cx, y + h * 0.92)
        path.cubicTo(x + w * 0.34, y + h * 0.80, x + w * 0.18, y + h * 0.62, x + w * 0.18, y + h * 0.24)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "bluetooth":
        a, b = x + w * 0.32, x + w * 0.70
        path = QPainterPath()
        path.moveTo(a, y + h * 0.32)
        path.lineTo(b, y + h * 0.66)
        path.lineTo(cx, y + h * 0.88)
        path.lineTo(cx, y + h * 0.12)
        path.lineTo(b, y + h * 0.34)
        path.lineTo(a, y + h * 0.68)
        p.drawPath(path)
    elif name == "moon":
        path = QPainterPath()
        path.addEllipse(QPointF(cx, cy), w * 0.34, h * 0.34)
        cut = QPainterPath()
        cut.addEllipse(QPointF(cx + w * 0.18, cy - h * 0.14), w * 0.28, h * 0.28)
        p.drawPath(path.subtracted(cut))
    elif name == "bolt":
        path = QPainterPath()
        path.moveTo(x + w * 0.58, y + h * 0.08)
        path.lineTo(x + w * 0.26, y + h * 0.54)
        path.lineTo(x + w * 0.48, y + h * 0.54)
        path.lineTo(x + w * 0.40, y + h * 0.92)
        path.lineTo(x + w * 0.74, y + h * 0.44)
        path.lineTo(x + w * 0.52, y + h * 0.44)
        path.closeSubpath()
        p.setBrush(color)
        p.drawPath(path)
    p.restore()


def icon(name: str, color: QColor | str = "#e8e9f3", size: int = 20) -> QIcon:
    """QIcon tajam untuk 1x dan 2x."""
    if name not in NAMES:
        raise KeyError(name)
    ic = QIcon()
    for scale in (1, 2):
        pm = QPixmap(size * scale, size * scale)
        pm.setDevicePixelRatio(scale)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        paint(p, name, QRectF(1, 1, size - 2, size - 2), QColor(color))
        p.end()
        ic.addPixmap(pm)
    return ic
