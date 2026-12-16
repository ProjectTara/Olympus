"""Memperkecil ikon dengan benar.

Ikon diambil besar dari Windows (96–256 px). Dulu ikon itu diperkecil QPainter saat
menggambar (bilinear: hanya beberapa piksel sumber yang dibaca), sehingga tepi miring dan
lengkung bergerigi dan garis tipis berbintik, terutama pada ikon yang tidak bulat. Sekarang
setiap ikon diperkecil SEKALI dengan rata-rata area (QImage SmoothTransformation) tepat ke
ukuran piksel layar, lalu disimpan.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap


def pixel_size(logical: float, dpr: float) -> int:
    return max(1, round(logical * dpr))


def scaled_image(src: QImage | QPixmap, px: int) -> QImage:
    img = src.toImage() if isinstance(src, QPixmap) else src
    img = img.convertToFormat(QImage.Format_ARGB32_Premultiplied)
    if img.width() == px and img.height() == px:
        return img
    # Pengecilan besar dilakukan bertahap (setengah demi setengah) supaya setiap langkah
    # tetap rata-rata area penuh, lalu langkah terakhir tepat ke ukuran tujuan.
    while img.width() >= px * 4 and img.height() >= px * 4:
        img = img.scaled(img.width() // 2, img.height() // 2, Qt.IgnoreAspectRatio,
                         Qt.SmoothTransformation)
    return img.scaled(px, px, Qt.KeepAspectRatio, Qt.SmoothTransformation)


def sharp_pixmap(src: QImage | QPixmap, logical: float, dpr: float) -> QPixmap:
    """Pixmap tepat `logical` px logis di layar dengan skala `dpr`."""
    pm = QPixmap.fromImage(scaled_image(src, pixel_size(logical, dpr)))
    pm.setDevicePixelRatio(dpr)
    return pm
