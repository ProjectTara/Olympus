"""Lirik (LRCLIB): parsing LRC, baris saat ini, pencarian, dan tampilan di notch."""
from __future__ import annotations

import time

import pytest

from olympus.media.lyrics import fetch, parse_lrc

LRC = """[ar:Contoh]
[00:01.00]Lampu kota mulai menyala
[00:04.50]Langkahku pelan
[00:08.00][00:20.00]Angin malam membawa cerita
[00:12.00]
[00:14.250]Tentang kita
teks tanpa waktu diabaikan
"""


def test_parse_lrc_sorts_and_repeats_tags():
    ly = parse_lrc(LRC)
    assert ly.times == (1.0, 4.5, 8.0, 12.0, 14.25, 20.0)
    assert ly.lines[2] == ly.lines[5] == "Angin malam membawa cerita"
    assert ly.lines[3] == ""                       # jeda instrumental
    assert parse_lrc("tanpa waktu") is None and parse_lrc("[00:01.00]") is None


def test_line_at_and_karaoke_fraction():
    ly = parse_lrc(LRC)
    assert ly.line_at(0.5) == (-1, "", 0.0)       # sebelum baris pertama
    i, text, frac = ly.line_at(2.75)
    assert (i, text) == (0, "Lampu kota mulai menyala") and frac == pytest.approx(0.5, abs=0.02)
    assert ly.line_at(12.5)[1] == ""               # jeda: tidak ada teks
    i, _t, frac = ly.line_at(30.0)                 # baris terakhir: penuh setelah 6 detik
    assert i == 5 and frac == 1.0
    assert ly.line_at(None)[0] == -1
    assert ly.text(-1) == "" and ly.text(99) == ""


def test_fetch_get_then_search_fallback():
    calls = []

    def opener(req):
        calls.append(req.full_url)
        if "/api/get?" in req.full_url:
            return {"plainLyrics": "x", "syncedLyrics": None}       # tidak tersinkron
        return [{"duration": 300, "syncedLyrics": "[00:01.00]salah durasi"},
                {"duration": 201, "syncedLyrics": "[00:01.00]baris benar"}]
    ly = fetch("Judul", "Artis", "Album", 200.0, "Olympus/tes", opener=opener)
    assert ly.lines == ("baris benar",)
    assert "duration=200" in calls[0] and "album_name=Album" in calls[0]
    assert "/api/search?" in calls[1] and "Artis" in calls[1]
    assert all(req.startswith("https://lrclib.net/api/") for req in calls)


def test_fetch_without_artist_or_not_found():
    assert fetch("Judul", "", opener=lambda r: pytest.fail("tidak boleh mencari")) is None
    assert fetch("Judul", "Artis", duration=None, opener=lambda r: []) is None
    assert fetch("Judul", "Artis", duration=None, opener=lambda r: None) is None


def test_lyrics_geometry():
    from olympus.notch.geometry import (ISLAND_TOP, LYRIC_CARD, LYRIC_MIN_W, LYRIC_TEXT_MAX,
                                        lyric_compact_width, notch_shape)
    assert lyric_compact_width(0) == LYRIC_MIN_W
    assert lyric_compact_width(200) < lyric_compact_width(300)
    assert lyric_compact_width(10_000) == lyric_compact_width(LYRIC_TEXT_MAX)
    s = notch_shape(True, 0, 0, lyric=1, lyric_w=lyric_compact_width(200))
    assert s.width == round(lyric_compact_width(200)) and s.top == 0 and s.top_radius == 0
    isl = notch_shape(True, 0, 0, island=1)
    assert isl.top == ISLAND_TOP and isl.top_radius == isl.radius == isl.height / 2
    card = notch_shape(True, 1, 0, island=1, card_lyric=1)
    assert (card.width, card.height) == LYRIC_CARD and card.top_radius == card.radius
    lip = notch_shape(True, 0, 1, island=1)      # Mengalah: garis tetap di tepi atas
    assert lip.top == 0 and lip.top_radius == 0
    assert notch_shape(False, 1, 0, card_lyric=1).height != LYRIC_CARD[1]  # tanpa media: kartu jam


# ---------------------------------------------------------------- jendela
def _playing(pos=2.75, **kw):
    from olympus.media.model import MediaState
    base = dict(title="Lagu", artist="Artis", source="Spotify", playing=True,
                position=pos, duration=200, sampled_at=time.monotonic())
    base.update(kw)
    return MediaState(**base)


