"""Pindah perangkat: ekspor/impor pengaturan, wizard pertama kali, autostart, satu instance."""
from __future__ import annotations

import json
import os
import sys

import pytest

from olympus.config import Config
from olympus import autostart, transfer


class Pins:
    """Pengganti PinStore yang cukup untuk transfer."""
    def __init__(self, pins=()):
        from olympus.shell.model import Pin
        self.pins = [Pin(*p) for p in pins]
        self.unpinned = set()
        self.saved = 0

    def is_pinned(self, key):
        return any(p.key == key for p in self.pins)

    def save(self):
        self.saved += 1


def test_export_import_roundtrip(tmp_path):
    src = Config(tmp_path / "a.json")
    src["perilaku_notch"] = "pesan_ruang"
    src["taskbar_aktif"] = True
    src["sudah_lihat_petunjuk"] = True                 # penanda lokal: tidak ikut
    pins = Pins([("C:/Steam/steam.exe", "", "Steam"), ("C:/x/Brave.lnk", "C:/Brave/brave.exe", "Brave"),
                 ("C:/hilang/app.exe", "", "Lama")])
    out = tmp_path / "Olympus-pengaturan.json"
    transfer.export_file(out, src, pins, "v1.0.1")
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["format"] == "olympus-pengaturan" and "sudah_lihat_petunjuk" not in data["pengaturan"]

    dst = Config(tmp_path / "b.json")
    dst_pins = Pins([("C:/Steam/steam.exe", "", "Steam")])
    present = {"C:/Steam/steam.exe", "C:/Brave/brave.exe"}
    rep = transfer.import_data(transfer.read_file(out), dst, dst_pins, exists=present.__contains__)
    assert dst["perilaku_notch"] == "pesan_ruang" and dst["taskbar_aktif"] is True
    assert dst["sudah_lihat_petunjuk"] is False
    assert rep.pins_added == 1 and rep.pins_missing == ["Lama"] and dst_pins.saved == 1
    assert [p.name for p in dst_pins.pins] == ["Steam", "Brave"]
    assert "1 pin ditambahkan" in rep.summary() and "Lama" in rep.summary()


def test_import_rejects_bad_files(tmp_path):
    bad = tmp_path / "x.json"
    bad.write_text("{bukan json")
    with pytest.raises(transfer.TransferError):
        transfer.read_file(bad)
    bad.write_text(json.dumps({"format": "lain"}))
    with pytest.raises(transfer.TransferError, match="bukan file pengaturan"):
        transfer.read_file(bad)
    bad.write_text(json.dumps({"format": "olympus-pengaturan", "format_versi": 99}))
    with pytest.raises(transfer.TransferError, match="lebih baru"):
        transfer.read_file(bad)
    ok = {"format": "olympus-pengaturan", "format_versi": 1,
          "pengaturan": {"perilaku_notch": "terbang", "kunci_asing": 1, "jam_detik": True}}
    c = Config(tmp_path / "c.json")
    rep = transfer.import_data(ok, c, None)
    assert c["perilaku_notch"] == "mengalah" and c["jam_detik"] is True
    assert rep.settings == 1 and sorted(rep.ignored) == ["kunci_asing", "perilaku_notch"]


def test_config_knows_first_run(tmp_path):
    p = tmp_path / "settings.json"
    assert Config(p).load().existed is False
    Config(p).load().save()
    assert Config(p).load().existed is True


def test_autostart_command_and_non_windows(tmp_path):
    cmd = autostart.command(tmp_path)
    assert cmd.startswith('"') and "pythonw.exe" in cmd and cmd.endswith('boot.pyw"')
    if sys.platform != "win32":
        assert autostart.set_enabled(True, tmp_path) is False and autostart.is_enabled() is False


@pytest.mark.skipif(sys.platform != "win32", reason="registry Windows")
def test_autostart_roundtrip_windows(tmp_path):
    before = autostart._read()
    try:
        assert autostart.set_enabled(True, tmp_path)
        assert autostart._read() == autostart.command(tmp_path) and autostart.is_enabled()
        assert autostart.set_enabled(False, tmp_path) and autostart._read() is None
    finally:
        if before is not None:
            import winreg
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, autostart.RUN_KEY) as k:
                winreg.SetValueEx(k, autostart.VALUE, 0, winreg.REG_SZ, before)


