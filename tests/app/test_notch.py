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


# ---------------------------------------------------------------- jendela Qt


@pytest.fixture(scope="module")
def qapp():
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def notch(qapp):
    from olympus.media.backend import FakeBackend
    from olympus.notch.window import NotchWindow
    fake = FakeBackend()
    win = NotchWindow(fake)
    win.start()
    yield win, fake, qapp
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


@pytest.mark.gui
def test_window_centered_and_sized(notch):
    win, fake, app = notch
    geo = win._screen.geometry()
    assert (win.width(), win.height()) == IDLE
    fake.push(_state())
    app.processEvents()
    assert (win.width(), win.height()) == COMPACT
    assert win.x() + win.width() / 2 == pytest.approx(geo.x() + geo.width() / 2, abs=1)
    assert win.y() == geo.y()


@pytest.mark.gui
def test_expand_and_buttons_send_commands(notch):
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    win, fake, app = notch
    fake.push(_state())
    app.processEvents()
    win.set_expanded(True)
    _settle(win, app)
    assert (win.width(), win.height()) == EXPANDED

    def click(name):
        x, y, w, h = getattr(expanded_buttons(win.width()), name)
        pos = QPointF(x + w / 2, y + h / 2)
        for kind in (QMouseEvent.Type.MouseButtonPress, QMouseEvent.Type.MouseButtonRelease):
            ev = QMouseEvent(kind, pos, pos, Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
            (win.mousePressEvent if kind == QMouseEvent.Type.MouseButtonPress
             else win.mouseReleaseEvent)(ev)

    click("play_pause")
    click("next")
    fake.push(_state(can_prev=False))
    app.processEvents()
    click("previous")   # nonaktif: tidak dikirim
    assert fake.commands == ["play_pause", "next"]


@pytest.mark.gui
def test_no_media_cannot_expand_and_collapses(notch):
    win, fake, app = notch
    win.set_expanded(True)
    _settle(win, app)
    assert win.expand == 0
    fake.push(_state())
    app.processEvents()
    win.set_expanded(True)
    _settle(win, app)
    fake.push(None)        # media berhenti: kartu menutup sendiri
    app.processEvents()
    _settle(win, app)
    assert (win.width(), win.height()) == IDLE


@pytest.mark.gui
def test_yield_mode_and_click_through(notch):
    from PySide6.QtCore import Qt
    win, fake, app = notch
    fake.push(_state())
    app.processEvents()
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
def test_always_on_top_behavior_ignores_yield(notch):
    win, fake, app = notch
    win.set_behavior("selalu_di_atas")
    win.set_mode(avoid.YIELD)
    assert win.mode == avoid.NORMAL


@pytest.mark.gui
def test_hidden_mode_and_disable(notch):
    win, fake, app = notch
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
    win, fake, app = notch
    for st in (None, _state(art=b"bukan gambar"), _state(playing=False, duration=None, position=None)):
        fake.push(st)
        app.processEvents()
        for e in (0.0, 0.5, 1.0):
            win.expand = e
            win._relayout()
            assert not win.grab().isNull()
