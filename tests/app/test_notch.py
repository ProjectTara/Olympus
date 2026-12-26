"""Tes notch: geometri murni, logika Mengalah, dan jendela Qt (offscreen)."""
from __future__ import annotations

import os

import pytest

from olympus.notch import avoid
from olympus.notch.geometry import (COMPACT, EXPANDED, IDLE, LIP, expanded_buttons, hit_button,
                                    notch_shape)

# ---------------------------------------------------------------- geometri


def test_shapes_at_endpoints():
    assert (notch_shape(False, 0, 0).width, notch_shape(False, 0, 0).height) == IDLE
    assert (notch_shape(True, 0, 0).width, notch_shape(True, 0, 0).height) == COMPACT
    assert (notch_shape(True, 1, 0).width, notch_shape(True, 1, 0).height) == EXPANDED
    assert (notch_shape(True, 0, 1).width, notch_shape(True, 0, 1).height) == LIP


def test_expanded_wins_over_yield():
    """Saat kartu terbuka (mis. muncul sementara), bentuk garis tidak berlaku."""
    s = notch_shape(True, 1, 1)
    assert (s.width, s.height) == EXPANDED


def test_radius_never_exceeds_half_height():
    for e in (0, 0.3, 1):
        for y in (0, 0.5, 1):
            s = notch_shape(True, e, y)
            assert s.radius <= s.height / 2


def test_buttons_hit_and_inside_card():
    layout = expanded_buttons()
    for name in ("previous", "play_pause", "next"):
        x, y, w, h = getattr(layout, name)
        assert hit_button(x + w / 2, y + h / 2, layout) == name
        assert 0 <= x and x + w <= EXPANDED[0] and 0 <= y and y + h <= EXPANDED[1]
    assert hit_button(5, 5, layout) is None


# ---------------------------------------------------------------- Mengalah
NOTCH = (848, 0, 1072, 34)


@pytest.mark.parametrize("fg,expected", [
    ((0, 0, 1920, 1040), avoid.YIELD),        # browser dimaksimalkan
    ((260, 190, 1660, 880), avoid.NORMAL),    # jendela di bawah notch
    ((260, 8, 1660, 700), avoid.YIELD),       # diseret ke atas sampai kena
    ((0, 0, 800, 600), avoid.NORMAL),         # di pojok kiri, tidak kena
    ((1072, 0, 1920, 600), avoid.NORMAL),     # tepat bersebelahan
])
def test_decide_overlap(fg, expected):
    assert avoid.decide(fg, NOTCH, same_monitor=True, fullscreen=False, ignored=False) == expected


def test_decide_fullscreen_hides():
    assert avoid.decide(None, NOTCH, same_monitor=True, fullscreen=True, ignored=True) == avoid.HIDDEN


def test_decide_other_monitor_or_ignored():
    fg = (0, 0, 1920, 1040)
    assert avoid.decide(fg, NOTCH, same_monitor=False, fullscreen=False, ignored=False) == avoid.NORMAL
    assert avoid.decide(fg, NOTCH, same_monitor=True, fullscreen=False, ignored=True) == avoid.NORMAL


# ---------------------------------------------------------------- jam
def test_clock_format_and_date():
    from datetime import datetime
    from olympus.notch.clock import format_clock, format_date, ms_until_next_tick, show_clock
    dt = datetime(2026, 12, 13, 18, 6, 5, 250_000)
    assert format_clock(dt) == "18.06"
    assert format_clock(dt, seconds=True) == "18.06.05"
    assert format_date(dt) == "Minggu, 13 Desember 2026"
    assert format_date(datetime(2026, 1, 5)) == "Senin, 5 Januari 2026"
    assert ms_until_next_tick(dt, seconds=True) == 750
    assert ms_until_next_tick(dt, seconds=False) == 54_750
    assert show_clock("selalu", True) and show_clock("tanpa_media", False)
    assert not show_clock("tanpa_media", True) and not show_clock("mati", False)


