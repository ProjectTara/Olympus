"""Jendela Pengaturan: semua pengaturan Olympus di satu tempat, berkategori.

Menggantikan submenu tray yang bertingkat. Setiap perubahan langsung berlaku lewat callback
yang sama dengan menu lama (TrayApp._on_setting), jadi perilakunya identik. Jendela membaca
ulang nilai saat dibuka (`refresh`), sehingga perubahan dari tempat lain (klik kanan pulau,
impor) ikut tampil.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from PySide6.QtCore import QRectF, QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QPushButton, QScrollArea, QStackedWidget,
                               QVBoxLayout, QWidget)

from . import backdrop, menustyle, motion, theme
from .menus import CHOICE_MENUS, TASKBAR_CHOICES

STYLE = """
QWidget#root { background: #181a26; }
QScrollArea, QWidget#halaman { background: #181a26; }
QWidget { color: #f2f2f7; font-size: 10pt; }
QListWidget#side { background: #1d1f2d; border: none; padding: 14px 8px; outline: 0; }
QListWidget#side::item { padding: 10px 14px; border-radius: 8px; margin: 1px 0; color: #d8d9e6; }
QListWidget#side::item:hover { background: rgba(255,255,255,0.05); }
QListWidget#side::item:selected { background: rgba(255,255,255,0.09); color: #ffffff; }
QLabel#judul { font-size: 18pt; font-weight: 600; }
QLabel#keterangan { color: #a6a9c2; font-size: 9pt; }
QLabel#bagian { color: #a6a9c2; font-size: 9pt; font-weight: 600; margin-top: 8px; }
QWidget#baris { background: rgba(255,255,255,0.04); border-radius: 10px; }
QPushButton { background: rgba(255,255,255,0.08); border: none; border-radius: 7px;
              padding: 7px 14px; }
QPushButton:hover { background: rgba(255,255,255,0.14); }
QPushButton#seg { border-radius: 6px; padding: 6px 14px; background: transparent; color: #cfd0e0; }
QPushButton#seg:hover { background: rgba(255,255,255,0.08); }
QPushButton#seg:checked { background: @ACCENT@; color: @ON@; }
QWidget#segbox { background: rgba(255,255,255,0.07); border-radius: 8px; }
QScrollArea { border: none; background: transparent; }
"""

PAGES = ["Umum", "Notch", "Taskbar", "Menu Mulai", "Tampilan", "Perangkat ini", "Update"]


class Toggle(QAbstractButton):
    """Sakelar nyala/mati dengan kenop yang bergeser halus; warna aksen saat nyala."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self._k = 0.0
        self._anim = QVariantAnimation(self, duration=motion.HOVER_MS + 40)
        self._anim.valueChanged.connect(self._set_k)
        self.toggled.connect(self._animate)

    def sizeHint(self):
        return QSize(44, 24)

    def _set_k(self, v):
        self._k = float(v)
        self.update()

    def _animate(self, on: bool):
        if not theme.animations_enabled() or not self.isVisible():
            self._anim.stop()
            self._set_k(1.0 if on else 0.0)
            return
        self._anim.stop()
        self._anim.setStartValue(self._k)
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def setChecked(self, on: bool):
        super().setChecked(on)
        if self._anim.state() != QVariantAnimation.Running:
            self._set_k(1.0 if on else 0.0)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(0, 0, 44, 24).translated((self.width() - 44) / 2, (self.height() - 24) / 2)
        off, on = QColor(255, 255, 255, 46), theme.accent()
        k = self._k
        bg = QColor(round(off.red() + (on.red() - off.red()) * k),
                    round(off.green() + (on.green() - off.green()) * k),
                    round(off.blue() + (on.blue() - off.blue()) * k),
                    round(off.alpha() + (255 - off.alpha()) * k))
        p.setPen(Qt.NoPen)
        p.setBrush(bg if self.isEnabled() else QColor(255, 255, 255, 25))
        p.drawRoundedRect(r, 12, 12)
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QRectF(r.x() + 3 + 20 * k, r.y() + 3, 18, 18))


