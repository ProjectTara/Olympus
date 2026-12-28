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
    controls = []
    w.control_requested.connect(lambda anchor, screen, st: controls.append((screen, st)))
    click(status.center())
    assert controls and controls[-1][0] is w.screen_   # Wi-Fi/volume/baterai: Pusat Kontrol
    assert "battery" in controls[-1][1]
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
    assert background.wait()          # pembacaan status saat start() selesai dulu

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


# ---------------------------------------------------------------- tampilan taskbar (pratinjau.38)
def test_layout_sizes_and_left_alignment():
    from olympus.shell.islands import MARGIN, SIZES, compute_layout
    for name, m in SIZES.items():
        lay = compute_layout(1920, 6, 220, m)
        assert lay.left.height() == m.h and lay.slots[0].width() == m.slot
        assert lay.left.bottom() + 1 + MARGIN == m.reserve
    assert [SIZES[n].reserve for n in ("kecil", "sedang", "besar")] == [54, 64, 74]
    assert all(compute_layout(1920, 6, 220, m).left.y() == 2 for m in SIZES.values())   # tanpa celah
    mid = compute_layout(1920, 6, 220)
    left = compute_layout(1920, 6, 220, align="kiri")
    assert mid.left.x() > 400                                 # tengah
    assert left.left.x() == MARGIN and left.center.x() == left.left.right() + 1 + 12
    assert left.right.right() == 1920 - MARGIN - 1             # status tetap di kanan


@pytest.mark.gui
def test_set_look_size_seconds_and_autohide(islands):
    import time
    from PySide6.QtCore import QPoint
    from olympus.shell.islands import STRIP
    w, api, app = islands
    geo = w.screen_.geometry()
    w.set_look("besar", "kiri", False, True)
    assert w.height() == 74 and w.y() + w.height() == geo.y() + geo.height()
    assert w._clock.interval() == 1000 and w._clock_width() > 50
    w.set_look("kecil", "tengah", True, False)
    assert w.height() == 54 and not w.hidden
    far = QPoint(geo.center().x(), geo.top() + 100)
    now = time.monotonic()
    w._autohide_tick(now + 0.1, far)
    assert not w.hidden                                        # belum 0,7 detik
    w._autohide_tick(now + 1.0, far)
    end = time.monotonic() + 2
    while not w.hidden and time.monotonic() < end:
        app.processEvents()
    assert w.hidden and w.y() == geo.y() + geo.height() - STRIP
    assert w.mask().boundingRect().height() == STRIP            # hanya garis pemicu
    w.hold = lambda: True                                      # Menu Mulai terbuka: tidak turun
    w._autohide_tick(now + 5, QPoint(geo.center().x(), geo.bottom()))   # kursor di tepi bawah
    end = time.monotonic() + 2
    while w._hidden_k > 0 and time.monotonic() < end:
        app.processEvents()
    assert w._hidden_k == 0 and w.y() == geo.y() + geo.height() - 54
    w._autohide_tick(now + 10, far)
    assert w._hidden_k == 0                                    # hold: tetap tampil
    w.hold = lambda: False
    w.set_look("sedang", "tengah", False, False)
    assert w.height() == 64 and not w._ah_timer.isActive()


