"""Tes model media dan backend palsu (tanpa Qt, tanpa Windows)."""
from __future__ import annotations

import sys

import pytest

from olympus.media.backend import FakeBackend, NullBackend, default_backend
from olympus.media.model import MediaState, format_time, source_name


@pytest.mark.parametrize("aumid,name", [
    ("Spotify.exe", "Spotify"),
    ("SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify", "Spotify"),
    ("MSEdge", "Edge"),
    ("Chrome", "Chrome"),
    ("308046B0AF4A39CB", "Firefox"),
    ("Microsoft.ZuneMusic_8wekyb3d8bbwe!Microsoft.ZuneMusic", "Media Player"),
    ("C:\\Program Files\\Aplikasi\\pemutar.exe", "pemutar"),
    ("", ""),
])
def test_source_name(aumid, name):
    assert source_name(aumid) == name


@pytest.mark.parametrize("sec,text", [(None, "--:--"), (-1, "--:--"), (0, "0:00"), (74.9, "1:14"),
                                      (3600 + 62, "1:01:02")])
def test_format_time(sec, text):
    assert format_time(sec) == text


def test_position_advances_only_while_playing():
    s = MediaState("t", playing=True, position=10, duration=100, sampled_at=50.0)
    assert s.position_at(now=55.0) == 15
    assert s.progress_at(now=55.0) == pytest.approx(0.15)
    paused = MediaState("t", playing=False, position=10, duration=100, sampled_at=50.0)
    assert paused.position_at(now=90.0) == 10


def test_position_clamped_to_duration():
    s = MediaState("t", playing=True, position=95, duration=100, sampled_at=0.0)
    assert s.position_at(now=50.0) == 100
    assert s.progress_at(now=50.0) == 1.0


def test_unknown_timeline():
    s = MediaState("t", playing=True)
    assert s.position_at() is None and s.progress_at() is None


def test_fake_backend_records_commands():
    fake = FakeBackend()
    seen = []
    fake.start(seen.append)
    fake.push(MediaState("a"))
    fake.command("next")
    with pytest.raises(ValueError):
        fake.command("hapus")
    assert seen == [None, MediaState("a", sampled_at=seen[1].sampled_at)]
    assert fake.commands == ["next"]


def test_default_backend_off_windows():
    if sys.platform == "win32":
        pytest.skip("hanya di luar Windows")
    assert isinstance(default_backend(), NullBackend)


@pytest.mark.skipif(sys.platform != "win32", reason="SMTC hanya ada di Windows")
def test_smtc_backend_starts_and_stops():
    """Di runner CI biasanya tidak ada media: backend harus diam-diam mengirim None."""
    import threading
    from olympus.media.smtc import SmtcBackend
    got = threading.Event()
    states = []
    b = SmtcBackend(poll_seconds=0.2)
    b.start(lambda s: (states.append(s), got.set()))
    assert got.wait(15), "SMTC tidak pernah melapor"
    b.stop()
    assert all(s is None or isinstance(s, MediaState) for s in states)