def test_clock_card_shape_without_media():
    from olympus.notch.geometry import CLOCK_CARD
    s = notch_shape(False, 1, 0)
    assert (s.width, s.height) == CLOCK_CARD


def test_fullscreen_helpers():
    mon = (1920, -200, 4480, 1240)
    assert avoid.covers((1920, -200, 4480, 1240), mon)
    assert not avoid.covers((1920, -200, 4480, 1200), mon)   # dimaksimalkan, ada taskbar
    assert avoid.centered_top(mon, 224, 34) == (3088, -200, 3312, -166)


# ---------------------------------------------------------------- jendela Qt
def _flush_deletes(app):
    """Hapus objek Qt yang dijadwalkan deleteLater sebelum tes berikutnya.
    Tanpa ini objek tersisa dihancurkan setelah QApplication saat interpreter keluar
    (segfault)."""
    from PySide6.QtCore import QCoreApplication, QEvent
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()


@pytest.fixture(scope="module")
def qapp():
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def notch(qapp):
    from olympus.notch.window import NotchSettings, NotchWindow
    commands = []
    win = NotchWindow(qapp.primaryScreen(), NotchSettings(), commands.append)
    win.start()
    yield win, commands, qapp
    win.shutdown()


def _settle(win, app):
    for a in (win._anim_expand, win._anim_yield):
        if a.state() == a.State.Running:
            a.setCurrentTime(a.duration())
    app.processEvents()


def _state(**kw):
    from olympus.media.model import MediaState
    base = dict(title="Lagu", artist="Artis", source="Spotify", playing=True,
                position=10, duration=200)
    base.update(kw)
    return MediaState(**base)


def _click(win, x, y, button=None):
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    button = button or Qt.LeftButton
    pos = QPointF(x, y)
    for kind, handler in ((QMouseEvent.Type.MouseButtonPress, win.mousePressEvent),
                          (QMouseEvent.Type.MouseButtonRelease, win.mouseReleaseEvent)):
        handler(QMouseEvent(kind, pos, pos, button, button, Qt.NoModifier))


@pytest.mark.gui
def test_window_centered_and_sized(notch):
    win, _, app = notch
    geo = win.screen_.geometry()
    assert (win.width(), win.height()) == IDLE
    win.set_state(_state())
    assert (win.width(), win.height()) == COMPACT
    assert win.x() + win.width() / 2 == pytest.approx(geo.x() + geo.width() / 2, abs=1)
    assert win.y() == geo.y()


@pytest.mark.gui
def test_expand_and_buttons_send_commands(notch):
    win, commands, app = notch
    win.set_state(_state())
    win.set_expanded(True)
    _settle(win, app)
    assert (win.width(), win.height()) == EXPANDED

    def click(name):
        x, y, w, h = getattr(expanded_buttons(win.width()), name)
        _click(win, x + w / 2, y + h / 2)

    click("play_pause")
    click("next")
    win.set_state(_state(can_prev=False))
    click("previous")   # nonaktif: tidak dikirim
    assert commands == ["play_pause", "next"]


@pytest.mark.gui
def test_idle_opens_clock_card_unless_clock_off(notch):
    from olympus.notch.geometry import CLOCK_CARD
    from olympus.notch.window import NotchSettings
    win, _, app = notch
    win.set_expanded(True)
    _settle(win, app)
    assert (win.width(), win.height()) == CLOCK_CARD
    win.apply_settings(NotchSettings(clock="mati"))
    _settle(win, app)
    assert (win.width(), win.height()) == IDLE
    win.set_expanded(True)
    _settle(win, app)
    assert win.expand == 0


@pytest.mark.gui
def test_media_stopping_switches_card_to_clock(notch):
    from olympus.notch.geometry import CLOCK_CARD
    win, _, app = notch
    win.set_state(_state())
    win.set_expanded(True)
    _settle(win, app)
    win.set_state(None)
    _settle(win, app)
    assert (win.width(), win.height()) == CLOCK_CARD