@pytest.mark.gui
def test_custom_icon_replaces_only_the_picture(islands, tmp_path):
    from PySide6.QtGui import QColor, QImage
    from olympus import transfer
    from olympus.config import Config
    from olympus.shell.customicons import CustomIcons
    w, api, app = islands
    store = CustomIcons(tmp_path / "config")
    w.custom = store
    store.changed.connect(lambda k: w.forget_icon(k or None))
    entry = w.entries[0]
    before = w.sharp_icon(entry, 32).toImage()
    img = QImage(300, 300, QImage.Format_ARGB32)
    img.fill(QColor("#ff8800"))
    assert store.set(entry.key, entry.name, img)
    assert (tmp_path / "config" / "ikon.json").exists()
    after = w.sharp_icon(entry, 32).toImage()
    assert after.pixelColor(16, 16).name() == "#ff8800" and after != before
    assert store.image(entry.key).width() == 256                # disimpan maks 256 px
    # klik tetap membuka aplikasi asli
    from olympus import background
    w._launch(entry)
    assert background.wait()
    assert api.calls[-1] == ("launch", "C:\\Windows\\explorer.exe")
    # ekspor/impor ke perangkat lain membawa ikon
    cfg = Config(tmp_path / "a.json").load()
    data = transfer.export_data(cfg, None, "uji", store)
    other = CustomIcons(tmp_path / "lain")
    rep = transfer.import_data(data, Config(tmp_path / "b.json").load(), None, icons=other)
    assert rep.icons == 1 and other.image(entry.key).pixelColor(5, 5).name() == "#ff8800"
    assert other.image_for_app("x", "file explorer") is not None   # Menu Mulai: cocok lewat nama
    store.reset(entry.key)
    assert not store.has(entry.key) and w.sharp_icon(entry, 32).toImage() == before


@pytest.mark.gui
def test_icon_downscale_averages_instead_of_aliasing(qapp_shell):
    """Pola garis tipis 1 px diperkecil 8x: hasil rata (abu-abu), bukan pola acak."""
    from PySide6.QtGui import QColor, QImage
    from olympus.shell.sharp import sharp_pixmap
    src = QImage(256, 256, QImage.Format_ARGB32)
    for y in range(256):
        for x in range(256):
            src.setPixelColor(x, y, QColor(255, 255, 255) if (x + y) % 2 else QColor(0, 0, 0))
    out = sharp_pixmap(src, 32, 1.0).toImage()
    assert out.width() == 32
    vals = [out.pixelColor(x, y).red() for y in range(2, 30) for x in range(2, 30)]
    assert max(vals) - min(vals) < 20 and 100 < sum(vals) / len(vals) < 155
    hi = sharp_pixmap(src, 32, 1.25).toImage()
    assert hi.width() == 40 and sharp_pixmap(src, 32, 1.25).devicePixelRatio() == 1.25


@pytest.mark.gui
def test_taskbar_look_menu_changes_config(qapp_shell, tmp_path):
    from PySide6.QtWidgets import QMenu
    from olympus.config import Config
    from olympus.ui.menus import add_taskbar_look
    cfg = Config(tmp_path / "s.json").load()
    changed = []
    m = QMenu()
    add_taskbar_look(m, cfg, lambda k, v: changed.append((k, v)))
    subs = {a.text(): a for a in m.actions()}
    assert {"Ukuran", "Posisi ikon", "Monitor", "Sembunyikan otomatis", "Jam pakai detik"} <= set(subs)
    size = {a.text(): a for a in subs["Ukuran"].menu().actions()}
    assert size["Sedang"].isChecked()
    size["Besar"].trigger()
    subs["Sembunyikan otomatis"].trigger()
    {a.text(): a for a in subs["Posisi ikon"].menu().actions()}["Kiri"].trigger()
    assert changed == [("ukuran_taskbar", "besar"), ("taskbar_sembunyi_otomatis", True),
                       ("posisi_ikon_taskbar", "kiri")]


@pytest.mark.gui
def test_icon_picker_builtin_and_file(qapp_shell, tmp_path):
    from PySide6.QtGui import QColor, QImage
    from olympus import background
    from olympus.ui.iconpicker import IconPicker

    def img(c):
        i = QImage(96, 96, QImage.Format_ARGB32)
        i.fill(QColor(c))
        return i

    dlg = IconPicker("Aplikasi Bintang", builtin=lambda: [img("#ff0000"), img("#00ff00"), img("#0000ff")])
    assert background.wait()
    assert dlg.list.count() == 3 and not dlg.btn_ok.isEnabled()
    dlg.list.setCurrentRow(2)
    assert dlg.btn_ok.isEnabled() and dlg.btn_ok.text() == "Pakai" and dlg.btn_cancel.text() == "Batal"
    dlg.accept_choice()
    assert dlg.chosen.pixelColor(1, 1).name() == "#0000ff"
    png = tmp_path / "ikon.png"
    img("#123456").save(str(png))
    dlg2 = IconPicker("X", builtin=lambda: [])
    dlg2.load_file(str(png))
    assert background.wait()
    assert dlg2.list.count() == 1 and dlg2.btn_ok.isEnabled() and "1 ikon" in dlg2.status.text()
    dlg.deleteLater()
    dlg2.deleteLater()


