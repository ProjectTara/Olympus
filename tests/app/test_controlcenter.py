"""Pusat Kontrol: ubin status, volume, kecerahan, tautan pengaturan."""
from __future__ import annotations

import os
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from olympus.shell import controlcenter as cc  # noqa: E402
from olympus.sysinfo import audio, screen as scr  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_parsers():
    netsh = ("    Name                   : Wi-Fi\n    State                  : connected\n"
             "    SSID                   : KantorNet\n    BSSID                  : aa:bb\n")
    assert scr.parse_wifi(netsh) == "KantorNet"
    assert scr.parse_wifi("    Status : terputus\n") is None and scr.parse_wifi(None) is None
    assert scr.parse_brightness("75\r\n") == 75 and scr.parse_brightness("") is None
    assert scr.parse_brightness("140") == 100
    assert cc.wifi_subtitle(None, True) == "Kabel / tanpa Wi-Fi"
    assert cc.wifi_subtitle(None, False) == "Tidak tersambung"
    assert cc.battery_text((True, 80)) == "Baterai 80% · terhubung daya"
    assert cc.battery_text(None) == "Tanpa baterai"
    assert audio.clamp(1.4) == 1.0 and audio.clamp(-1) == 0.0


def test_panel_volume_tiles_and_links(qapp, monkeypatch):
    state = {"level": 0.6, "muted": False}
    monkeypatch.setattr(audio, "get_volume",
                        lambda: audio.Volume(state["level"], state["muted"], "Speaker (Realtek)"))
    monkeypatch.setattr(audio, "set_volume", lambda v: state.update(level=v) or True)
    monkeypatch.setattr(audio, "set_muted", lambda on: state.update(muted=on) or True)
    opened = []
    panel = cc.ControlCenter(opener=opened.append)
    panel.open_at(QPoint(1500, 1000), qapp.primaryScreen(),
                  {"online": True, "vpn": True, "battery": (False, 42)})
    assert panel.volume.value() == 60 and "Realtek" in panel.device.text()
    assert panel.tiles["vpn"].property("on") is True and "Tersambung" in panel.tiles["vpn"].text()
    assert panel.battery.text() == "Baterai 42%"
    panel.volume.setValue(25)                          # geser: langsung ke Windows
    assert state["level"] == pytest.approx(0.25)
    panel.toggle_mute()
    assert state["muted"] and panel.muted and panel.mute.accessibleName() == "Bunyikan"
    panel._wifi_ready("KantorNet")
    assert panel.tiles["wifi"].property("on") is True and "KantorNet" in panel.tiles["wifi"].text()
    panel._brightness_ready(None)
    assert panel.bright_row.isHidden()
    panel._brightness_ready(70)
    assert not panel.bright_row.isHidden() and panel.brightness.value() == 70
    panel.tiles["bluetooth"].click()
    assert opened == ["ms-settings:bluetooth"] and not panel.isVisible()
    panel.grab()
    panel.deleteLater()


def test_no_audio_device(qapp, monkeypatch):
    monkeypatch.setattr(audio, "get_volume", lambda: None)
    panel = cc.ControlCenter(opener=lambda u: None)
    panel.read_volume()
    assert not panel.volume.isEnabled() and "Tidak ada" in panel.device.text()
    panel.deleteLater()


@pytest.mark.skipif(sys.platform != "win32", reason="Core Audio Windows")
def test_core_audio_does_not_crash():
    v = audio.get_volume()                            # runner CI bisa tanpa perangkat suara
    assert v is None or 0.0 <= v.level <= 1.0