@pytest.mark.gui
def test_click_mode_does_not_open_on_hover(notch):
    from olympus.notch.window import NotchSettings
    win, _, app = notch
    win.apply_settings(NotchSettings(open_on="klik"))
    win.set_state(_state())
    win.enterEvent(None)
    assert not win._intent.isActive()
    _click(win, 10, 10)
    _settle(win, app)
    assert win.expand == 1.0


@pytest.mark.gui
def test_right_click_requests_menu(notch):
    from PySide6.QtCore import Qt
    win, _, app = notch
    got = []
    win.context_menu.connect(got.append)
    _click(win, 10, 10, Qt.RightButton)
    assert len(got) == 1 and win.expand == 0


@pytest.mark.gui
def test_yield_mode_and_click_through(notch):
    from PySide6.QtCore import Qt
    win, _, app = notch
    win.set_state(_state())
    win.set_mode(avoid.YIELD)
    _settle(win, app)
    assert (win.width(), win.height()) == LIP
    assert win.windowHandle().flags() & Qt.WindowTransparentForInput
    win._set_peek(True)          # zona panas: muncul sementara
    _settle(win, app)
    assert (win.width(), win.height()) == COMPACT
    assert not win.windowHandle().flags() & Qt.WindowTransparentForInput
    win.set_mode(avoid.NORMAL)
    _settle(win, app)
    assert (win.width(), win.height()) == COMPACT and not win.peek


@pytest.mark.gui
def test_equalizer_timer_idle_when_yielded(notch):
    """Mengalah = garis tipis: equalizer tidak terlihat, timer animasinya berhenti."""
    win, _, app = notch
    win.set_state(_state())
    assert win._tick.isActive()
    win.set_mode(avoid.YIELD)
    assert not win._tick.isActive() and win._hot.isActive()
    win._set_peek(True)                       # muncul sementara: equalizer jalan lagi
    assert win._tick.isActive()
    win._set_peek(False)
    assert not win._tick.isActive()
    win.set_mode(avoid.NORMAL)
    assert win._tick.isActive() and not win._hot.isActive()
    win.set_state(_state(playing=False))
    assert not win._tick.isActive()


@pytest.mark.gui
def test_always_on_top_behavior_ignores_yield(notch):
    from olympus.notch.window import NotchSettings
    win, _, app = notch
    win.apply_settings(NotchSettings(behavior="selalu_di_atas"))
    win.set_mode(avoid.YIELD)
    assert win.mode == avoid.NORMAL


@pytest.mark.gui
def test_hidden_mode_and_disable(notch):
    win, _, app = notch
    win.set_mode(avoid.HIDDEN)
    assert not win.isVisible()
    win.set_mode(avoid.NORMAL)
    assert win.isVisible()
    win.set_enabled(False)
    assert not win.isVisible()
    win.set_mode(avoid.YIELD)
    assert not win.isVisible()   # tetap tersembunyi selama dimatikan di menu
    win.set_enabled(True)
    assert win.isVisible()


@pytest.mark.gui
def test_paint_all_states_without_error(notch):
    """Menggambar setiap keadaan tidak boleh melempar galat (mis. sampul rusak)."""
    from olympus.notch.window import NotchSettings
    win, _, app = notch
    for clock in ("selalu", "tanpa_media", "mati"):
        win.apply_settings(NotchSettings(clock=clock, seconds=True))
        for st in (None, _state(art=b"bukan gambar"), _state(playing=False, duration=None, position=None)):
            win.set_state(st)
            for e in (0.0, 0.5, 1.0):
                win.expand = e
                win._relayout()
                assert not win.grab().isNull()


