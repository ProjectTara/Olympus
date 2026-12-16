"""Uji beban di Windows sungguhan (CI windows-latest): kondisi mirip PC kantor.

300 pintasan Start Menu (sebagian menunjuk ke drive jaringan yang tidak bisa dijangkau),
aplikasi Store asli, ikon shell asli, pulau taskbar dengan pin jaringan, dan pembacaan
status (IP/VPN/baterai). Selama semua itu berjalan, thread GUI diukur dengan timer 20 ms:
jeda terpanjang tidak boleh lebih dari MAX_GAP_S.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time

import pytest

pytestmark = [pytest.mark.gui,
              pytest.mark.skipif(sys.platform != "win32", reason="butuh Windows sungguhan")]

MAX_GAP_S = 0.3
UNREACHABLE = r"\\10.255.255.1\bersama\Aplikasi.exe"   # tidak ada: SMB menunggu timeout


def make_shortcuts(folder):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "Administrative Tools").mkdir(exist_ok=True)
    script = f"""
$sh = New-Object -ComObject WScript.Shell
$dir = '{folder}'
for ($i = 0; $i -lt 300; $i++) {{
  $sub = if ($i % 50 -eq 0) {{ "$dir\\Administrative Tools" }} else {{ $dir }}
  $l = $sh.CreateShortcut("$sub\\Aplikasi uji $i.lnk")
  $l.TargetPath = if ($i % 25 -eq 3) {{ '{UNREACHABLE}' }} else {{ "$env:SystemRoot\\System32\\notepad.exe" }}
  $l.Save()
}}
"""
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                   check=True, timeout=180)
    return folder


class GapProbe:
    """Mengukur jeda terpanjang antar-tick timer 20 ms di thread GUI."""
    def __init__(self):
        from PySide6.QtCore import QTimer
        self.last = time.perf_counter()
        self.worst = 0.0
        self.where = ""
        self.label = "mulai"
        self.timer = QTimer(interval=20)
        self.timer.timeout.connect(self._tick)
        self.timer.start()

    def _tick(self):
        now = time.perf_counter()
        gap = now - self.last
        if gap > self.worst:
            self.worst, self.where = gap, self.label
        self.last = now

    def step(self, label, fn):
        """Jalankan satu aksi GUI dan ukur durasinya sendiri juga."""
        self.label = label
        t0 = time.perf_counter()
        fn()
        return time.perf_counter() - t0


def pump(app, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)


def test_gui_stays_responsive_on_busy_office_pc(tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QApplication
    from olympus import background
    from olympus.shell import winapi
    from olympus.shell.islands import IslandsWindow, resolve_lnk
    from olympus.shell.model import Pin
    from olympus.shell.pins import PinStore
    from olympus.shell.startmenu import AppCatalog, StartPanel

    app = QApplication.instance() or QApplication([])
    start_dir = make_shortcuts(tmp_path / "Start Menu")
    pins = PinStore(tmp_path / "pins.json", resolve_lnk).load(import_from=tmp_path / "kosong")
    pins.pins = [Pin(UNREACHABLE, "", "Aplikasi jaringan"),
                 Pin(str(start_dir / "Aplikasi uji 3.lnk"), "", "Pintasan jaringan"),
                 Pin(os.path.join(os.environ["SystemRoot"], "explorer.exe"), "", "File Explorer")]

    probe = GapProbe()
    catalog = AppCatalog(shortcut_dirs=[start_dir])            # Get-StartApps asli di latar
    panel = StartPanel(catalog, api=winapi, launcher=lambda it: None)
    islands = IslandsWindow(app.primaryScreen(), pins, winapi, hotkey=False)
    durations = {}
    durations["buka panel"] = probe.step("buka panel", lambda: panel.open_at(QPoint(400, 900),
                                                                             app.primaryScreen()))
    pump(app, 0.5)
    for q in ("a", "ap", "apl", "aplikasi uji 1", "", "alat"):
        durations[f"cari {q!r}"] = probe.step(f"cari {q!r}", lambda q=q: panel.search.setText(q))
        pump(app, 0.3)
    for i in range(8):                                          # 8 putaran pulau (+ status)
        durations[f"pulau {i}"] = probe.step(f"pulau {i}", lambda: islands.refresh(force=True))
        probe.step("status", islands.refresh_status)
        probe.step("ikon pulau", lambda: [islands.icon_for(e) for e in islands.entries])
        pump(app, 0.6)
    pump(app, 3)
    probe.timer.stop()
    panel.hide()
    print(f"jeda GUI terpanjang {probe.worst * 1000:.0f} ms saat {probe.where}")
    print("durasi aksi (ms):", {k: round(v * 1000) for k, v in durations.items()})
    assert catalog.items, "pintasan tidak terbaca"
    assert max(durations.values()) < 0.5, durations
    assert probe.worst < MAX_GAP_S, f"GUI macet {probe.worst * 1000:.0f} ms saat {probe.where}"
    background.wait(1)