@pytest.mark.gui
def test_session_end_restores_native_taskbar_first(qapp_shell, tmp_path):
    """Windows pasti mati: taskbar asli (dan autohide aslinya) kembali saat itu juga."""
    from olympus.config import Config
    from olympus.session import WM_ENDSESSION, WM_QUERYENDSESSION, SessionEndFilter
    from olympus.shell.manager import ShellManager
    from olympus_launcher.state import Layout
    api = FakeApi(autohide=False)
    cfg = Config(tmp_path / "s.json").load()
    cfg["taskbar_aktif"] = True
    layout = Layout(tmp_path).ensure()
    m = ShellManager(cfg, layout, api)
    m.apply_config()
    assert m.active and not api.visible and api.autohide
    f = SessionEndFilter(m.session_ending, layout.state)
    f.handle(WM_QUERYENDSESSION, 0)                    # baru "akan": tidak mengubah apa pun
    assert not api.visible and api.autohide
    f.handle(WM_ENDSESSION, 0)                          # dibatalkan: tetap
    assert not api.visible and not (layout.state / "session-end").exists()
    f.handle(WM_QUERYENDSESSION, 0)
    f.handle(WM_ENDSESSION, 1)                          # pasti berakhir
    assert api.visible and api.autohide is False        # autohide asli (mati) kembali
    assert (layout.state / "session-end").exists()
    m.shutdown()                                        # keluar normal sesudahnya: aman
    assert api.visible and api.autohide is False


@pytest.mark.gui
def test_store_pin_is_opened_via_appsfolder_and_failures_are_shown(islands, monkeypatch):
    from olympus import background
    from olympus.shell import launching
    from olympus.shell.model import Pin
    w, api, app = islands
    old = r"C:\Program Files\WindowsApps\Claude_19.28495.1.0_x64__pzs8sxrjxfjjc\app\claude.exe"
    w.pins.pins.append(Pin(old, "", "Claude"))
    w.refresh(force=True)
    entry = next(e for e in w.entries if e.name == "Claude")
    monkeypatch.setattr(launching, "store_app_ids", lambda: ["Claude_pzs8sxrjxfjjc!Claude"])
    messages = []
    w.message.connect(messages.append)
    w._launch(entry)
    assert background.wait()
    assert api.calls[-1] == ("launch", r"shell:AppsFolder\Claude_pzs8sxrjxfjjc!Claude")
    assert any(p.path.startswith("shell:AppsFolder") for p in w.pins.pins)     # pin diperbarui
    assert messages == []
    # aplikasi sudah dihapus: pesan jelas, bukan diam saja
    monkeypatch.setattr(launching, "store_app_ids", lambda: [])
    entry2 = Pin(r"C:\Program Files\WindowsApps\Gone_1.0.0.0_x64__zzz\gone.exe", "", "Gone")
    w.pins.pins.append(entry2)
    w.refresh(force=True)
    w._launch(next(e for e in w.entries if e.name == "Gone"))
    assert background.wait()
    assert messages and messages[-1].startswith("Gone tidak bisa dibuka")


