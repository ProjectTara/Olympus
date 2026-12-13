"""Tes aplikasi tahap 1: pengaturan, klien update, dan uji asap GUI offscreen."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from olympus import update_client
from olympus.config import DEFAULTS, Config

ROOT = Path(__file__).resolve().parents[2]


def test_config_defaults_and_roundtrip(tmp_path):
    c = Config(tmp_path / "settings.json").load()
    assert c.values == DEFAULTS
    c["interval_cek_jam"] = 12
    c.save()
    assert Config(tmp_path / "settings.json").load()["interval_cek_jam"] == 12


def test_config_survives_bad_file(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text("{rusak")
    assert Config(p).load().values == DEFAULTS
    p.write_text(json.dumps({"interval_cek_jam": "enam", "kunci_asing": 1}))
    assert Config(p).load().values == DEFAULTS


def test_config_rejects_unknown_key(tmp_path):
    with pytest.raises(KeyError):
        Config(tmp_path / "s.json")["tidak_ada"] = 1


def test_launcher_command_includes_dev_args(monkeypatch):
    monkeypatch.setenv("OLYMPUS_DEV_ARGS", json.dumps(["--dev", "--remote", "X"]))
    monkeypatch.delenv("OLYMPUS_RUN_MODULE", raising=False)
    cmd = update_client.launcher_command("check")
    assert cmd[1:] == ["-m", "olympus_launcher", "--dev", "--remote", "X", "check"]


def test_launcher_command_uses_run_module_snippet(monkeypatch):
    monkeypatch.setenv("OLYMPUS_RUN_MODULE", "SNIPPET")
    monkeypatch.setenv("OLYMPUS_PATHS", "a")
    monkeypatch.setenv("OLYMPUS_DEV_ARGS", "[]")
    assert update_client.launcher_command("check")[1:] == ["-c", "SNIPPET", "olympus_launcher", "check"]


def test_call_reports_unreadable_output(monkeypatch):
    monkeypatch.setattr(update_client, "launcher_command",
                        lambda *a: [sys.executable, "-c", "print('bukan json')"])
    assert update_client.check()["status"] == "error"


@pytest.mark.gui
def test_gui_smoke(tmp_path):
    pytest.importorskip("PySide6")
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "OLYMPUS_SMOKE_TEST": "1",
           "OLYMPUS_HOME": str(tmp_path), "OLYMPUS_VERSION": "v1.0.0",
           "PYTHONPATH": os.pathsep.join([str(ROOT / "launcher"), str(ROOT / "app")])}
    (tmp_path / "state").mkdir()
    (tmp_path / "state" / "health.json").write_text(
        json.dumps({"version": "v1.0.0", "attempts": 0, "healthy": False}))
    r = subprocess.run([sys.executable, "-m", "olympus"], env=env, timeout=60,
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert json.loads((tmp_path / "state" / "health.json").read_text())["healthy"] is True
    assert "keluar dengan kode 0" in (tmp_path / "logs" / "olympus.log").read_text()


def test_config_choice_validation(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"perilaku_notch": "terbang"}))
    assert Config(p).load()["perilaku_notch"] == "mengalah"
    c = Config(p)
    c["perilaku_notch"] = "selalu_di_atas"
    with pytest.raises(KeyError):
        c["perilaku_notch"] = "terbang"


@pytest.mark.gui
def test_app_quits_on_installer_request(tmp_path):
    """Installer menulis state/quit-request; aplikasi harus keluar rapi dengan kode 0."""
    pytest.importorskip("PySide6")
    import time
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "OLYMPUS_HOME": str(tmp_path),
           "OLYMPUS_VERSION": "v1.0.0",
           "PYTHONPATH": os.pathsep.join([str(ROOT / "launcher"), str(ROOT / "app")])}
    env.pop("OLYMPUS_SMOKE_TEST", None)
    proc = subprocess.Popen([sys.executable, "-m", "olympus"], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(3)
        assert proc.poll() is None, "aplikasi berhenti terlalu cepat"
        (tmp_path / "state" / "quit-request").write_text("tes")
        assert proc.wait(timeout=15) == 0
    finally:
        if proc.poll() is None:
            proc.kill()
