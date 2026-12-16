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
        self.last_primary_only = primary_only

    def native_taskbar_visible(self, primary_only=True):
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

    over_shell = False
    overflow_ok = True
    revealed = True
    shell_focus = False
    flyout = 0

    def shell_has_focus(self):
        return self.shell_focus

    def dismiss_shell_focus(self):
        if self.shell_focus:
            self.calls.append(("esc",))
            self.shell_focus = False

    def is_window(self, h):
        return bool(h)

    def desktop_window(self):
        return 9

    def bring_to_top(self, h):
        self.calls.append(("top", h))
    flyout_rect = (1700, 900, 1914, 1030)
    sticky = True

    def overflow_window(self):
        return self.flyout

    def window_rect(self, h):
        if h and h == self.flyout:
            return self.flyout_rect
        return (0, 1010, 1920, 1080)          # jendela pulau

    def monitor_rect(self, h):
        return (0, 0, 1920, 1080)

    def move_window(self, h, x, y):
        self.calls.append(("move", h, x, y))
        if self.sticky:
            l, t, r, b = self.flyout_rect
            self.flyout_rect = (x, y, x + r - l, y + b - t)

    @staticmethod
    def place_above(*a, **k):
        from olympus.shell.winapi import place_above
        return place_above(*a, **k)

    def native_taskbar_revealed(self):
        return self.revealed

    def focus_tray(self):
        self.calls.append(("focus_tray",))

    def open_overflow_if_safe(self):
        self.calls.append(("overflow", self.overflow_ok))
        return self.overflow_ok

    def cursor_over_shell(self):
        return self.over_shell

    def lock_workstation(self):
        self.calls.append(("lock",))

    def sign_out(self):
        self.calls.append(("signout",))

    def power(self, action):
        self.calls.append(("power", action))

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
    assert api.visible is True and api.autohide is True    # diintip: autohide tidak diubah
    tb.force_reveal()                                       # cadangan kalau Win+B gagal
    assert api.autohide is False and tb.forced
    tb.peek(False)
    assert api.visible is False and api.autohide is True and not tb.forced
    tb.peek(True)
    tb.release()                                            # keluar saat diintip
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
    click(lay.slots[0].center())                       # pin tidak berjalan: buka (thread latar)
    from olympus import background
    assert background.wait()
    assert api.calls[-1] == ("launch", "C:\\Windows\\explorer.exe")
    starts = []
    w.start_requested.connect(lambda anchor, screen: starts.append(screen))
    click(type(lay.left.topLeft())(lay.left.x() + 15, lay.left.y() + 25))
    assert starts == [w.screen_]                       # Mulai: menu Mulai Olympus, bukan tombol Win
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
    w.peek_requested.connect(lambda: got.append(1))
    caret, _, _ = w._status_rects()
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    pos = QPointF(caret.center())
    w.mouseReleaseEvent(QMouseEvent(QMouseEvent.Type.MouseButtonRelease, pos, pos,
                                    Qt.LeftButton, Qt.LeftButton, Qt.NoModifier))
    assert got == [1] and w.peeking is False      # status dipegang ShellManager
    w.set_peek_visual(True)
    assert w.peeking and not w.grab().isNull()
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
    assert api.last_primary_only is False            # bawaan: semua monitor
    cfg["monitor_taskbar"] = "utama"
    m.apply_config(force=True)
    assert m.active and api.last_primary_only is True
    # tombol ^: satu status, hitung mundur berhenti selama kursor di taskbar/panel ikon
    from olympus.shell import manager as mgr
    w = next(iter(m.windows.values()))
    w.peek_requested.emit()
    assert m.peeking and w.peeking and api.visible and api.autohide is True   # tanpa lompatan
    assert ("focus_tray",) in api.calls
    api.over_shell = True
    for _ in range(100):
        m._on_peek_tick()
    assert m.peeking and m.peek_left == mgr.PEEK_SECONDS
    api.over_shell = False
    for _ in range(int(mgr.PEEK_SECONDS * 1000 / mgr.PEEK_TICK_MS)):
        m._on_peek_tick()
    assert not m.peeking and not w.peeking and not api.visible and api.autohide
    m._open_overflow()                                 # terlambat: tidak menekan Enter
    assert ("overflow", True) not in api.calls
    w.peek_requested.emit()
    m._open_overflow()
    assert api.calls[-1] == ("overflow", True) and api.autohide is True
    # panel ikon tersembunyi dipindah ke atas tombol ^ (piksel fisik)
    api.flyout = 77
    m._place_flyout()
    x, top, _h = w.caret_native()
    moves = [c for c in api.calls if c[0] == "move"]
    assert moves == [("move", 77, x - 107, top - 130 - 8)]
    m._place_flyout()                                  # sudah di tempat: tidak dipindah lagi
    assert len([c for c in api.calls if c[0] == "move"]) == 1
    api.sticky = False                                 # Explorer mengembalikan posisinya
    api.flyout_rect = (1700, 900, 1914, 1030)
    m._flyout_moved = 0
    for _ in range(5):
        m._place_flyout()
    assert len([c for c in api.calls if c[0] == "move"]) == 3   # maksimal 2 percobaan
    api.flyout, api.sticky = 0, True
    w.peek_requested.emit()                            # klik kedua: selesai
    assert not m.peeking
    # fokus masih di panel/taskbar: Esc lalu fokus kembali ke jendela sebelumnya
    api.fg = 4242
    w.peek_requested.emit()
    assert m._prev_fg == 4242
    m._open_overflow()
    assert ("top", int(w.winId())) in api.calls         # pulau di atas taskbar asli
    api.shell_focus = True
    api.calls.clear()
    w.peek_requested.emit()
    assert api.calls[:2] == [("esc",), ("activate", 4242)] and not api.visible
    # pengguna sudah pindah aplikasi sendiri: tidak ada Esc, fokus tidak dicuri
    w.peek_requested.emit()
    api.calls.clear()
    w.peek_requested.emit()
    assert ("esc",) not in api.calls and not any(c[0] == "activate" for c in api.calls)
    api.fg = 0
    w.peek_requested.emit()                            # tidak ada jendela sebelumnya: ke desktop
    api.shell_focus = True
    w.peek_requested.emit()
    assert ("activate", 9) in api.calls
    # Win+B tidak menaikkan taskbar: cadangan matikan autohide, lalu coba sekali lagi
    api.revealed = False
    w.peek_requested.emit()
    m._open_overflow()
    assert m.taskbar.forced and api.autohide is False
    assert api.calls[-1] == ("focus_tray",)
    m._open_overflow(retried=True)
    assert api.calls[-1] == ("overflow", True)
    w.peek_requested.emit()
    assert api.autohide is True and not m.taskbar.forced
    # taskbar autohide turun sendiri (fokus pindah): status ^ ikut selesai setelah masa tenggang
    w.peek_requested.emit()
    m._peek_started -= mgr.PEEK_GRACE_S + 1
    api.flyout = 77                                    # panel ikon masih terbuka: tunggu
    m._on_peek_tick()
    assert m.peeking
    api.flyout = 0
    m._on_peek_tick()
    assert not m.peeking and not w.peeking
    api.revealed = True
    # opsi tombol Win (hook hanya dipasang di Windows)
    cfg["tombol_win_mulai"] = True
    m.apply_winkey()
    assert m.winkey is not None
    m.start_from_keyboard()
    assert m.start_panel is not None and m.start_panel.isVisible()
    m.start_panel.hide()
    cfg["tombol_win_mulai"] = False
    m.apply_winkey()
    assert not m.winkey.installed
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


