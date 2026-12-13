"""Uji ujung ke ujung: boot + peluncur asli + aplikasi asli (offscreen).

Alurnya sama dengan uji manual di README: pasang v1.0.0, rilis v1.0.1 yang
sehat, lalu v1.0.2 yang rusak, dan pastikan rollback ke v1.0.1.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

pytestmark = pytest.mark.gui


def _copy_project(dest: Path):
    """Salinan proyek tanpa .git: menguji juga jalur unduhan ZIP di dev_trial."""
    shutil.copytree(ROOT, dest, ignore=shutil.ignore_patterns(
        ".git", "__pycache__", ".pytest_cache", "dev-*", "tests"))


def _env(trial, version=None):
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "OLYMPUS_SMOKE_TEST": "1",
           "OLYMPUS_BOOT_QUIET": "1"}
    env.pop("OLYMPUS_HOME", None)
    if version:
        env.update({"OLYMPUS_HOME": str(trial.home), "OLYMPUS_VERSION": version,
                    "PYTHONPATH": str(trial.home / "versions" / version / "launcher")})
    return env


def _launcher(trial, version, *cmd):
    """Panggil peluncur dari versi yang terpasang, seperti yang dilakukan aplikasi."""
    full = [sys.executable, "-m", "olympus_launcher", "--dev", "--remote", str(trial.remote),
            "--trusted-keys", str(trial.allowed), *cmd]
    r = subprocess.run(full, env=_env(trial, version), capture_output=True, text=True, timeout=120)
    return json.loads(r.stdout.strip().splitlines()[-1])


def _boot(trial):
    return subprocess.run(trial.boot_command(), env=_env(trial), timeout=180,
                          capture_output=True, text=True).returncode


def test_update_then_rollback(tmp_path):
    pytest.importorskip("PySide6")
    from dev_trial import Trial

    project = tmp_path / "proyek"
    _copy_project(project)
    trial = Trial(base=tmp_path)
    trial.setup(source=project)
    assert trial.status()["current"] == "v1.0.0"

    # rilis sehat
    trial.release("v1.0.1")
    found = _launcher(trial, "v1.0.0", "check")
    assert found["status"] == "update" and found["tag"] == "v1.0.1"
    assert _launcher(trial, "v1.0.0", "prepare", found["tag"], found["sha"])["status"] == "ready"
    assert _boot(trial) == 0
    st = trial.status()
    assert (st["current"], st["previous"]) == ("v1.0.1", "v1.0.0")
    assert st["health"] == {"version": "v1.0.1", "attempts": 0, "healthy": True}

    # rilis rusak: gagal dua kali, lalu kembali ke v1.0.1
    trial.release("v1.0.2", broken=True)
    found = _launcher(trial, "v1.0.1", "check")
    assert _launcher(trial, "v1.0.1", "prepare", found["tag"], found["sha"])["status"] == "ready"
    assert _boot(trial) == 0
    st = trial.status()
    assert st["current"] == "v1.0.1"
    assert st["bad"] == ["v1.0.2"]
    assert _launcher(trial, "v1.0.1", "check")["status"] == "none"
    log = (trial.home / "logs" / "boot.log").read_text()
    assert "ROLLBACK: v1.0.2 gagal jalan, kembali ke v1.0.1" in log