@pytest.mark.gui
def test_islands_glide_and_new_app_grows(islands, monkeypatch):
    from olympus.ui import theme
    w, api, app = islands
    w.grab()                                            # posisi awal tercatat
    monkeypatch.setattr(theme.current(), "animations", True)
    old_center = w.layout_.center
    api.windows = api.windows + [WinInfo(13, "Catatan", "C:\\Apps\\notes.exe")]
    w.refresh(force=True)
    assert w.layout_.center.width() > old_center.width()
    key = w.entries[-1].key
    assert w.tw.get("a:" + key) == 0.0                  # aplikasi baru mulai dari kecil
    w.grab()                                            # gambar: target baru dipasang
    assert w.tw.moving()
    # selama bergeser, mask mencakup tata letak lama dan baru (tidak terpotong)
    assert w.mask().contains(old_center.topLeft()) and w.mask().contains(w.layout_.center.topRight())
    for name in list(w.tw._v):                          # loncat ke akhir animasi
        rec = w.tw._v[name]
        rec[2] = -1e9
    w._tween_frame()
    assert w.tw.get("a:" + key) == 1.0 and not w.tw.moving()
    assert w.tw.get("Cw") == pytest.approx(w.layout_.center.width())
    assert not w.mask().contains(old_center.topLeft()) or w.layout_.center.contains(old_center.topLeft())


@pytest.mark.gui
def test_preview_follows_hover_and_closes_on_windowless_app(islands, monkeypatch):
    from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    w, api, app = islands
    api.windows = api.windows + [WinInfo(21, "Catatan", "C:\\Apps\\notes.exe")]
    w.refresh(force=True)
    w.grab()

    def move_to(i):
        c = QPointF(w.layout_.slots[i].center())
        w.mouseMoveEvent(QMouseEvent(QEvent.MouseMove, c, QPointF(w.mapToGlobal(c.toPoint())),
                                     Qt.NoButton, Qt.NoButton, Qt.NoModifier))

    names = [e.name for e in w.entries]
    chrome, notes, explorer = names.index("chrome"), names.index("notes"), names.index("File Explorer")
    move_to(chrome)
    w._open_preview()                                   # seperti timer hover
    assert w.preview is not None and w.preview.entry.name == "chrome"
    move_to(notes)                                      # pratinjau langsung pindah
    assert w.preview is not None and w.preview.entry.name == "notes"
    move_to(explorer)                                   # pin tanpa jendela: pratinjau ditutup
    app.processEvents()
    assert w.preview is None
    move_to(chrome)
    w._open_preview()
    w.leaveEvent(None)                                  # kursor keluar, tidak ke pratinjau
    monkeypatch.setattr("olympus.shell.islands.QCursor.pos", lambda: QPoint(-5000, -5000))
    w._preview_leave_check()
    app.processEvents()
    assert w.preview is None


@pytest.mark.gui
def test_drag_pin_to_reorder(islands):
    from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    w, api, app = islands
    w.pins.pin("C:\\Apps\\notes.exe", "Catatan")
    w.pins.pin("C:\\Apps\\paint.exe", "Lukis")
    w.refresh(force=True)
    w.grab()
    names = lambda: [e.name for e in w.entries]          # noqa: E731
    pinned = [e.name for e in w.entries if e.pin is not None]
    assert len(pinned) >= 3
    first = pinned[0]

    def ev(kind, x, buttons=Qt.LeftButton, button=Qt.LeftButton):
        y = w.layout_.slots[0].center().y()
        return QMouseEvent(kind, QPointF(x, y), QPointF(w.mapToGlobal(QPoint(int(x), y))),
                           button, buttons, Qt.NoModifier)
    x0 = w.layout_.slots[0].center().x()
    x2 = w.layout_.slots[2].center().x()
    w.mousePressEvent(ev(QEvent.MouseButtonPress, x0))
    w.mouseMoveEvent(ev(QEvent.MouseMove, x0 + 3, button=Qt.NoButton))    # belum seret
    assert w._drag is None
    w.mouseMoveEvent(ev(QEvent.MouseMove, x2, button=Qt.NoButton))
    assert w._drag is not None and w._drag["target"] == 2
    assert w.display_order()[2] == 0
    w.grab()                                             # gambar saat menyeret tidak galat
    clicked = []
    w.app_clicked = lambda i: clicked.append(i)
    w.mouseReleaseEvent(ev(QEvent.MouseButtonRelease, x2, buttons=Qt.NoButton))
    assert clicked == [] and w._drag is None             # bukan klik
    assert [e.name for e in w.entries if e.pin is not None].index(first) == 2
    assert [p.name for p in w.pins.pins].index(first) == 2       # tersimpan di pins.json
    assert names()                                       # entri dibangun ulang