@pytest.mark.gui
def test_notch_shows_lyric_and_hides_clock(qapp_lyrics):
    from olympus.notch.window import NotchSettings, NotchWindow
    win = NotchWindow(qapp_lyrics.primaryScreen(), NotchSettings())
    win.start()
    try:
        win.set_state(_playing())
        plain_w = win.width()
        win.set_lyrics(parse_lrc(LRC))
        assert win.lyric == 1.0 and win.current_line()[1] == "Lampu kota mulai menyala"
        assert win.width() != plain_w
        assert not win.grab().isNull()
        win.set_expanded(True)
        assert win.card_lyric == 1.0 and win.height() == 196
        assert not win.grab().isNull()
        win.set_expanded(False)
        win.set_state(_playing(pos=12.5))          # jeda instrumental: jam kembali
        assert win.lyric == 0.0
        win.set_state(_playing(pos=15.0))
        assert win.lyric == 1.0
        win.apply_settings(NotchSettings(lyrics=False))
        assert win.lyric == 0.0 and win.card_lyric == 0.0
        win.apply_settings(NotchSettings(shape="island"))
        assert win.island == 1.0
        geo = win.screen_.geometry()
        assert win.y() == geo.y() + 9
        assert not win.grab().isNull()
        win.set_lyrics(None)
        assert win.lyric == 0.0
    finally:
        win.shutdown()


@pytest.fixture(scope="module")
def qapp_lyrics():
    import os
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.mark.gui
def test_manager_fetches_once_per_track_and_drops_stale(qapp_lyrics, tmp_path):
    from olympus import background
    from olympus.config import Config
    from olympus.media.backend import FakeBackend
    from olympus.notch.manager import NotchManager
    from olympus_launcher.state import Layout
    config = Config(tmp_path / "settings.json").load()
    fake = FakeBackend()
    m = NotchManager(fake, config, Layout(tmp_path).ensure(), system_monitor=False)
    asked = []

    def fake_fetch(title, artist, album, duration, ua):
        asked.append((title, artist, duration))
        assert ua.startswith("Olympus/")
        if title == "Offline":
            raise OSError("tidak ada jaringan")
        return parse_lrc(LRC)
    m.fetch_lyrics = fake_fetch
    m.start()
    try:
        def settle():
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                qapp_lyrics.processEvents()
                if not any(not f.done() for f in list(background._futures)):
                    break
                time.sleep(0.01)
            qapp_lyrics.processEvents()
        fake.push(_playing())
        settle()
        fake.push(_playing(pos=5.0))               # lagu sama: tidak dicari lagi
        settle()
        win = next(iter(m.windows.values()))
        assert len(asked) == 1 and m.lyrics is not None and win.lyrics is m.lyrics
        fake.push(_playing(title="Offline"))
        settle()
        assert len(asked) == 2 and m.lyrics is None and win.lyrics is None
        m._lyrics_done(("Lama", "Artis", ""), parse_lrc(LRC))   # hasil lagu lama: dibuang
        assert m.lyrics is None
        config["lirik_lagu"] = False
        fake.push(_playing(title="Lagu baru"))
        settle()
        assert len(asked) == 2                     # lirik mati: tidak ada permintaan
    finally:
        m.shutdown()



def test_response_size_is_capped(monkeypatch):
    import io
    import urllib.request
    from olympus.media import lyrics

    class Big(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    sent = []
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout, context: sent.append(
        req.full_url) or Big(b"[" + b" " * (lyrics.MAX_BYTES + 10) + b"]"))
    real_get = lyrics._get.__closure__[0].cell_contents     # fixture sesi menutup aslinya
    with pytest.raises(ValueError):
        real_get("search", {"track_name": "a", "artist_name": "b"}, "Olympus/tes")
    assert sent and sent[0].startswith("https://lrclib.net/api/search?")


@pytest.mark.gui
def test_manager_one_fetch_at_a_time(qapp_lyrics, tmp_path):
    """Lagu dilewati cepat: satu pencarian berjalan, hanya lagu terakhir yang menyusul."""
    from olympus.config import Config
    from olympus.media.backend import FakeBackend
    from olympus.notch.manager import NotchManager
    from olympus_launcher.state import Layout
    config = Config(tmp_path / "settings.json").load()
    fake = FakeBackend()
    m = NotchManager(fake, config, Layout(tmp_path).ensure(), system_monitor=False)
    started = []
    m._fetch_lyrics = lambda key, state: (started.append(state.title),
                                          setattr(m, "_lyrics_busy", True))
    m._on_state(_playing(title="A"))
    for t in ("B", "C", "D"):
        m._on_state(_playing(title=t))
    assert started == ["A"] and m._lyrics_next.title == "D"
    m._lyrics_done(("A", "Artis", ""), parse_lrc(LRC))      # A selesai: lagu A sudah lewat
    assert started == ["A", "D"] and m.lyrics is None
    m._lyrics_busy = False
    m.shutdown()
