"""Pusat Kontrol Olympus: dibuka dari Wi-Fi / volume / baterai di pulau kanan.

Isi: ubin Wi-Fi, VPN, Bluetooth, Mode fokus (status + membuka halaman Pengaturan Windows-nya;
menyalakan/mematikan langsung butuh admin atau paket tambahan), slider volume (Core Audio,
langsung), slider kecerahan (laptop saja), nama speaker, baterai.

Hal yang lambat (nama Wi-Fi lewat netsh, kecerahan lewat WMI) dibaca di thread latar; panel
tidak pernah menunggu.
"""
from __future__ import annotations

import logging
import sys
import time

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QRegion
from PySide6.QtWidgets import (QGridLayout, QHBoxLayout, QLabel, QPushButton, QSlider,
                               QVBoxLayout, QWidget)

from .. import background
from ..sysinfo import audio, screen as scr
from ..ui import backdrop, lineicons, theme
from ..ui.motion import WindowMotion

log = logging.getLogger("olympus.shell.control")
WIDTH = 400

STYLE = """
QWidget { color: #f2f2f7; font-size: 10pt; }
QPushButton#ikon { border: none; border-radius: 8px; background: transparent; font-size: 13pt;
                   padding: 2px 6px; }
QPushButton#ikon:hover { background: rgba(255,255,255,0.10); }
QPushButton#tautan { border: none; background: transparent; color: #cfd0e0; text-align: left;
                     padding: 4px 2px; }
QPushButton#tautan:hover { color: #ffffff; }
QLabel#redup { color: #a6a9c2; }
QSlider::groove:horizontal { height: 6px; border-radius: 3px; background: rgba(255,255,255,0.18); }
QSlider::sub-page:horizontal { height: 6px; border-radius: 3px; background: @ACCENT@; }
QSlider::handle:horizontal { width: 18px; height: 18px; margin: -6px 0; border-radius: 9px;
                             background: #ffffff; }
"""

SETTINGS = {
    "wifi": "ms-settings:network-wifi",
    "vpn": "ms-settings:network-vpn",
    "bluetooth": "ms-settings:bluetooth",
    "fokus": "ms-settings:quiethours",
    "suara": "ms-settings:sound",
    "windows": "ms-settings:",
}


def wifi_subtitle(wifi: str | None, online: bool) -> str:
    if wifi:
        return wifi
    return "Kabel / tanpa Wi-Fi" if online else "Tidak tersambung"


TILE_ICONS = {"wifi": "wifi", "vpn": "shield", "bluetooth": "bluetooth", "fokus": "moon"}
FG = QColor("#f2f2f7")
FG_DIM = QColor("#a6a9c2")


class Tile(QPushButton):
    """Ubin: ikon garis, judul, status redup di bawahnya. Menyala: latar aksen.

    text() tetap "judul\nstatus" (untuk pembaca layar dan tes); gambarnya dibuat sendiri."""

    def __init__(self, key: str, title: str):
        super().__init__()
        self.key, self.title, self.sub, self.on = key, title, "", False
        self.setObjectName("ubin")
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(60)
        self.setProperty("judul", title)
        self.setAttribute(Qt.WA_Hover)

    def set_state(self, on: bool, sub: str):
        self.on, self.sub = on, sub
        self.setText(f"{self.title}\n{sub}")
        self.setProperty("on", on)
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(170, 60)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        path = QPainterPath()
        path.addRoundedRect(r, 12, 12)
        hover = self.underMouse()
        if self.on:
            bg = QColor(theme.accent())
            if hover:
                bg = bg.lighter(110)
            fg, dim = theme.on_accent(), QColor(theme.on_accent())
            dim.setAlpha(200)
        else:
            bg = QColor(255, 255, 255, 31 if hover else 18)
            fg, dim = FG, FG_DIM
        p.fillPath(path, bg)
        lineicons.paint(p, TILE_ICONS[self.key], QRectF(14, r.height() / 2 - 10, 20, 20), fg)
        x, w = 46.0, r.width() - 46 - 10
        title = QFont(self.font())
        title.setPointSizeF(10)
        title.setWeight(QFont.DemiBold)
        sub = QFont(self.font())
        sub.setPointSizeF(9)
        p.setFont(title)
        p.setPen(fg)
        p.drawText(QRectF(x, r.height() / 2 - 19, w, 19), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetrics(title).elidedText(self.title, Qt.ElideRight, int(w)))
        p.setFont(sub)
        p.setPen(dim)
        p.drawText(QRectF(x, r.height() / 2, w, 18), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetrics(sub).elidedText(self.sub, Qt.ElideRight, int(w)))


def battery_text(battery) -> str:
    if battery is None:
        return "Tanpa baterai"
    plugged, pct = battery
    return f"Baterai {pct}%" + (" · terhubung daya" if plugged else "")


