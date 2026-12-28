"""Rapikan tampilan: ikon garis, ubin Pusat Kontrol, kartu dua baris, lebar pratinjau, lirik."""
from __future__ import annotations

import os
import time

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_line_icons_draw_something(qapp):
    from PySide6.QtGui import QImage
    from olympus.ui import lineicons
    for name in lineicons.NAMES:
        ic = lineicons.icon(name, "#ffffff", 20)
        pm = ic.pixmap(20, 20)
        img = pm.toImage()
        assert any(img.pixelColor(x, y).alpha() > 0 for x in range(20) for y in range(20)), name
    with pytest.raises(KeyError):
        lineicons.icon("tidak-ada")
    assert isinstance(img, QImage)


def test_no_emoji_icons_in_ui():
    import pathlib
    import re
    src = pathlib.Path(__file__).resolve().parents[2] / "app" / "olympus"
    emoji = re.compile("[\U0001F300-\U0001FAFF\u2600-\u26FF\u2700-\u27BF]")
    bad = [f"{p.name}:{i}" for p in src.rglob("*.py")
           for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
           if emoji.search(line.split("#")[0].replace("♪", "").replace("✕", ""))]
    # ♪ dan ✕ simbol teks biasa (satu warna), bukan emoji
    assert not bad, f"emoji (tampil berwarna di Windows) di: {bad}"


def test_preview_width_follows_window_shape():
    from olympus.shell.preview import ITEM_MAX_W, ITEM_MIN_W, item_width
    assert item_width(0.5) == ITEM_MIN_W              # jendela tinggi: kartu sempit
    assert item_width(16 / 9) <= ITEM_MAX_W and item_width(16 / 9) > item_width(1.0)
    assert item_width(None) == item_width(16 / 10)    # diminimalkan / tidak diketahui


def test_tile_and_two_line_cards(qapp):
    from olympus.notch.big import TwoLine
    from olympus.shell.controlcenter import Tile
    t = Tile("wifi", "Wi-Fi")
    t.resize(180, 60)
    t.set_state(True, "KantorNet")
    assert t.text() == "Wi-Fi\nKantorNet" and t.property("on") is True
    assert not t.grab().isNull()
    c = TwoLine()
    c.resize(160, 48)
    c.set_lines("Disk C: kosong", "120,4 / 256,0 GB")
    assert c.toolTip() == "120,4 / 256,0 GB" and not c.grab().isNull()


def test_music_page_lyrics_tick(qapp):
    from olympus.media.lyrics import parse_lrc
    from olympus.media.model import MediaState
    from olympus.notch.big import MusicPage
    page = MusicPage(lambda c: None)
    page.resize(672, 244)
    page.set_state(MediaState(title="Lagu", artist="Artis", playing=True, position=2.0,
                              duration=200, sampled_at=time.monotonic()), None)
    assert page._tick.interval() == 500
    page.set_lyrics(parse_lrc("[00:01.00]Satu\n[00:04.00]Dua\n"))
    assert page._tick.interval() == 60 and not page.grab().isNull()
    page.set_lyrics(None)
    assert page._tick.interval() == 500
