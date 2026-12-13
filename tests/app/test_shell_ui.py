"""Tes taskbar pengganti: pengaman taskbar asli, tata letak pulau, klik, dan Windows asli."""
from __future__ import annotations

import json
import os
import sys

import pytest

from olympus.shell.model import Pin, WinInfo
from olympus.shell.taskbar import NativeTaskbar


class FakeApi:
    """Pengganti shell/winapi.py untuk tes."""
    VK_LWIN = 0x5B

    def __init__(self, autohide=False):
        self.autohide = autohide
        self.visible = True
        self.windows = []
        self.fg = 0
        self.calls = []

    # taskbar asli
    def get_autohide(self):
        return self.autohide

    def set_autohide(self, on):
        self.autohide = on

    def set_native_taskbar_visible(self, v, primary_only=True):
        self.visible = v

    def native_taskbar_visible(self):
        return self.visible

    # jendela
    def list_windows(self):
        return list(self.windows)

    def foreground(self):
        return self.fg

    def activate(self, h):
        self.calls.append(("activate", h))

    def minimize(self, h):
        self.calls.append(("minimize", h))

    def close_window(self, h):
        self.calls.append(("close", h))

    def launch(self, p):
        self.calls.append(("launch", p))

    def press(self, *vks):
        self.calls.append(("press",) + vks)

    def register_hotkey(self, *a):
        return True

    def unregister_hotkey(self, *a):
        pass


# ---------------------------------------------------------------- pengaman taskbar
def test_take_over_and_release_restore_user_setting(tmp_path):
    api = FakeApi(autohide=False)
    tb = NativeTaskbar(tmp_path, api)
    tb.take_over()
    assert api.autohide is True and api.visible is False
    assert json.loads((tmp_path / "taskbar.json").read_text()) == {"active": True, "autohide_original": False}
    api.visible = True                 # Explorer memunculkan taskbar lagi
    tb.ensure_hidden()
    assert api.visible is False
    tb.peek(True)
    tb.ensure_hidden()
    assert api.visible is True         # sedang diintip: tidak disembunyikan
    tb.release()
    assert api.autohide is False and api.visible is True
    assert not (tmp_path / "taskbar.json").exists()


def test_user_who_already_uses_autohide_keeps_it(tmp_path):
    api = FakeApi(autohide=True)
    tb = NativeTaskbar(tmp_path, api)
    tb.take_over()
    tb.release()
    assert api.autohide is True


def test_crash_leftover_keeps_true_original(tmp_path):
    """Setelah crash, autohide di Windows sudah kita nyalakan; nilai asli diambil dari file."""
    (tmp_path / "taskbar.json").write_text(json.dumps({"active": True, "autohide_original": False}))
    api = FakeApi(autohide=True)
    tb = NativeTaskbar(tmp_path, api)
    tb.take_over()
    tb.release()
    assert api.autohide is False


def test_launcher_watchdog_clears_state(tmp_path):
    from olympus_launcher.watchdog import restore_taskbar
    (tmp_path / "taskbar.json").write_text(json.dumps({"active": True, "autohide_original": True}))
    restore_taskbar(tmp_path)
    assert not (tmp_path / "taskbar.json").exists()


