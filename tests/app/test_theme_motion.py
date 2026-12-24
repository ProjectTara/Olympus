"""Tema (aksen Windows, kontras) dan animasi (nilai halus, buka/tutup jendela)."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtGui import QColor  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from olympus.ui import menustyle, motion, theme  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_accent_from_windows_dword():
    # AccentColor 0xAABBGGRR: 0xffd77800 = biru Windows (r=0x00, g=0x78, b=0xd7)
    assert theme.abgr_to_color(0xFFD77800).name() == "#0078d7"


def test_dark_accent_made_readable():
    navy = QColor("#1a237e")
    out = theme.readable_on_dark(navy)
    assert theme.contrast(out, QColor(22, 24, 36)) >= 3.0
    bright = QColor("#ffd54f")
    assert theme.readable_on_dark(bright) == bright          # sudah terbaca: tidak diubah


def test_theme_poll_emits_only_on_change(qapp):
    acc = [0xFFD77800]
    t = theme.Theme(read_accent=lambda: theme.abgr_to_color(acc[0]), read_animations=lambda: True)
    seen = []
    t.changed.connect(lambda: seen.append(t.accent.name()))
    assert not t.poll() and seen == []
    acc[0] = 0xFF22C55E & 0xFFFFFFFF
    assert t.poll() and len(seen) == 1
    none = theme.Theme(read_accent=lambda: None, read_animations=lambda: False)
    assert none.accent.name() == theme.FALLBACK_ACCENT and none.animations is False


def test_on_accent_has_contrast(qapp, monkeypatch):
    for c in ("#ffd54f", "#1a73e8", "#22c55e", "#8b5cf6"):
        monkeypatch.setattr(theme.current(), "accent", QColor(c))
        assert theme.contrast(theme.on_accent(), QColor(c)) >= 3.0


def test_animations_env_off(monkeypatch):
    monkeypatch.setenv("OLYMPUS_ANIMASI", "0")
    assert theme.read_windows_animations() is False


def test_tweens_ease_and_interrupt(qapp):
    now = [0.0]
    frames = []
    tw = motion.Tweens(lambda: frames.append(1), enabled=lambda: True, clock=lambda: now[0])
    assert tw.to("x", 100.0, 200) == 100.0                 # pertama: langsung
    assert tw.to("x", 200.0, 200) == 100.0 and tw.moving()
    now[0] = 0.1
    mid = tw.get("x")
    assert 100 < mid < 200 and mid > 150                   # out-cubic: cepat di awal
    tw.to("x", 0.0, 200)                                    # disela: lanjut dari posisi sekarang
    assert tw.get("x") == pytest.approx(mid)
    now[0] = 1.0
    assert tw.get("x") == 0.0 and not tw.moving()
    off = motion.Tweens(lambda: None, enabled=lambda: False, clock=lambda: now[0])
    off.to("y", 1.0, 200)
    assert off.to("y", 5.0, 200) == 5.0                    # animasi mati: langsung
    tw.forget({"z"})
    assert tw.get("x", -1) == -1


def test_window_motion_without_animation(qapp):
    w = QWidget()
    m = motion.WindowMotion(w)
    m.show_at(QPoint(40, 50))
    assert w.isVisible() and w.pos() == QPoint(40, 50)
    done = []
    m.hide(lambda: done.append(1))
    assert not w.isVisible() and done == [1]


def test_window_motion_animates_and_finishes(qapp, monkeypatch):
    monkeypatch.setattr(theme.current(), "animations", True)
    w = QWidget()
    m = motion.WindowMotion(w, dy=12)
    m.show_at(QPoint(10, 100))
    assert w.isVisible()
    m._anim.setCurrentTime(m._anim.duration())             # loncat ke akhir
    assert w.pos() == QPoint(10, 100) and w.windowOpacity() == pytest.approx(1.0)
    done = []
    m.hide(lambda: done.append(1))
    assert m.closing and w.isVisible()                     # masih turun
    m._anim.setCurrentTime(m._anim.duration())
    m._anim.stop()
    m._finished()
    assert not w.isVisible() and done == [1] and w.pos() == QPoint(10, 100)


def test_styled_menu_uses_accent(qapp, monkeypatch):
    monkeypatch.setattr(theme.current(), "accent", QColor("#22c55e"))
    m = menustyle.StyledMenu()
    sub = m.addMenu("Sub")
    assert isinstance(sub, menustyle.StyledMenu)
    assert "rgba(34,197,94,0.38)" in m.styleSheet()
    monkeypatch.setattr(theme.current(), "accent", QColor("#e11d48"))
    menustyle.restyle()
    assert "rgba(225,29,72,0.38)" in sub.styleSheet()


def test_restyle_skips_deleted_menus(qapp):
    parent = QWidget()
    menustyle.StyledMenu(parent)
    parent.deleteLater()
    from PySide6.QtCore import QCoreApplication, QEvent
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    menustyle.restyle()                                    # tidak boleh galat
