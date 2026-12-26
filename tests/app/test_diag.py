"""Macet dicatat dengan posisi kode, heartbeat hanya saat GUI merespons, info laporan."""
from __future__ import annotations

import logging
import time

import pytest


@pytest.fixture
def qapp_diag():
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def pump(app, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.02)


def fungsi_yang_lambat():
    time.sleep(1.2)


def test_stall_is_logged_with_stack_and_heartbeat_pauses(qapp_diag, tmp_path, caplog):
    from olympus.diag import StallWatchdog
    caplog.set_level(logging.INFO, logger="olympus.diag")
    wd = StallWatchdog(tmp_path, stall_s=0.4, beat_every_s=0.1, check_s=0.05).start()
    try:
        pump(qapp_diag, 0.5)
        beat = tmp_path / "heartbeat"
        assert beat.exists()
        before = beat.read_text()
        fungsi_yang_lambat()                     # thread GUI diblokir 1,2 detik
        during = beat.read_text()
        pump(qapp_diag, 0.5)
        after = beat.read_text()
    finally:
        wd.stop()
    assert wd.stalls == 1 and wd.longest > 0.4
    text = caplog.text
    assert "thread GUI tidak merespons" in text and "fungsi_yang_lambat" in text
    assert "merespons lagi" in text
    # selama macet heartbeat tidak maju (paling banyak satu tulis di awal sebelum batas)
    n = lambda s: int(s.split()[1])
    assert n(during) - n(before) <= 4 and n(after) > n(during)


def test_report_has_version_state_logs_and_hides_user(tmp_path, monkeypatch):
    from olympus import diag
    from olympus.config import Config
    monkeypatch.setattr("getpass.getuser", lambda: "yosaria")
    (tmp_path / "state").mkdir()
    (tmp_path / "logs").mkdir()
    (tmp_path / "state" / "current").write_text("v1.1.0-pratinjau.3\n")
    (tmp_path / "logs" / "olympus.log").write_text("baris lama\nmembuka C:\\Users\\Yosaria\\Desktop\\a.lnk\n")
    cfg = Config(tmp_path / "config" / "settings.json").load()
    text = diag.report("v1.1.0-pratinjau.3", tmp_path, cfg, extra={"Taskbar Olympus": "aktif"})
    assert "Versi Olympus : v1.1.0-pratinjau.3" in text
    assert "state/current : v1.1.0-pratinjau.3" in text
    assert "Taskbar Olympus: aktif" in text and "tombol_win_mulai" in text
    assert "baris lama" in text and "yosaria" not in text.lower() and "<disamarkan>" in text
    assert "crash.log" in text


def test_crash_log_gets_timestamps(tmp_path):
    import re
    from olympus import diag
    diag.enable_crash_log(tmp_path)
    diag.crash_note("keluar dengan kode 0")
    text = (tmp_path / "crash.log").read_text(encoding="utf-8")
    assert re.search(r"=== mulai \d{4}-\d\d-\d\d \d\d:\d\d:\d\d", text)
    assert re.search(r"--- \d{4}-\d\d-\d\d \d\d:\d\d:\d\d keluar dengan kode 0", text)



def test_usage_reports_ram_and_cpu():
    pytest.importorskip("psutil")
    from olympus import diag
    first = diag.usage()
    assert first.startswith("RAM ") and "MB" in first
    import time
    time.sleep(1.05)
    assert "CPU rata-rata" in diag.usage()
