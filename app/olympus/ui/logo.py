"""Logo Olympus, digambar sebagai vektor di setiap ukuran (tidak pernah diperbesar dari
bitmap kecil, jadi tetap tajam di tray 16 px maupun di layar 150%)."""
from __future__ import annotations

import struct
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QLinearGradient, QPainter, QPen, QPixmap

SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def draw_logo(p: QPainter, r: QRectF):
    """Ubin gradasi ungu-biru dengan cincin dan titik putih (motif tombol Mulai)."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    g = QLinearGradient(r.topLeft(), r.bottomRight())
    g.setColorAt(0, QColor("#7c6cff"))
    g.setColorAt(1, QColor("#3fb4ff"))
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.drawRoundedRect(r, r.width() * 0.26, r.height() * 0.26)
    c = r.center()
    w = r.width()
    ring = max(1.2, w * 0.085)
    p.setPen(QPen(QColor("#ffffff"), ring))
    p.setBrush(Qt.NoBrush)
    rad = w * 0.25
    p.drawEllipse(c, rad, rad)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#ffffff"))
    dot = max(1.0, w * 0.085)
    p.drawEllipse(QPointF(c), dot, dot)
    p.restore()


def logo_image(size: int) -> QImage:
    img = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    inset = max(0.5, size * 0.04)
    draw_logo(p, QRectF(inset, inset, size - 2 * inset, size - 2 * inset))
    p.end()
    return img


def logo_pixmap(size: int) -> QPixmap:
    return QPixmap.fromImage(logo_image(size))


def write_ico(path: Path, sizes=(16, 20, 24, 32, 40, 48, 64, 256)):
    """olympus.ico untuk shortcut, Settings > Apps, dan installer: setiap ukuran digambar
    sendiri (PNG di dalam ICO, didukung Windows Vista ke atas)."""
    pngs = []
    for s in sizes:
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        logo_image(s).save(buf, "PNG")
        pngs.append((s, bytes(buf.data())))
    offset = 6 + 16 * len(pngs)
    head, body = struct.pack("<HHH", 0, 1, len(pngs)), b""
    for s, png in pngs:
        dim = 0 if s >= 256 else s
        head += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(png), offset + len(body))
        body += png
    Path(path).write_bytes(head + body)


def app_icon() -> QIcon:
    icon = QIcon()
    for s in SIZES:
        icon.addPixmap(logo_pixmap(s))
    return icon