@pytest.mark.gui
def test_unpinned_app_cannot_be_dragged(islands):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    w, api, app = islands
    w.refresh(force=True)
    i = next(k for k, e in enumerate(w.entries) if e.pin is None)
    c = w.layout_.slots[i].center()
    w.mousePressEvent(QMouseEvent(QEvent.MouseButtonPress, QPointF(c), QPointF(c), Qt.LeftButton,
                                  Qt.LeftButton, Qt.NoModifier))
    assert w._press is None


@pytest.mark.gui
def test_preview_close_button_closes_window(islands):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    w, api, app = islands
    w.refresh(force=True)
    i = next(k for k, e in enumerate(w.entries) if e.windows)
    w._open_preview(i)
    pv = w.preview
    hwnd = pv.windows[0].hwnd
    closed = []
    api.close_window = lambda h: closed.append(h)
    c = QPointF(pv.close_rect(0).center())
    pv.mouseMoveEvent(QMouseEvent(QEvent.MouseMove, c, c, Qt.NoButton, Qt.NoButton, Qt.NoModifier))
    assert pv.hover == 0 and pv.hover_close
    pv.grab()                                            # tombol × tergambar tanpa galat
    pv.mouseReleaseEvent(QMouseEvent(QEvent.MouseButtonRelease, c, c, Qt.LeftButton, Qt.NoButton,
                                     Qt.NoModifier))
    assert closed == [hwnd]
    app.processEvents()
    assert w.preview is None


@pytest.mark.gui
def test_window_that_stays_open_is_explained(islands):
    w, api, app = islands
    msgs = []
    w.message.connect(msgs.append)
    api.window_open = lambda h: True
    api.is_elevated = lambda h: True
    w.close_windows([11], "Lossless Scaling")
    w._check_closed([11], "Lossless Scaling")
    assert "administrator" in msgs[-1]
    api.is_elevated = lambda h: False
    w._check_closed([11], "Notepad")
    assert "tidak menutup" in msgs[-1]
    api.window_open = lambda h: False                    # tertutup: diam
    n = len(msgs)
    w._check_closed([11], "Notepad")
    assert len(msgs) == n


@pytest.mark.gui
def test_attention_pulse_until_window_opened(islands, monkeypatch):
    from olympus.shell import winapi as wa
    from olympus.ui import theme
    monkeypatch.setattr(theme.current(), "animations", True)
    w, api, app = islands
    w.refresh(force=True)
    entry = next(e for e in w.entries if e.windows and all(x.hwnd != w.fg for x in e.windows))
    hwnd = entry.windows[0].hwnd
    w.shell_event(wa.HSHELL_FLASH, hwnd)
    assert w.wants_attention(entry) and w._pulse.isActive()
    w.grab()                                             # gambar denyut tanpa galat
    w.shell_event(wa.HSHELL_FLASH, w.fg)                 # jendela aktif tidak perlu perhatian
    assert w.fg not in w.flashing
    w.shell_event(wa.HSHELL_WINDOWACTIVATED, hwnd)       # dibuka: berhenti
    assert not w.flashing and not w._pulse.isActive()
    w.shell_event(wa.HSHELL_FLASH, hwnd)
    api.fg = hwnd                                        # jadi aktif lewat cara lain
    w.refresh(force=True)
    assert not w.flashing
    w.shell_event(wa.HSHELL_FLASH, 999999)               # jendela tidak dikenal: dibuang saat refresh
    w.refresh(force=True)
    assert 999999 not in w.flashing