MULTI_TASKBAR = """
import json, sys
sys.path[:0] = sys.argv[1:4]
from PySide6.QtWidgets import QApplication
app = QApplication([])
from test_shell_ui import FakeApi
from olympus.config import Config
from olympus.shell.manager import ShellManager
cfg = Config(sys.argv[4]).load()
cfg["taskbar_aktif"] = True
m = ShellManager(cfg, None, FakeApi())
m.apply_config()
out = {"semua": sorted((s.name(), w.y() + w.height(), w.width(), w.hotkey) for s, w in m.windows.items())}
second = [w for w in m.windows.values() if not w.is_primary()][0]
second.peek_requested.emit()                 # ^ di monitor 2: semua pulau ikut aktif
out["peek"] = sorted((s.name(), w.peeking) for s, w in m.windows.items())
m.set_peek(False)
cfg["monitor_taskbar"] = "utama"
m.apply_config(force=True)
out["utama"] = sorted((s.name(), w.width()) for s, w in m.windows.items())
print(json.dumps(out), flush=True)
import os
if sys.platform == "win32":   # tanpa DLL detach (COM shell dari resolve .lnk bisa crash di sana)
    import ctypes
    from ctypes import wintypes as wt
    terminate = ctypes.WINFUNCTYPE(wt.BOOL, wt.HANDLE, wt.UINT)(("TerminateProcess", ctypes.windll.kernel32))
    terminate(wt.HANDLE(-1), 0)   # -1 = proses ini (handle 64-bit; tanpa prototipe jadi 32-bit)
os._exit(0)
"""