class ControlCenter(QWidget):
    def __init__(self, api=None, opener=background.open_path, parent=None):
        super().__init__(parent, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.api, self.opener = api, opener
        self.motion = WindowMotion(self, dy=14)
        self.glass, self._glass_on = False, False
        self._hidden_at = 0.0
        self.status = {"online": True, "vpn": False, "battery": None}
        self.wifi: str | None = None
        self.apply_theme()
        theme.current().changed.connect(self.apply_theme)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 14)
        root.setSpacing(10)
        grid = QGridLayout()
        grid.setSpacing(8)
        self.tiles: dict[str, Tile] = {}
        for i, (key, title) in enumerate((("wifi", "Wi-Fi"), ("vpn", "VPN"),
                                          ("bluetooth", "Bluetooth"), ("fokus", "Mode fokus"))):
            b = Tile(key, title)
            b.clicked.connect(lambda _=False, k=key: self.open_settings(k))
            self.tiles[key] = b
            grid.addWidget(b, i // 2, i % 2)
        root.addLayout(grid)

        vol = QHBoxLayout()
        self.mute = QPushButton()
        self.mute.setObjectName("ikon")
        self.mute.setIconSize(QSize(20, 20))
        self._set_mute_icon(False)
        self.mute.setCursor(Qt.PointingHandCursor)
        self.mute.setToolTip("Bisu / bunyikan")
        self.mute.clicked.connect(self.toggle_mute)
        self.volume = QSlider(Qt.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.valueChanged.connect(self._volume_changed)
        self.volume_text = QLabel("")
        self.volume_text.setFixedWidth(34)
        vol.addWidget(self.mute)
        vol.addWidget(self.volume, 1)
        vol.addWidget(self.volume_text)
        root.addLayout(vol)

        self.bright_row = QWidget()
        br = QHBoxLayout(self.bright_row)
        br.setContentsMargins(0, 0, 0, 0)
        sun = QLabel()
        sun.setPixmap(lineicons.icon("sun", FG, 20).pixmap(20, 20))
        sun.setFixedWidth(34)
        sun.setAlignment(Qt.AlignCenter)
        self.brightness = QSlider(Qt.Horizontal)
        self.brightness.setRange(0, 100)
        self.brightness.sliderReleased.connect(self._brightness_released)
        self.brightness.valueChanged.connect(lambda v: self.bright_text.setText(str(v)))
        self.bright_text = QLabel("")
        self.bright_text.setFixedWidth(34)
        br.addWidget(sun)
        br.addWidget(self.brightness, 1)
        br.addWidget(self.bright_text)
        self.bright_row.hide()                    # muncul kalau layar ini bisa diatur (laptop)
        root.addWidget(self.bright_row)

        self.device = QPushButton("")
        self.device.setObjectName("tautan")
        self.device.setCursor(Qt.PointingHandCursor)
        self.device.setToolTip("Pengaturan suara Windows")
        self.device.clicked.connect(lambda: self.open_settings("suara"))
        root.addWidget(self.device)

        foot = QHBoxLayout()
        self.battery = QLabel("")
        self.battery.setObjectName("redup")
        foot.addWidget(self.battery, 1)
        for text, tip, fn in (("Pusat Tindakan", "Pusat Tindakan Windows (Win+A)", self._action_center),
                              ("", "Pengaturan Windows", lambda: self.open_settings("windows"))):
            b = QPushButton(text)
            if not text:
                b.setIcon(lineicons.icon("gear", "#cfd0e0", 18))
                b.setIconSize(QSize(18, 18))
                b.setAccessibleName(tip)
            b.setObjectName("tautan")
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            foot.addWidget(b)
        root.addLayout(foot)
        self._volume_guard = False
        self._volume_poll = QTimer(self, interval=1500)   # ikut kalau volume diubah dari tombol
        self._volume_poll.timeout.connect(self.read_volume)

    # ------------------------------------------------------------ tampilan
    def apply_theme(self):
        a = theme.accent()
        self.setStyleSheet(STYLE.replace("@ACCENT@", a.name()).replace("@ON@", theme.on_accent().name()))

    def set_glass(self, on: bool):
        self.glass = bool(on)
        if self.isVisible():
            self._apply_glass()

    def _apply_glass(self):
        want = self.glass and sys.platform == "win32"
        if want or self._glass_on:
            self._glass_on = backdrop.set_acrylic(int(self.winId()), want) and want
        if self._glass_on:
            path = QPainterPath()
            path.addRoundedRect(QRectF(self.rect()), 18, 18)
            self.setMask(QRegion(path.toFillPolygon().toPolygon()))
        else:
            self.clearMask()
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 18, 18)
        p.fillPath(path, backdrop.GLASS_BG if self._glass_on else theme.BG_POPUP)
        p.setPen(QColor(255, 255, 255, 30))
        p.drawPath(path)

    def _set_tile(self, key: str, on: bool, sub: str):
        self.tiles[key].set_state(on, sub)

    def _set_mute_icon(self, muted: bool):
        self.muted = muted
        self.mute.setIcon(lineicons.icon("speaker-mute" if muted else "speaker", FG, 20))
        self.mute.setAccessibleName("Bunyikan" if muted else "Bisukan")

    def show_status(self):
        online, vpn = self.status.get("online", True), self.status.get("vpn", False)
        self._set_tile("wifi", bool(self.wifi), wifi_subtitle(self.wifi, online))
        self._set_tile("vpn", bool(vpn), "Tersambung" if vpn else "Tidak tersambung")
        self._set_tile("bluetooth", False, "Buka pengaturan")
        self._set_tile("fokus", False, "Buka pengaturan")
        self.battery.setText(battery_text(self.status.get("battery")))

    # ------------------------------------------------------------ volume & kecerahan
    def read_volume(self):
        v = audio.get_volume()
        self._volume_guard = True
        try:
            if v is None:
                self.volume.setEnabled(False)
                self.volume_text.setText("–")
                self.device.setText("Tidak ada perangkat suara")
                return
            self.volume.setEnabled(True)
            if not self.volume.isSliderDown():
                self.volume.setValue(round(v.level * 100))
            self.volume_text.setText(str(self.volume.value()))
            self._set_mute_icon(v.muted)
            self.device.setText((v.device or "Speaker") + "  ›")
        finally:
            self._volume_guard = False

    def _volume_changed(self, value: int):
        self.volume_text.setText(str(value))
        if not self._volume_guard:
            audio.set_volume(value / 100)
            self._set_mute_icon(value == 0)

    def toggle_mute(self):
        v = audio.get_volume()
        if v is not None:
            audio.set_muted(not v.muted)
        self.read_volume()

    def _brightness_ready(self, value):
        if value is None:
            if not self.bright_row.isHidden():
                self.bright_row.hide()
                if self.isVisible() and not self.motion.closing and hasattr(self, "_anchor"):
                    self.move(self._fit())            # tanpa celah bekas baris kecerahan
            return
        if not hasattr(self, "_anchor"):
            return
        self.brightness.blockSignals(True)
        self.brightness.setValue(value)
        self.brightness.blockSignals(False)
        self.bright_text.setText(str(value))
        self.bright_row.show()
        if self.isVisible() and not self.motion.closing:
            self.move(self._fit())
            if self._glass_on:
                self._apply_glass()

    def _brightness_released(self):
        background.run(scr.set_brightness, self.brightness.value(), key="kecerahan",
                       what="atur kecerahan")

    def _wifi_ready(self, name):
        self.wifi = name
        self.show_status()

    # ------------------------------------------------------------ buka / tutup
    def open_settings(self, key: str):
        self.opener(SETTINGS[key])
        self.dismiss()

    def _action_center(self):
        self.dismiss()
        if self.api is not None:
            from . import winapi
            self.api.press(winapi.VK_LWIN, winapi.KEY_A)

    def open_at(self, anchor: QPoint, screen, status: dict | None = None):
        """Buka di atas titik `anchor` (pojok kanan atas pulau kanan), tetap di dalam layar."""
        if status:
            self.status = dict(status)
        self._anchor, self._screen = QPoint(anchor), screen
        self.show_status()
        self.read_volume()
        background.run(scr.read_wifi, done=self._wifi_ready, key="wifi", what="baca Wi-Fi")
        background.run(scr.read_brightness, done=self._brightness_ready, key="kecerahan-baca",
                       what="baca kecerahan")
        self.motion.show_at(self._fit())
        if self.glass != self._glass_on:
            self._apply_glass()
        self.raise_()
        self.activateWindow()
        self._volume_poll.start()

    def _fit(self) -> QPoint:
        """Tinggi mengikuti isi (baris kecerahan bisa muncul belakangan); tepi bawah tetap
        di atas pulau kanan."""
        geo = self._screen.availableGeometry()
        self.setFixedWidth(WIDTH)
        h = min(self.layout().sizeHint().height(), geo.height() - 16)
        self.setFixedHeight(h)
        x = max(geo.x() + 8, min(self._anchor.x() - WIDTH, geo.right() - WIDTH - 8))
        y = max(geo.y() + 8, min(self._anchor.y() - h - 8, geo.bottom() - h - 8))
        return QPoint(x, y)

    def toggle_at(self, anchor: QPoint, screen, status: dict | None = None):
        if self.isVisible() and not self.motion.closing:
            self.dismiss()
        elif time.monotonic() - self._hidden_at > 0.3:   # klik yang menutup panel tidak membuka lagi
            self.open_at(anchor, screen, status)

    def dismiss(self):
        self._volume_poll.stop()
        self.motion.hide()

    def changeEvent(self, e):
        if e.type() == e.Type.ActivationChange and not self.isActiveWindow() and self.isVisible() \
                and not self.motion.closing:
            self.dismiss()
            self._hidden_at = time.monotonic()
        super().changeEvent(e)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.dismiss()
        else:
            super().keyPressEvent(e)