class Segmented(QWidget):
    """Pilihan bersebelahan (mis. Kecil / Sedang / Besar)."""
    chosen = Signal(str)

    def __init__(self, options: list[tuple[str, str]], parent=None):
        super().__init__(parent)
        self.setObjectName("segbox")
        self.setAttribute(Qt.WA_StyledBackground)
        box = QHBoxLayout(self)
        box.setContentsMargins(3, 3, 3, 3)
        box.setSpacing(2)
        self.group = QButtonGroup(self)
        self.buttons: dict[str, QPushButton] = {}
        for value, label in options:
            b = QPushButton(label)
            b.setObjectName("seg")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, v=value: self.chosen.emit(v))
            self.group.addButton(b)
            self.buttons[value] = b
            box.addWidget(b)

    def set_value(self, value: str):
        b = self.buttons.get(value)
        if b is not None:
            b.setChecked(True)

    def value(self) -> str:
        return next((v for v, b in self.buttons.items() if b.isChecked()), "")


@dataclass
class Actions:
    """Hal yang dikerjakan TrayApp (jendela ini hanya memanggilnya)."""
    on_change: Callable[[str, object], None]
    autostart_get: Callable[[], bool] = lambda: False
    autostart_set: Callable[[bool], None] = lambda on: None
    previews_set: Callable[[bool], None] = lambda on: None
    export: Callable[[], None] = lambda: None
    import_: Callable[[], None] = lambda: None
    check_update: Callable[[], None] = lambda: None
    copy_info: Callable[[], None] = lambda: None
    open_logs: Callable[[], None] = lambda: None
    version: str = ""
    has_notch: bool = True
    has_shell: bool = True
    extra: dict = field(default_factory=dict)


SHORT = {   # label pendek untuk pilihan yang judulnya panjang di menu lama
    "perilaku_notch": [("mengalah", "Mengalah"), ("pesan_ruang", "Pesan ruang"), ("selalu_di_atas", "Tetap di atas")],
    "jam_notch": [("selalu", "Selalu"), ("tanpa_media", "Tanpa media"), ("mati", "Mati")],
    "monitor_notch": [("utama", "Utama saja"), ("semua", "Semua")],
    "buka_kartu": [("arahkan", "Saat diarahkan"), ("klik", "Saat diklik")],
    "bentuk_notch": [("notch", "Notch"), ("island", "Dynamic Island")],
    "monitor_taskbar": [("semua", "Semua"), ("utama", "Utama saja")],
}
HELP = {
    "perilaku_notch": "Saat jendela menutupi notch. Mengalah: jadi garis tipis (disarankan).",
    "jam_notch": "Jam di notch",
    "monitor_notch": "Monitor yang menampilkan notch",
    "buka_kartu": "Kapan kartu notch terbuka",
    "ukuran_taskbar": "Ukuran",
    "posisi_ikon_taskbar": "Posisi ikon",
    "monitor_taskbar": "Monitor yang menampilkan taskbar",
}


