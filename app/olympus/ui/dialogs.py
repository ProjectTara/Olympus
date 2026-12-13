"""Dialog konfirmasi dengan tombol berbahasa Indonesia.

QMessageBox.question/information memakai tombol standar Qt ("Yes", "No", "OK") yang
tidak diterjemahkan karena Olympus tidak memuat translator Qt. Semua dialog memakai
modul ini supaya seluruh UI berbahasa Indonesia.
"""
from __future__ import annotations

from PySide6.QtWidgets import QMessageBox

APP_TITLE = "Olympus"


def build_question(parent, text: str, yes: str = "Ya", no: str = "Batal",
                   title: str = APP_TITLE):
    """Kembalikan (kotak, tombol_ya, tombol_tidak). Tombol bawaan = tidak (aman)."""
    box = QMessageBox(QMessageBox.Question, title, text, QMessageBox.NoButton, parent)
    yes_btn = box.addButton(yes, QMessageBox.AcceptRole)
    no_btn = box.addButton(no, QMessageBox.RejectRole)
    box.setDefaultButton(no_btn)
    box.setEscapeButton(no_btn)
    return box, yes_btn, no_btn


def ask(parent, text: str, yes: str = "Ya", no: str = "Batal", title: str = APP_TITLE) -> bool:
    box, yes_btn, _ = build_question(parent, text, yes, no, title)
    box.exec()
    return box.clickedButton() is yes_btn


def info(parent, text: str, title: str = APP_TITLE):
    box = QMessageBox(QMessageBox.Information, title, text, QMessageBox.NoButton, parent)
    box.setDefaultButton(box.addButton("Tutup", QMessageBox.AcceptRole))
    box.exec()
