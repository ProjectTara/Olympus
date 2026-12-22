"""Wizard pertama kali: muncul sekali di perangkat yang belum punya settings.json.

Pilihan dasar (notch, taskbar, jalan saat masuk Windows) atau langsung impor pengaturan
dari perangkat lain. Semua bisa diubah lagi kapan saja dari menu ikon tray.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QDialog, QFileDialog, QHBoxLayout, QLabel,
                               QPushButton, QVBoxLayout)

from .. import APP_NAME, VERSION, autostart, transfer
from . import theme

STYLE = """
QDialog { background: #16182a; }
QLabel { color: #e9eaf5; font-size: 10.5pt; }
QLabel#judul { font-size: 18pt; font-weight: 700; color: #ffffff; }
QLabel#redup { color: #9a9db5; font-size: 9.5pt; }
QCheckBox { color: #e9eaf5; font-size: 10.5pt; spacing: 10px; padding: 4px 0; }
QPushButton { background: rgba(255,255,255,0.08); color: #f2f2f7; border: none; border-radius: 9px;
              padding: 8px 16px; font-size: 10pt; }
QPushButton:hover { background: rgba(255,255,255,0.15); }
QPushButton#utama { background: @ACCENT@; color: @ON@; font-weight: 600; }
QPushButton#utama:hover { background: @HOVER@; }
"""


class WelcomeWizard(QDialog):
    def __init__(self, config, pins=None, home: Path | None = None, parent=None, icons=None):
        super().__init__(parent)
        self.config, self.pins, self.home = config, pins, home
        self.icons = icons
        self.imported: transfer.ImportReport | None = None
        self.setWindowTitle(f"Selamat datang di {APP_NAME}")
        a = theme.accent()
        self.setStyleSheet(STYLE.replace("@ACCENT@", a.name()).replace("@ON@", theme.on_accent().name())
                           .replace("@HOVER@", a.lighter(112).name()))
        self.setMinimumWidth(480)
        self.setWindowFlag(Qt.WindowStaysOnTopHint)

        title = QLabel(f"Selamat datang di {APP_NAME}")
        title.setObjectName("judul")
        intro = QLabel("Pilih yang ingin dipakai di perangkat ini. Semuanya bisa diubah lagi "
                       "dari ikon Olympus di tray.")
        intro.setWordWrap(True)
        self.cb_notch = QCheckBox("Notch di tengah atas layar (media, jam, timer, clipboard)")
        self.cb_taskbar = QCheckBox("Ganti taskbar Windows dengan tiga pulau (beta)")
        self.cb_auto = QCheckBox("Jalankan Olympus saat masuk Windows")
        self.sync_from_config()
        self.cb_auto.setChecked(True)

        self.btn_import = QPushButton("Impor pengaturan dari perangkat lain…")
        self.btn_import.clicked.connect(self.choose_import)
        self.status = QLabel("")
        self.status.setObjectName("redup")
        self.status.setWordWrap(True)
        start = QPushButton("Mulai")
        start.setObjectName("utama")
        start.setDefault(True)
        start.clicked.connect(self.accept)

        foot = QHBoxLayout()
        foot.addWidget(self.btn_import)
        foot.addStretch()
        foot.addWidget(start)
        box = QVBoxLayout(self)
        box.setContentsMargins(26, 24, 26, 20)
        box.setSpacing(10)
        box.addWidget(title)
        box.addWidget(intro)
        box.addSpacing(6)
        for w in (self.cb_notch, self.cb_taskbar, self.cb_auto):
            box.addWidget(w)
        box.addSpacing(6)
        box.addWidget(self.status)
        ver = QLabel(f"{APP_NAME} {VERSION}")
        ver.setObjectName("redup")
        box.addWidget(ver)
        box.addLayout(foot)

    def sync_from_config(self):
        self.cb_notch.setChecked(self.config["notch_aktif"])
        self.cb_taskbar.setChecked(self.config["taskbar_aktif"])

    def choose_import(self):
        path, _ = QFileDialog.getOpenFileName(self, "Impor pengaturan Olympus", str(Path.home()),
                                              "Pengaturan Olympus (*.json)")
        if path:
            self.import_from(Path(path))

    def import_from(self, path: Path) -> bool:
        try:
            self.imported = transfer.import_data(transfer.read_file(path), self.config, self.pins,
                                                 icons=self.icons)
        except transfer.TransferError as e:
            self.status.setText(f"Impor gagal: {e}")
            return False
        self.sync_from_config()
        self.status.setText("Diimpor: " + self.imported.summary())
        return True

    def apply(self) -> bool:
        """Simpan pilihan. Kembali: autostart berhasil diatur (False di luar Windows)."""
        self.config["notch_aktif"] = self.cb_notch.isChecked()
        self.config["taskbar_aktif"] = self.cb_taskbar.isChecked()
        if self.cb_taskbar.isChecked():
            self.config["sudah_lihat_petunjuk_taskbar"] = True   # wizard sudah menjelaskan
        self.config.save()
        if self.home is None:
            return False
        return autostart.set_enabled(self.cb_auto.isChecked(), self.home)