@pytest.mark.gui
def test_shell_messages_refresh_soon(islands):
    """Jendela dibuat/ditutup: daftar dibaca ulang lewat pesan shell, beruntun cukup sekali."""
    from olympus.shell import islands as isl
    w, api, app = islands
    assert w._poll.interval() >= isl.POLL_FALLBACK_MS or w._poll.interval() == isl.POLL_NO_HOOK_MS
    w._soon.stop()
    calls = []
    orig = w.refresh
    w._soon.timeout.disconnect()
    w._soon.timeout.connect(lambda: calls.append(1) or orig())
    for code in (1, 2, 6):
        w.shell_event(code, 0)
    assert w._soon.isActive()
    w._soon.timeout.emit()
    w._soon.stop()
    assert calls == [1]
    w.shell_event(0x1234, 0)                             # pesan lain: tidak dibaca ulang
    assert not w._soon.isActive()


@pytest.mark.gui
def test_attention_from_hidden_owner_window(islands, monkeypatch):
    """Aplikasi Electron berkedip lewat jendela tersembunyi: ikon aplikasinya tetap berdenyut."""
    from olympus.shell import winapi as wa
    w, api, app = islands
    w.refresh(force=True)
    entry = next(e for e in w.entries if e.windows and all(x.hwnd != w.fg for x in e.windows))
    shown = entry.windows[0]
    exe = shown.exe
    api.window_exe = lambda h: exe if h == 4242 else ""
    api.root_owner = lambda h: h
    w.shell_event(wa.HSHELL_FLASH, 4242)                 # jendela tersembunyi aplikasi yang sama
    assert w.wants_attention(entry) and shown.hwnd in w.flashing
    w.refresh(force=True)
    assert shown.hwnd in w.flashing                      # tidak dibuang saat daftar dibaca ulang
    w.shell_event(wa.HSHELL_WINDOWACTIVATED, shown.hwnd)
    assert not w.flashing
    api.root_owner = lambda h: shown.hwnd if h == 777 else h
    w.shell_event(wa.HSHELL_FLASH, 777)                  # lewat pemilik teratas
    assert shown.hwnd in w.flashing
    w.attended(shown.hwnd)
    del api.window_exe, api.root_owner


@pytest.mark.gui
def test_minimize_animation_targets_olympus_icon(islands, monkeypatch):
    """Windows bertanya tujuan animasi minimalkan: dijawab dengan ikon di taskbar Olympus."""
    from olympus.shell import winapi as wa
    w, api, app = islands
    w.refresh(force=True)
    w.show()
    monkeypatch.setattr(wa, "window_rect", lambda h: (100, 900, 1100, 960))
    monkeypatch.setattr(wa, "monitor_rect", lambda h: (0, 0, 1920, 1080))
    for other_w in list(type(w)._all):                # pulau dari tes lain: bukan bagian tes ini
        if other_w is not w:
            type(w)._all.discard(other_w)
    entry_i = next(i for i, e in enumerate(w.entries) if e.windows)
    hwnd = w.entries[entry_i].windows[0].hwnd
    rect = w.min_rect(hwnd)
    slot = w.layout_.slots[entry_i]
    dpr = w.devicePixelRatioF()
    assert rect == (round(100 + slot.x() * dpr), round(900 + slot.y() * dpr),
                    round(100 + (slot.x() + slot.width()) * dpr),
                    round(900 + (slot.y() + slot.height()) * dpr))
    assert w.min_rect(0) is None
    other = w.min_rect(987654)                        # tidak dikenal: tengah pulau ikon
    assert other == w._phys_rect(w.layout_.center)
    if wa.IS_WINDOWS:
        assert wa.ctypes.sizeof(wa.SHELLHOOKINFO) in (24, 20)   # HWND + RECT (64/32-bit)
    w.minimize_effect = "bawaan"                     # pilihan "Bawaan Windows": Explorer menjawab
    assert w.min_rect(hwnd) is None
    w.minimize_effect = "scale"
