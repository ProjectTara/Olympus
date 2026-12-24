"""Jendela Pengaturan: semua pengaturan di satu tempat, langsung berlaku."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QColor  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from olympus.config import Config  # noqa: E402
from olympus.ui import theme  # noqa: E402
from olympus.ui.settings import PAGES, Actions, SettingsWindow  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def win(qapp, tmp_path):
    cfg = Config(tmp_path / "s.json").load()
    changed, calls = [], []

    def on_change(k, v):
        cfg[k] = v
        changed.append((k, v))
    acts = Actions(on_change=on_change, autostart_get=lambda: True,
                   autostart_set=lambda on: calls.append(("auto", on)),
                   previews_set=lambda on: calls.append(("pratinjau", on)),
                   check_update=lambda: calls.append(("cek",)), version="Olympus v9")
    w = SettingsWindow(cfg, acts)
    yield w, cfg, changed, calls
    w.close()


def test_pages_and_initial_values(win):
    w, cfg, _changed, _calls = win
    assert [w.side.item(i).text() for i in range(w.side.count())] == PAGES
    assert w.toggles["_autostart"].isChecked()                # dari autostart_get
    assert w.segs["ukuran_taskbar"].value() == cfg["ukuran_taskbar"]
    assert w.segs["perilaku_notch"].value() == "mengalah"
    w.show_page("Tampilan")
    assert w.stack.currentWidget() is w.pages["Tampilan"]


def test_changes_go_through_callback(win):
    w, cfg, changed, calls = win
    w.segs["ukuran_taskbar"].buttons["besar"].click()
    w.toggles["taskbar_sembunyi_otomatis"].click()
    w.toggles["kaca_buram"].click()
    w.segs["jam_notch"].buttons["mati"].click()
    assert changed == [("ukuran_taskbar", "besar"), ("taskbar_sembunyi_otomatis", True),
                       ("kaca_buram", True), ("jam_notch", "mati")]
    w.toggles["_autostart"].click()
    w.toggles["ikut_pratinjau"].click()
    w.check_button.click()
    assert calls == [("auto", False), ("pratinjau", True), ("cek",)]


def test_refresh_reads_config_without_emitting(win):
    w, cfg, changed, _calls = win
    cfg["posisi_ikon_taskbar"] = "kiri"
    cfg["jam_taskbar_detik"] = True
    w.refresh()
    assert w.segs["posisi_ikon_taskbar"].value() == "kiri"
    assert w.toggles["jam_taskbar_detik"].isChecked() and changed == []


def test_follows_accent(win, monkeypatch):
    w, *_ = win
    monkeypatch.setattr(theme.current(), "accent", QColor("#22c55e"))
    w.apply_theme()
    assert "#22c55e" in w.styleSheet() and "#22c55e" in w.accent_label.text()