def test_single_instance():
    from olympus_launcher import instance
    if sys.platform != "win32":
        assert instance.claim("Local\\Olympus-tes") and not instance.running("Local\\Olympus-tes")
        return
    name = f"Local\\Olympus-tes-{os.getpid()}"
    assert not instance.running(name)
    assert instance.claim(name) and instance.running(name)
    assert instance.claim(name) is True                   # proses yang sama: tetap pemiliknya
    import subprocess
    code = ("import sys; sys.path.insert(0, %r); from olympus_launcher import instance; "
            "sys.exit(0 if instance.claim(%r) is False else 1)") % (
        str(__import__('pathlib').Path(__file__).resolve().parents[2] / 'launcher'), name)
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0   # proses lain ditolak


@pytest.fixture(scope="module")
def qapp():
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.mark.gui
def test_wizard_import_and_apply(qapp, tmp_path):
    from olympus.ui.wizard import WelcomeWizard
    cfg = Config(tmp_path / "settings.json")
    w = WelcomeWizard(cfg, None, None)
    assert w.cb_notch.isChecked() and not w.cb_taskbar.isChecked() and w.cb_auto.isChecked()
    f = tmp_path / "dari-laptop.json"
    f.write_text(json.dumps({"format": "olympus-pengaturan", "format_versi": 1,
                             "pengaturan": {"taskbar_aktif": True, "notch_aktif": False}}))
    assert w.import_from(f) and w.cb_taskbar.isChecked() and not w.cb_notch.isChecked()
    assert "Diimpor" in w.status.text()
    (tmp_path / "rusak.json").write_text("x")
    assert not w.import_from(tmp_path / "rusak.json") and "gagal" in w.status.text()
    w.cb_notch.setChecked(True)
    w.apply()
    saved = json.loads((tmp_path / "settings.json").read_text())
    assert saved["notch_aktif"] is True and saved["taskbar_aktif"] is True
    assert saved["sudah_lihat_petunjuk_taskbar"] is True
    w.deleteLater()


@pytest.mark.gui
def test_tray_device_menu_and_import(qapp, tmp_path, monkeypatch):
    from olympus_launcher.state import Layout
    from olympus.ui.tray import TrayApp
    layout = Layout(tmp_path).ensure()
    cfg = Config(layout.config / "settings.json").load()
    tray = TrayApp(qapp, layout, cfg)
    names = [a.text() for a in tray.menu.actions()]
    assert "Perangkat ini" in names and "Cek update" in names
    sub = next(a.menu() for a in tray.menu.actions() if a.text() == "Perangkat ini")
    assert [a.text() for a in sub.actions() if a.text()] == [
        "Jalankan saat masuk Windows", "Ikut versi pratinjau", "Ekspor pengaturan…",
        "Impor pengaturan…"]
    prev = next(a for a in sub.actions() if a.text() == "Ikut versi pratinjau")
    assert prev.isCheckable() and not prev.isChecked()
    import olympus.ui.tray as tray_mod
    checked = []
    monkeypatch.setattr(tray_mod.update_client, "check",
                        lambda previews=False: checked.append(previews) or {"status": "none"})
    monkeypatch.setattr(tray_mod.dialogs, "info", lambda *a, **k: None)   # tanpa tray: dialog
    prev.trigger()                                        # nyala: cek update ikut pratinjau
    assert cfg["ikut_pratinjau"] is True
    end = __import__("time").monotonic() + 3
    while (not checked or tray.busy) and __import__("time").monotonic() < end:
        qapp.processEvents()                              # tunggu hasil cek diproses di GUI
    assert checked == [True] and not tray.busy
    assert "ikut_pratinjau" not in transfer.export_data(cfg, None, "x")["pengaturan"]   # per perangkat
    f = tmp_path / "p.json"
    transfer.export_file(f, cfg, None, "v1.0.1")
    data = json.loads(f.read_text())
    data["pengaturan"]["jam_notch"] = "mati"
    f.write_text(json.dumps(data))
    rep = tray.import_from(f)
    assert rep is not None and cfg["jam_notch"] == "mati"
    assert json.loads((layout.config / "settings.json").read_text())["jam_notch"] == "mati"
    assert "Perangkat ini" in [a.text() for a in tray.menu.actions()]   # menu dibangun ulang
    tray.quit_timer.stop()
    if tray.tray is not None:
        tray.tray.hide()