# ---------------------------------------------------------------- manager
@pytest.fixture
def manager(qapp, tmp_path):
    from olympus.config import Config
    from olympus.media.backend import FakeBackend
    from olympus.notch.manager import NotchManager
    from olympus_launcher.state import Layout
    config = Config(tmp_path / "settings.json").load()
    fake = FakeBackend()
    m = NotchManager(fake, config, Layout(tmp_path).ensure(), system_monitor=False)
    m.start()
    yield m, fake, config, qapp
    m.shutdown()
    _flush_deletes(qapp)


@pytest.mark.gui
def test_manager_shares_state_and_optimistic_play_pause(manager):
    m, fake, config, app = manager
    assert len(m.windows) == 1
    fake.push(_state(playing=True))
    app.processEvents()
    win = next(iter(m.windows.values()))
    assert win.state.playing
    m.command("play_pause")
    assert fake.commands == ["play_pause"]
    assert not win.state.playing          # langsung berubah di layar


@pytest.mark.gui
def test_manager_applies_config(manager):
    m, fake, config, app = manager
    config["jam_notch"] = "mati"
    config["notch_aktif"] = False
    m.apply_config()
    win = next(iter(m.windows.values()))
    assert win.settings.clock == "mati" and not win.isVisible()


MULTI = """
import faulthandler, json, sys
faulthandler.enable(all_threads=True)
sys.path[:0] = sys.argv[1:3]
from PySide6.QtWidgets import QApplication
app = QApplication([])
from olympus.config import Config
from olympus.media.backend import FakeBackend
from olympus.notch.manager import NotchManager
cfg = Config(sys.argv[3]).load()
m = NotchManager(FakeBackend(), cfg, system_monitor=False)
m.start()
app.processEvents()
out = {"utama": [(s.name(), w.x(), w.y(), w.width()) for s, w in m.windows.items()]}
cfg["monitor_notch"] = "semua"
m.apply_config()
app.processEvents()
out["semua"] = sorted((s.name(), w.x(), w.y(), w.width()) for s, w in m.windows.items())
print(json.dumps(out), flush=True)
# Langsung keluar: platform offscreen Qt dengan banyak layar kadang crash saat jendela
# dibongkar di Windows (tidak terjadi di platform "windows" asli). Penghapusan jendela
# sudah dites di dalam proses lewat fixture `manager`.
import os
os._exit(0)
"""


@pytest.mark.gui
def test_one_notch_per_monitor(tmp_path):
    """Dua monitor palsu (Qt offscreen): monitor utama saja, lalu semua monitor."""
    import json
    import subprocess
    import sys
    from pathlib import Path
    pytest.importorskip("PySide6")
    root = Path(__file__).resolve().parents[2]
    screens = tmp_path / "screens.json"
    screens.write_text(json.dumps({"screens": [
        {"name": "Laptop", "x": 0, "y": 0, "width": 1920, "height": 1080,
         "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": 1},
        {"name": "Monitor2", "x": 1920, "y": -200, "width": 2560, "height": 1440,
         "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": 1},
    ]}))
    # Path relatif: argumen platform Qt dipisah dengan ':', jadi "C:\\..." di Windows rusak.
    env = {**os.environ, "QT_QPA_PLATFORM": f"offscreen:configfile={screens.name}"}
    r = subprocess.run([sys.executable, "-c", MULTI, str(root / "launcher"), str(root / "app"),
                        str(tmp_path / "settings.json")], env=env, capture_output=True, text=True,
                       timeout=60, cwd=tmp_path)
    assert r.returncode == 0, (r.returncode, r.stdout, r.stderr)
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["utama"] == [["Laptop", (1920 - IDLE[0]) // 2, 0, IDLE[0]]]
    assert out["semua"] == [["Laptop", (1920 - IDLE[0]) // 2, 0, IDLE[0]],
                            ["Monitor2", 1920 + (2560 - IDLE[0]) // 2, -200, IDLE[0]]]