@pytest.mark.gui
def test_islands_on_every_monitor(tmp_path):
    import subprocess
    from pathlib import Path
    pytest.importorskip("PySide6")
    root = Path(__file__).resolve().parents[2]
    (tmp_path / "screens.json").write_text(json.dumps({"screens": [
        {"name": "Laptop", "x": 0, "y": 0, "width": 1920, "height": 1080,
         "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": 1},
        {"name": "Monitor2", "x": 1920, "y": -200, "width": 2560, "height": 1440,
         "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": 1}]}))
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen:configfile=screens.json"}
    r = subprocess.run([sys.executable, "-c", MULTI_TASKBAR, str(root / "launcher"), str(root / "app"),
                        str(root / "tests" / "app"), str(tmp_path / "s.json")],
                       env=env, cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, (r.returncode, r.stdout, r.stderr)
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["semua"] == [["Laptop", 1080, 1920, True], ["Monitor2", 1240, 2560, False]]
    assert out["utama"] == [["Laptop", 1920]]
    assert out["peek"] == [["Laptop", True], ["Monitor2", True]]


def test_release_during_forced_peek_restores_users_autohide(tmp_path):
    api = FakeApi(autohide=True)                 # pengguna memang memakai autohide
    tb = NativeTaskbar(tmp_path, api)
    tb.take_over()
    tb.peek(True)
    tb.force_reveal()
    assert api.autohide is False
    tb.release()                                 # keluar/crash-pulih saat cadangan aktif
    assert api.autohide is True and api.visible is True


def test_slow_windows_never_blocks_gui_thread(islands, monkeypatch, tmp_path):
    """Aturan anti-macet: shell/jaringan/proses luar yang lambat (2 detik) tidak boleh
    menahan thread GUI. Setiap aksi harus kembali < 100 ms."""
    import time
    from PySide6.QtCore import QPoint
    from olympus import background
    from olympus.shell.startmenu import AppCatalog, StartPanel
    from olympus.sysinfo import info
    w, api, app = islands

    def slow(value=None):
        def f(*_a, **_k):
            time.sleep(2)
            return value
        return f

    def timed(fn):
        t0 = time.perf_counter()
        fn()
        return time.perf_counter() - t0

    monkeypatch.setattr(api, "launch", slow())
    monkeypatch.setattr(info, "primary_ip", slow("10.0.0.5"))
    monkeypatch.setattr(info, "interface_stats", slow({}))
    monkeypatch.setattr(info, "battery", slow((True, 80)))
    lay = w.layout_
    assert timed(lambda: w._launch(w.entries[0])) < 0.1           # buka pin
    assert timed(w.refresh_status) < 0.1                           # IP/VPN/baterai
    assert timed(w.refresh_status) < 0.1                           # tidak ditumpuk

    class Api:
        power = staticmethod(slow(None))
        sign_out = staticmethod(slow(None))

    launched = []
    panel = StartPanel(AppCatalog(shortcut_dirs=[tmp_path], store_loader=lambda: []), api=Api(),
                       launcher=lambda it: background.run(slow(), what="uji"))
    panel.open_at(QPoint(100, 900), app.primaryScreen())
    panel.power_menu.actions()[1].trigger()                         # Mulai ulang
    assert timed(panel.confirm_yes.click) < 0.1                     # shutdown.exe lambat
    assert timed(panel._settings) < 0.1
    assert background.wait(10)
    assert w.status == {"online": True, "vpn": False, "battery": (True, 80)}
    assert not panel.isVisible() and lay is not None and launched == []
    panel.deleteLater()
