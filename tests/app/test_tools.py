"""Tes model murni tahap 3A: timer, rak, clip, info sistem, Live Activity."""
from __future__ import annotations

import pytest

from olympus.live.detector import LiveDetector
from olympus.sysinfo.info import (format_bytes, format_uptime, parse_netsh_ssid,
                                  vpn_interfaces)
from olympus.tools.clip import MAX_AGE_S, MAX_ITEMS, ClipModel, is_secret_formats
from olympus.tools.shelf import ShelfModel
from olympus.tools.timer import COUNTDOWN, STOPWATCH, TimerModel, format_clock_duration


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


# ---------------------------------------------------------------- timer
def test_countdown_runs_pauses_and_finishes_once():
    c = Clock()
    t = TimerModel(clock=c)
    t.set_duration(60)
    assert t.display() == "1:00" and not t.active
    t.start()
    c.t += 15.2
    assert t.display() == "0:45"
    t.pause()
    c.t += 100
    assert t.display() == "0:45" and t.active and not t.running
    t.start()
    c.t += 50
    assert t.poll_finished() is True
    assert t.poll_finished() is False
    assert t.display() == "0:00" and not t.running
    t.start()                      # mulai lagi setelah selesai = dari awal
    assert t.display() == "1:00"


def test_countdown_add_time():
    c = Clock()
    t = TimerModel(clock=c)
    t.set_duration(60)
    t.start()
    c.t += 30
    t.add(60)
    assert t.display() == "1:30"


def test_stopwatch():
    c = Clock()
    t = TimerModel(clock=c)
    t.set_mode(STOPWATCH)
    t.start()
    c.t += 3725
    assert t.display() == "1:02:05"
    assert t.poll_finished() is False
    t.reset()
    assert t.display() == "0:00" and t.mode == STOPWATCH


def test_format_duration():
    assert format_clock_duration(0) == "0:00"
    assert format_clock_duration(299) == "4:59"
    assert format_clock_duration(-5) == "0:00"
    with pytest.raises(ValueError):
        TimerModel().set_mode("jam pasir")
    assert COUNTDOWN == "mundur"


# ---------------------------------------------------------------- rak
def test_shelf_add_dedupe_persist(tmp_path):
    store = tmp_path / "rak.json"
    a, b = tmp_path / "a.txt", tmp_path / "b.txt"
    a.write_text("a")
    shelf = ShelfModel(store)
    calls = []
    shelf.on_change(lambda: calls.append(1))
    assert shelf.add([a, b]) == 2
    assert shelf.items == [str(a), str(b)]
    assert shelf.add([b]) == 0
    assert shelf.items == [str(b), str(a)]
    assert shelf.missing(str(b)) and not shelf.missing(str(a))
    assert ShelfModel(store).load().items == [str(b), str(a)]
    shelf.remove(str(b))
    shelf.clear()
    assert ShelfModel(store).load().items == [] and len(calls) == 4


def test_shelf_survives_corrupt_file(tmp_path):
    store = tmp_path / "rak.json"
    store.write_text("{rusak")
    assert ShelfModel(store).load().items == []


# ---------------------------------------------------------------- clip
def test_clip_history():
    c = Clock()
    m = ClipModel(clock=c)
    assert m.add("halo") and m.add("dunia") and m.add("halo")
    assert [i.text for i in m.items] == ["halo", "dunia"]
    assert not m.add("   ") and not m.add("")
    for i in range(MAX_ITEMS + 5):
        m.add(f"item {i}")
    assert len(m.items) == MAX_ITEMS
    c.t += MAX_AGE_S + 1
    m.add("baru")
    m.expire()
    assert [i.text for i in m.items] == ["baru"]


def test_clip_secret_formats_and_preview():
    assert is_secret_formats(['application/x-qt-windows-mime;value="ExcludeClipboardContentFromMonitorProcessing"'])
    assert not is_secret_formats(["text/plain"])
    from olympus.tools.clip import ClipItem
    assert ClipItem("a\n  b\tc", 0).preview() == "a b c"
    assert ClipItem("x" * 100, 0).preview(10) == "x" * 9 + "…"


# ---------------------------------------------------------------- info sistem
def test_vpn_detection():
    stats = {"Wi-Fi": True, "Ethernet 2 (PANGP Virtual Ethernet Adapter)": True,
             "OpenVPN TAP-Windows6": False, "vEthernet (WSL)": True, "Loopback Pseudo-Interface 1": True,
             "WireGuard Tunnel": True}
    assert vpn_interfaces(stats) == ["Ethernet 2 (PANGP Virtual Ethernet Adapter)", "WireGuard Tunnel"]


def test_parse_netsh_ssid():
    text = """
    Name                   : Wi-Fi
    State                  : connected
    SSID                   : Kantor JB
    BSSID                  : aa:bb:cc:dd:ee:ff
    """
    assert parse_netsh_ssid(text) == "Kantor JB"
    assert parse_netsh_ssid("State : disconnected") is None


def test_formatters():
    assert format_bytes(512) == "512 B"
    assert format_bytes(16 * 1024 ** 3) == "16,0 GB"
    assert format_uptime(3 * 86400 + 4 * 3600) == "3 hari 4 jam"
    assert format_uptime(125 * 60) == "2 jam 5 menit"
    assert format_uptime(59) == "0 menit"


# ---------------------------------------------------------------- Live Activity
def test_power_events():
    d = LiveDetector()
    assert d.feed_power(True, 80) == []                      # patokan
    a = d.feed_power(False, 79)
    assert [x.text for x in a] == ["Charger dicabut"]
    assert [x.text for x in d.feed_power(False, 20)] == ["Baterai lemah"]
    assert d.feed_power(False, 19) == []                      # level 20 sudah diperingatkan
    assert [x.text for x in d.feed_power(False, 10)] == ["Baterai lemah"]
    assert [x.text for x in d.feed_power(True, 10)] == ["Mengisi daya"]
    assert [x.text for x in d.feed_power(False, 15)] == ["Charger dicabut", "Baterai lemah"]


def test_low_battery_at_start_is_not_repeated():
    d = LiveDetector()
    assert d.feed_power(False, 15) == []
    assert d.feed_power(False, 14) == []
    assert [x.text for x in d.feed_power(False, 9)] == ["Baterai lemah"]


def test_internet_needs_confirmation():
    d = LiveDetector()
    assert d.feed_internet(True) == []
    assert d.feed_internet(False) == []                       # satu kali gagal: belum
    assert d.feed_internet(True) == []                        # kembali normal: tanpa aktivitas
    assert d.feed_internet(False) == []
    assert [x.text for x in d.feed_internet(False)] == ["Internet terputus"]
    assert d.feed_internet(True) == []
    assert [x.text for x in d.feed_internet(True)] == ["Tersambung kembali"]


def test_vpn_events():
    d = LiveDetector()
    assert d.feed_vpn([]) == []
    assert [(x.text, x.detail) for x in d.feed_vpn(["PANGP"])] == [("VPN aktif", "PANGP")]
    assert d.feed_vpn(["PANGP"]) == []
    assert [x.text for x in d.feed_vpn([])] == ["VPN mati"]