class SettingsWindow(QWidget):
    def __init__(self, config, actions: Actions, parent=None):
        super().__init__(parent, Qt.Window)
        self.setObjectName("root")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setWindowTitle("Pengaturan Olympus")
        self.resize(900, 600)
        self.config, self.actions = config, actions
        self.toggles: dict[str, Toggle] = {}
        self.segs: dict[str, Segmented] = {}
        self.apply_theme()
        theme.current().changed.connect(self.apply_theme)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.side = QListWidget()
        self.side.setObjectName("side")
        self.side.setFixedWidth(220)
        self.stack = QStackedWidget()
        outer.addWidget(self.side)
        outer.addWidget(self.stack, 1)
        self.pages: dict[str, QWidget] = {}
        for name in PAGES:
            self.side.addItem(QListWidgetItem(name))
            page, body = self._page(name)
            self.pages[name] = page
            getattr(self, "_build_" + name.lower().replace(" ", "_"))(body)
            body.addStretch(1)
            self.stack.addWidget(page)
        self.side.currentRowChanged.connect(self._go)
        self.side.setCurrentRow(0)
        self.refresh()

    # ------------------------------------------------------------ susunan
    def apply_theme(self):
        a = theme.accent()
        self.setStyleSheet(STYLE.replace("@ACCENT@", a.name()).replace("@ON@", theme.on_accent().name())
                           + menustyle.GLOBAL_QSS)
        for t in getattr(self, "toggles", {}).values():
            t.update()
        if hasattr(self, "accent_label"):
            self.refresh()

    def _page(self, title: str):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        inner.setObjectName("halaman")
        inner.setAttribute(Qt.WA_StyledBackground)
        body = QVBoxLayout(inner)
        body.setContentsMargins(32, 28, 32, 24)
        body.setSpacing(8)
        head = QLabel(title)
        head.setObjectName("judul")
        body.addWidget(head)
        body.addSpacing(10)
        scroll.setWidget(inner)
        return scroll, body

    def _row(self, body, title: str, help_text: str, control: QWidget):
        row = QWidget()
        row.setObjectName("baris")
        row.setAttribute(Qt.WA_StyledBackground)
        h = QHBoxLayout(row)
        h.setContentsMargins(18, 12, 18, 12)
        text = QVBoxLayout()
        text.setSpacing(2)
        t = QLabel(title)
        t.setWordWrap(True)
        text.addWidget(t)
        if help_text:
            d = QLabel(help_text)
            d.setObjectName("keterangan")
            d.setWordWrap(True)
            text.addWidget(d)
        h.addLayout(text, 1)
        h.addWidget(control, 0, Qt.AlignRight | Qt.AlignVCenter)
        body.addWidget(row)
        return row

    def _section(self, body, text: str):
        lab = QLabel(text.upper())
        lab.setObjectName("bagian")
        body.addWidget(lab)

    def _toggle(self, body, key: str, title: str, help_text: str = "", handler=None):
        t = Toggle()
        t.toggled.connect(handler or (lambda on, k=key: self._changed(k, on)))
        self.toggles[key] = t
        self._row(body, title, help_text, t)
        return t

    def _choice(self, body, key: str, title: str, options, help_text: str = ""):
        seg = Segmented(SHORT.get(key, options))
        seg.chosen.connect(lambda v, k=key: self._changed(k, v))
        self.segs[key] = seg
        self._row(body, title, help_text, seg)
        return seg

    def _button(self, body, title: str, help_text: str, label: str, fn):
        b = QPushButton(label)
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(lambda: fn())
        self._row(body, title, help_text, b)
        return b

    # ------------------------------------------------------------ halaman
    def _build_umum(self, body):
        self._toggle(body, "_autostart", "Jalan saat masuk Windows", "Olympus dibuka otomatis setelah login.",
                     handler=lambda on: self.actions.autostart_set(on))
        if self.actions.has_notch:
            self._toggle(body, "notch_aktif", "Notch", "Notch di tengah atas layar.")
        if self.actions.has_shell:
            self._toggle(body, "taskbar_aktif", "Taskbar Olympus (beta)",
                         "Ganti tampilan taskbar Windows dengan tiga pulau. Darurat: Ctrl+Alt+Shift+T.")

    def _build_notch(self, body):
        if not self.actions.has_notch:
            body.addWidget(QLabel("Notch tidak tersedia di sesi ini."))
            return
        titles = {k: t for k, t, _o in CHOICE_MENUS}
        opts = {k: o for k, _t, o in CHOICE_MENUS}
        self._choice(body, "bentuk_notch", "Bentuk", opts["bentuk_notch"],
                     "Fungsi sama. Dynamic Island mengambang sedikit di bawah tepi layar.")
        self._choice(body, "perilaku_notch", "Saat jendela menutupi notch", opts["perilaku_notch"],
                     "Mengalah: jadi garis tipis, klik tembus ke jendela di bawahnya.")
        self._choice(body, "jam_notch", titles["jam_notch"], opts["jam_notch"])
        self._toggle(body, "jam_detik", "Jam notch pakai detik")
        self._choice(body, "monitor_notch", "Monitor", opts["monitor_notch"])
        self._choice(body, "buka_kartu", "Buka kartu", opts["buka_kartu"])
        self._toggle(body, "lirik_lagu", "Lirik lagu",
                     "Baris lirik tampil di notch saat lagu diputar. Judul dan artis dikirim ke "
                     "lrclib.net; lirik tidak disimpan.")
        self._toggle(body, "live_activity", "Live Activity", "Charger, internet putus/kembali, VPN.")
        self._toggle(body, "riwayat_clip", "Riwayat clipboard", "Tab Clip menyimpan teks yang disalin.")

    def _build_taskbar(self, body):
        if not self.actions.has_shell:
            body.addWidget(QLabel("Taskbar tidak tersedia di sesi ini."))
            return
        for key, title, options in TASKBAR_CHOICES:
            self._choice(body, key, title, options)
        self._toggle(body, "taskbar_sembunyi_otomatis", "Sembunyikan otomatis",
                     "Taskbar turun; muncul saat kursor di tepi bawah layar.")
        self._toggle(body, "jam_taskbar_detik", "Jam pakai detik")
        self._choice(body, "animasi_minimalkan", "Animasi minimalkan",
                     [("scale", "Scale"), ("genie", "Genie"), ("bawaan", "Bawaan Windows")],
                     "Seperti macOS: jendela masuk ke ikonnya. Genie lebih berat dari Scale.")

    def _build_menu_mulai(self, body):
        if not self.actions.has_shell:
            body.addWidget(QLabel("Menu Mulai tersedia bersama Taskbar Olympus."))
            return
        self._toggle(body, "tombol_win_mulai", "Tombol Win membuka Menu Mulai Olympus",
                     "Memakai hook keyboard. Matikan kalau antivirus kantor mempermasalahkannya.")

    def _build_tampilan(self, body):
        self.accent_label = QLabel()
        self._row(body, "Warna aksen", "Ikut warna aksen Windows (Pengaturan > Personalisasi > Warna).",
                  self.accent_label)
        self._toggle(body, "kaca_buram", "Kaca buram (acrylic)",
                     "Latar tembus buram di taskbar dan Menu Mulai. Sedikit lebih berat untuk kartu grafis.")
        self.anim_label = QLabel()
        self._row(body, "Animasi", "Ikut setelan \"Efek animasi\" Windows (Aksesibilitas > Efek visual).",
                  self.anim_label)

    def _build_perangkat_ini(self, body):
        self._toggle(body, "ikut_pratinjau", "Ikut versi pratinjau",
                     "Tetap wajib bertanda tangan. Dimatikan: menunggu rilis resmi berikutnya.",
                     handler=lambda on: self.actions.previews_set(on))
        self._button(body, "Ekspor pengaturan", "Simpan pengaturan, pin, dan ikon ke file untuk perangkat lain.",
                     "Ekspor…", self.actions.export)
        self._button(body, "Impor pengaturan", "Muat pengaturan dari file ekspor.", "Impor…",
                     self.actions.import_)

    def _build_update(self, body):
        self.version_label = QLabel(self.actions.version)
        self._row(body, "Versi terpasang", "", self.version_label)
        self.check_button = self._button(body, "Cek update", "Hanya rilis bertanda tangan yang dipasang.",
                                         "Cek sekarang", self.actions.check_update)
        self._button(body, "Laporan masalah", "Salin info Olympus untuk ditempel di chat.",
                     "Salin info", self.actions.copy_info)
        self._button(body, "Log", "Folder catatan Olympus.", "Buka folder", self.actions.open_logs)

    # ------------------------------------------------------------ nilai
    def _changed(self, key, value):
        self.actions.on_change(key, value)

    def _go(self, row: int):
        self.stack.setCurrentIndex(row)

    def show_page(self, name: str):
        if name in PAGES:
            self.side.setCurrentRow(PAGES.index(name))

    def refresh(self):
        """Baca ulang semua nilai (tanpa memicu perubahan)."""
        for key, t in self.toggles.items():
            if key == "_autostart":
                value = self.actions.autostart_get()
            else:
                value = bool(self.config[key])
            t.blockSignals(True)
            t.setChecked(value)
            t.blockSignals(False)
        for key, seg in self.segs.items():
            seg.set_value(self.config[key])
        if hasattr(self, "accent_label"):
            self.accent_label.setText(f"<span style='color:{theme.accent().name()}'>●</span> "
                                      f"{theme.accent().name()}")
            self.anim_label.setText("Nyala" if theme.animations_enabled() else "Mati")

    def showEvent(self, e):
        backdrop.dark_titlebar(int(self.winId()))
        super().showEvent(e)

    def open(self, page: str | None = None):
        self.refresh()
        if page:
            self.show_page(page)
        self.show()
        self.raise_()
        self.activateWindow()