def test_boot_restores_leftover_before_start(tmp_path):
    import importlib.machinery
    import importlib.util
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    loader = importlib.machinery.SourceFileLoader("boot_t", str(root / "boot" / "boot.pyw"))
    spec = importlib.util.spec_from_loader("boot_t", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    b = mod.Boot(tmp_path)
    (tmp_path / "state" / "taskbar.json").write_text(json.dumps({"autohide_original": False}))
    assert b.restore_taskbar() is True
    assert not (tmp_path / "state" / "taskbar.json").exists()
    assert b.restore_taskbar() is False
    assert mod.main(["--home", str(tmp_path), "--restore-taskbar"]) == 0


# ---------------------------------------------------------------- tata letak
def test_layout_centered_and_shrinks(qapp_shell):
    from olympus.shell.islands import ISLAND_H, LEFT_W, MIN_SLOT, SLOT, compute_layout
    lay = compute_layout(1920, 5, 200)
    total = lay.right.right() - lay.left.left() + 1
    assert abs((lay.left.left() + total / 2) - 960) <= 1
    assert lay.left.width() == LEFT_W and lay.left.height() == ISLAND_H
    assert [s.width() for s in lay.slots] == [SLOT] * 5
    crowded = compute_layout(1280, 40, 200)
    assert all(s.width() >= MIN_SLOT for s in crowded.slots)
    assert crowded.slots[0].width() < SLOT


# ---------------------------------------------------------------- jendela pulau
@pytest.fixture(scope="module")
def qapp_shell():
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


CHROME = "C:\\Chrome\\chrome.exe"


@pytest.fixture
def islands(qapp_shell, tmp_path):
    from olympus.shell.islands import IslandsWindow
    from olympus.shell.pins import PinStore
    api = FakeApi()
    pins = PinStore(tmp_path / "pins.json").load(import_from=tmp_path / "kosong")
    pins.pins = [Pin("C:\\Windows\\explorer.exe", "", "File Explorer")]
    api.windows = [WinInfo(11, "Portal", CHROME), WinInfo(12, "Wiki", CHROME)]
    w = IslandsWindow(qapp_shell.primaryScreen(), pins, api)
    w.start()
    yield w, api, qapp_shell
    w.shutdown()
    w.deleteLater()
    from PySide6.QtCore import QCoreApplication, QEvent
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


@pytest.mark.gui
def test_islands_entries_and_geometry(islands):
    from olympus.shell.islands import RESERVE
    w, api, app = islands
    assert [e.name for e in w.entries] == ["File Explorer", "chrome"]
    geo = w.screen_.geometry()
    assert (w.y() + w.height(), w.width(), w.height()) == (geo.y() + geo.height(), geo.width(), RESERVE)
    assert not w.grab().isNull()


@pytest.mark.gui
def test_islands_clicks(islands):
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    w, api, app = islands

    def click(point, button=Qt.LeftButton):
        pos = QPointF(point)
        w.mouseReleaseEvent(QMouseEvent(QMouseEvent.Type.MouseButtonRelease, pos, pos,
                                        button, button, Qt.NoModifier))

    lay = w.layout_
    click(lay.slots[0].center())                       # pin tidak berjalan: buka
    assert api.calls[-1] == ("launch", "C:\\Windows\\explorer.exe")
    click(type(lay.left.topLeft())(lay.left.x() + 15, lay.left.y() + 25))
    assert api.calls[-1] == ("press", 0x5B)            # Mulai
    caret, status, clock = w._status_rects()
    click(clock.center())
    assert api.calls[-1] == ("press", 0x5B, 0x4E)     # Win+N
    click(status.center())
    assert api.calls[-1] == ("press", 0x5B, 0x41)     # Win+A
    api.windows = [WinInfo(11, "Portal", CHROME)]
    w.refresh(force=True)
    click(w.layout_.slots[1].center())                 # satu jendela: aktifkan
    assert api.calls[-1] == ("activate", 11)
    api.fg = 11
    w.refresh(force=True)
    click(w.layout_.slots[1].center())                 # sudah aktif: minimalkan
    assert api.calls[-1] == ("minimize", 11)


@pytest.mark.gui
def test_islands_pin_and_peek(islands):
    w, api, app = islands
    got = []
    w.peek_toggled.connect(got.append)
    caret, _, _ = w._status_rects()
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    pos = QPointF(caret.center())
    w.mouseReleaseEvent(QMouseEvent(QMouseEvent.Type.MouseButtonRelease, pos, pos,
                                    Qt.LeftButton, Qt.LeftButton, Qt.NoModifier))
    assert got == [True]
    w.pins.pin(CHROME, "Chrome")
    w.refresh(force=True)
    assert [e.pin is not None for e in w.entries] == [True, True]


@pytest.mark.gui
def test_shell_manager_toggle_and_emergency(qapp_shell, tmp_path):
    from olympus.config import Config
    from olympus.shell.manager import ShellManager
    from olympus_launcher.state import Layout
    api = FakeApi(autohide=False)
    cfg = Config(tmp_path / "s.json").load()
    m = ShellManager(cfg, Layout(tmp_path).ensure(), api)
    m.apply_config()
    assert not m.active and api.visible
    cfg["taskbar_aktif"] = True
    m.apply_config()
    assert m.active and not api.visible and api.autohide
    notes = []
    m.notify.connect(notes.append)
    m.emergency()
    assert not m.active and api.visible and api.autohide is False
    assert cfg["taskbar_aktif"] is False and notes
    m.shutdown()


@pytest.mark.skipif(sys.platform != "win32", reason="API Windows asli")
def test_real_windows_api_roundtrip(tmp_path):
    from olympus.shell import winapi
    wins = winapi.list_windows()
    assert all(isinstance(x, WinInfo) for x in wins)
    original = winapi.get_autohide()
    tb = NativeTaskbar(tmp_path)
    tb.take_over()
    tb.release()
    assert winapi.get_autohide() == original
