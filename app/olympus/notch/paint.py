"""Bagian gambar yang dipakai bersama notch kecil, kartu, dan notch besar."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen, QPixmap

FG = QColor("#f2f2f7")
FG_DIM = QColor("#9a9db5")


def font(size: float, bold: bool = False) -> QFont:
    f = QFont()
    f.setFamilies(["Segoe UI Variable Text", "Segoe UI", "Inter", "Roboto", "sans-serif"])
    f.setPointSizeF(size)
    f.setWeight(QFont.DemiBold if bold else QFont.Normal)
    return f


def notch_path(w: float, h: float, r: float, top_r: float = 0.0) -> QPainterPath:
    """Bentuk notch: sisi atas rata dengan tepi layar, sudut bawah membulat.

    top_r > 0: sudut atas ikut membulat (Dynamic Island)."""
    path = QPainterPath()
    top_r = min(max(0.0, top_r), h / 2, w / 2)
    if top_r > 0.01:
        path.moveTo(top_r, 0)
        path.lineTo(w - top_r, 0)
        path.quadTo(w, 0, w, top_r)
    else:
        path.moveTo(0, 0)
        path.lineTo(w, 0)
    path.lineTo(w, h - r)
    path.quadTo(w, h, w - r, h)
    path.lineTo(r, h)
    path.quadTo(0, h, 0, h - r)
    if top_r > 0.01:
        path.lineTo(0, top_r)
        path.quadTo(0, 0, top_r, 0)
    path.closeSubpath()
    return path


def paint_art(p: QPainter, rect: QRectF, radius: float, art: QPixmap | None):
    clip = QPainterPath()
    clip.addRoundedRect(rect, radius, radius)
    p.save()
    p.setClipPath(clip, Qt.IntersectClip)
    if art is not None and not art.isNull():
        pm = art.scaled(round(rect.width() * 2), round(rect.height() * 2),
                        Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        p.drawPixmap(rect, pm, QRectF(0, 0, pm.width(), pm.height()))
    else:
        p.fillRect(rect, QColor("#2a2d3e"))
        p.setPen(FG_DIM)
        p.setFont(font(rect.height() * 0.42))
        p.drawText(rect, Qt.AlignCenter, "♪")
    p.restore()


def paint_button(p: QPainter, name: str, r: QRectF, playing: bool, enabled: bool, pressed: bool):
    primary = name == "play_pause"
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
    if primary and playing:
        p.drawRoundedRect(QRectF(cx - k * 0.9, cy - k, k * 0.62, 2 * k), 1.5, 1.5)
        p.drawRoundedRect(QRectF(cx + k * 0.28, cy - k, k * 0.62, 2 * k), 1.5, 1.5)
        return
    path = QPainterPath()
    if primary:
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


def paint_icon(p: QPainter, kind: str, r: QRectF, color: QColor):
    """Ikon garis sederhana untuk Live Activity."""
    p.save()
    pen = QPen(color, max(1.6, r.width() * 0.11))
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    x, y, w, h = r.x(), r.y(), r.width(), r.height()
    if kind == "bolt":
        path = QPainterPath()
        path.moveTo(x + w * 0.58, y)
        path.lineTo(x + w * 0.2, y + h * 0.56)
        path.lineTo(x + w * 0.48, y + h * 0.56)
        path.lineTo(x + w * 0.42, y + h)
        path.lineTo(x + w * 0.8, y + h * 0.42)
        path.lineTo(x + w * 0.52, y + h * 0.42)
        path.closeSubpath()
        p.setBrush(color)
        p.setPen(Qt.NoPen)
        p.drawPath(path)
    elif kind == "battery":
        p.drawRoundedRect(QRectF(x, y + h * 0.25, w * 0.86, h * 0.5), 2, 2)
        p.drawLine(QPointF(x + w * 0.95, y + h * 0.42), QPointF(x + w * 0.95, y + h * 0.58))
    elif kind in ("wifi", "wifi_off"):
        for i, k in enumerate((0.95, 0.62, 0.3)):
            rr = QRectF(x + w * (1 - k) / 2, y + h * (1 - k) * 0.9 + h * 0.1, w * k, h * k * 1.4)
            p.drawArc(rr, 45 * 16, 90 * 16)
        p.drawPoint(QPointF(x + w / 2, y + h * 0.9))
        if kind == "wifi_off":
            p.drawLine(QPointF(x + w * 0.1, y + h * 0.1), QPointF(x + w * 0.9, y + h * 0.95))
    elif kind == "shield":
        path = QPainterPath()
        path.moveTo(x + w / 2, y)
        path.lineTo(x + w * 0.92, y + h * 0.16)
        path.lineTo(x + w * 0.92, y + h * 0.5)
        path.quadTo(x + w * 0.92, y + h * 0.88, x + w / 2, y + h)
        path.quadTo(x + w * 0.08, y + h * 0.88, x + w * 0.08, y + h * 0.5)
        path.lineTo(x + w * 0.08, y + h * 0.16)
        path.closeSubpath()
        p.drawPath(path)
    elif kind == "timer":
        p.drawEllipse(QRectF(x + w * 0.1, y + h * 0.15, w * 0.8, h * 0.8))
        c = QPointF(x + w / 2, y + h * 0.55)
        p.drawLine(c, QPointF(c.x(), c.y() - h * 0.25))
        p.drawLine(QPointF(x + w * 0.4, y), QPointF(x + w * 0.6, y))
    p.restore()


def paint_karaoke(p: QPainter, rect: QRectF, text: str, frac: float, f: QFont, align):
    """Baris lirik: bagian yang sudah dinyanyikan putih, sisanya redup."""
    if not text:
        return
    p.setFont(f)
    fm = QFontMetrics(f)
    shown = fm.elidedText(text, Qt.ElideRight, int(rect.width()))
    tw = fm.horizontalAdvance(shown)
    left = rect.x() if align & Qt.AlignLeft else rect.x() + (rect.width() - tw) / 2
    flags = align | Qt.AlignVCenter
    p.setPen(FG_DIM)
    p.drawText(rect, flags, shown)
    if frac > 0:
        p.save()
        p.setClipRect(QRectF(left - 1, rect.y(), tw * frac + 1, rect.height()), Qt.IntersectClip)
        p.setPen(FG)
        p.drawText(rect, flags, shown)
        p.restore()
