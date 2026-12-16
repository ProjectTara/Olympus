"""Dialog "Ganti ikon": pilih file ikon atau ikon bawaan Windows.

Ikon bawaan dibaca dari imageres.dll di thread latar (dialog langsung tampil). File pilihan
boleh .png .ico .jpg (satu ikon) atau .exe .dll (semua ikon di dalamnya ditampilkan).
"""
from __future__ import annotations

import os
import sys

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QImage
from PySide6.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QLabel, QListView, QListWidget,
                               QListWidgetItem, QPushButton, QVBoxLayout)

from .. import background
from ..shell.customicons import load_icon_file
from ..shell.sharp import sharp_pixmap

FILTER = "Ikon (*.png *.ico *.jpg *.jpeg *.exe *.dll *.icl);;Semua file (*)"


def builtin_source() -> str:
    return os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "imageres.dll")


class IconPicker(QDialog):
    def __init__(self, app_name: str, parent=None, builtin=None):
        super().__init__(parent)
        self.setWindowTitle(f"Ganti ikon: {app_name}")
        self.setMinimumSize(560, 460)
        self.images: list[QImage] = []
        self.chosen: QImage | None = None
        self._builtin = builtin if builtin is not None else (
            (lambda: load_icon_file(builtin_source())) if sys.platform == "win32" else (lambda: []))

        title = QLabel(f"<b>{app_name}</b><br>Aplikasi dan pintasannya tidak berubah; hanya ikon "
                       "di Olympus yang diganti.")
        title.setWordWrap(True)
        self.btn_file = QPushButton("Pilih file… (.png .ico .exe .dll)")
        self.btn_file.clicked.connect(self.choose_file)
        self.status = QLabel("Memuat ikon bawaan Windows…")
        self.list = QListWidget()
        self.list.setViewMode(QListView.IconMode)
        self.list.setIconSize(QSize(48, 48))
        self.list.setGridSize(QSize(68, 68))
        self.list.setResizeMode(QListView.Adjust)
        self.list.setMovement(QListView.Static)
        self.list.itemSelectionChanged.connect(self._sync)
        self.list.itemDoubleClicked.connect(lambda _i: self.accept_choice())
        self.btn_ok = QPushButton("Pakai")
        self.btn_ok.setDefault(True)
        self.btn_ok.clicked.connect(self.accept_choice)
        self.btn_cancel = QPushButton("Batal")
        self.btn_cancel.clicked.connect(self.reject)
        row = QHBoxLayout()
        row.addWidget(self.btn_file)
        row.addWidget(self.status, 1)
        bottom = QHBoxLayout()
        bottom.addStretch()
        bottom.addWidget(self.btn_cancel)
        bottom.addWidget(self.btn_ok)
        box = QVBoxLayout(self)
        box.addWidget(title)
        box.addLayout(row)
        box.addWidget(self.list, 1)
        box.addLayout(bottom)
        self._sync()
        background.run(self._builtin, done=self._loaded, what="ikon bawaan Windows",
                       failed=lambda _e: self._loaded([]))

    def _loaded(self, images: list[QImage]):
        if self.images:            # pengguna sudah memilih file lebih dulu
            return
        self.show_images(images)
        self.status.setText("Ikon bawaan Windows" if images else "Pilih file ikon.")

    def show_images(self, images: list[QImage]):
        self.images = list(images)
        self.list.clear()
        dpr = self.devicePixelRatioF()
        for i, img in enumerate(self.images):
            it = QListWidgetItem(QIcon(sharp_pixmap(img, 48, dpr)), "")
            it.setData(Qt.UserRole, i)
            self.list.addItem(it)
        if len(self.images) == 1:
            self.list.setCurrentRow(0)
        self._sync()

    def choose_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Pilih ikon", "", FILTER)
        if path:
            self.load_file(path)

    def load_file(self, path: str):
        self.status.setText("Membaca file…")
        background.run(load_icon_file, path, done=lambda imgs: self._file_loaded(path, imgs),
                       what="ikon dari file", failed=lambda _e: self._file_loaded(path, []))

    def _file_loaded(self, path: str, images: list[QImage]):
        name = os.path.basename(path)
        if not images:
            self.status.setText(f"{name}: tidak ada ikon yang bisa dibaca.")
            return
        self.show_images(images)
        self.status.setText(f"{name}: {len(images)} ikon")

    def _sync(self):
        self.btn_ok.setEnabled(bool(self.list.selectedItems()))

    def accept_choice(self):
        items = self.list.selectedItems()
        if not items:
            return
        self.chosen = self.images[items[0].data(Qt.UserRole)]
        self.accept()


def pick_icon(app_name: str, parent=None) -> QImage | None:
    dlg = IconPicker(app_name, parent)
    return dlg.chosen if dlg.exec() == QDialog.Accepted else None
