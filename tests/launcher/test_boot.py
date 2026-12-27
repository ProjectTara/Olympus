"""Tes boot.pyw: pemasangan pending, percobaan ulang, dan rollback.

Peluncur palsu di setiap versi keluar dengan kode yang diatur lewat
home/control.json, jadi skenario crash bisa diuji tanpa GUI.
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

FAKE_LAUNCHER = '''
import json, os, sys
from pathlib import Path
home = Path(os.environ["OLYMPUS_HOME"]); v = os.environ["OLYMPUS_VERSION"]
assert sys.argv[1:] == ["run"], sys.argv
import penanda_app  # harus bisa diimpor dari folder app lewat OLYMPUS_PATHS
ctl_path = home / "control.json"
ctl = json.loads(ctl_path.read_text())
seq = ctl.get(v, [])
code = seq.pop(0) if seq else 0
ctl[v] = seq
ctl_path.write_text(json.dumps(ctl))
if v in ctl.get("healthy", []):
    hp = home / "state" / "health.json"
    h = json.loads(hp.read_text()); h["healthy"] = True; hp.write_text(json.dumps(h))
if v in ctl.get("set_session_end", []):
    (home / "state" / "session-end").write_text("tes")
if v in ctl.get("set_quit", []):
    (home / "state" / "quit-request").write_text("tes")
if v in ctl.get("set_pending", {}):
    (home / "state" / "pending").write_text(ctl["set_pending"][v] + "\\n")
with open(home / "runs.log", "a") as f:
    f.write(f"{v} {code}\\n")
sys.exit(code)
'''


def load_boot():
    loader = importlib.machinery.SourceFileLoader("olympus_boot", str(ROOT / "boot" / "boot.pyw"))
    spec = importlib.util.spec_from_loader("olympus_boot", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


boot = load_boot()


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setenv("OLYMPUS_BOOT_QUIET", "1")
    monkeypatch.delenv("OLYMPUS_HOME", raising=False)


class Home:
    def __init__(self, path: Path):
        self.path = path
        (path / "versions").mkdir(parents=True)
        self.control({})

    def install(self, *versions, runtime="py312-test"):
        for v in versions:
            d = self.path / "versions" / v
            (d / "launcher" / "olympus_launcher").mkdir(parents=True)
            (d / "launcher" / "olympus_launcher" / "__init__.py").write_text("")
            (d / "launcher" / "olympus_launcher" / "__main__.py").write_text(FAKE_LAUNCHER)
            (d / "app").mkdir()
            (d / "app" / "penanda_app.py").write_text("")
            (d / "release.json").write_text(json.dumps({"runtime": runtime}))

    def control(self, data):
        (self.path / "control.json").write_text(json.dumps(data))

    def ptr(self, name):
        p = self.path / "state" / name
        return p.read_text().strip() if p.exists() else None

    def set_ptr(self, name, value):
        (self.path / "state").mkdir(exist_ok=True)
        (self.path / "state" / name).write_text(value + "\n")

    def runs(self):
        p = self.path / "runs.log"
        return p.read_text().split("\n")[:-1] if p.exists() else []

    def bad(self):
        p = self.path / "state" / "bad.json"
        return json.loads(p.read_text())["bad"] if p.exists() else []

    def boot(self):
        return boot.Boot(self.path).main()


@pytest.fixture
def home(tmp_path):
    return Home(tmp_path / "Olympus")


def test_fresh_install_runs_highest(home):
    home.install("v1.0.0", "v1.2.0", "v1.10.0")
    assert home.boot() == 0
    assert home.runs() == ["v1.10.0 0"]
    assert home.ptr("current") == "v1.10.0"


def test_preview_versions_are_installable_and_ordered(home):
    home.install("v1.0.2", "v1.1.0-pratinjau.3", "v1.1.0-pratinjau.12")
    assert home.boot() == 0
    assert home.ptr("current") == "v1.1.0-pratinjau.12"
    home.install("v1.1.0")
    home.set_ptr("pending", "v1.1.0")
    assert home.boot() == 0
    assert (home.ptr("current"), home.ptr("previous")) == ("v1.1.0", "v1.1.0-pratinjau.12")


def test_pending_is_applied_atomically(home):
    home.install("v1.0.0", "v1.1.0")
    home.set_ptr("current", "v1.0.0")
    home.set_ptr("pending", "v1.1.0")
    assert home.boot() == 0
    assert (home.ptr("current"), home.ptr("previous"), home.ptr("pending")) == \
        ("v1.1.0", "v1.0.0", None)


def test_two_failures_before_healthy_roll_back(home):
    home.install("v1.0.0", "v1.1.0")
    home.set_ptr("current", "v1.0.0")
    home.set_ptr("pending", "v1.1.0")
    home.control({"v1.1.0": [1, 1]})
    assert home.boot() == 0
    assert home.runs() == ["v1.1.0 1", "v1.1.0 1", "v1.0.0 0"]
    assert home.ptr("current") == "v1.0.0"
    assert home.bad() == ["v1.1.0"]
    # pending yang sama tidak dipasang lagi
    home.set_ptr("pending", "v1.1.0")
    assert home.boot() == 0
    assert home.ptr("current") == "v1.0.0"


def test_one_failure_then_success_keeps_version(home):
    home.install("v1.0.0", "v1.1.0")
    home.set_ptr("current", "v1.0.0")
    home.set_ptr("pending", "v1.1.0")
    home.control({"v1.1.0": [1, 0]})
    assert home.boot() == 0
    assert home.ptr("current") == "v1.1.0" and home.bad() == []


def test_crash_after_healthy_does_not_loop_or_roll_back(home):
    home.install("v1.0.0", "v1.1.0")
    home.set_ptr("current", "v1.1.0")
    home.set_ptr("previous", "v1.0.0")
    home.control({"v1.1.0": [3], "healthy": ["v1.1.0"]})
    assert home.boot() == 3
    assert home.runs() == ["v1.1.0 3"]
    assert home.ptr("current") == "v1.1.0" and home.bad() == []


def test_restart_code_applies_new_pending(home):
    home.install("v1.0.0", "v1.1.0")
    home.set_ptr("current", "v1.0.0")
    # peluncur v1.0.0 "menyiapkan" update, menulis pending, lalu minta restart
    home.control({"v1.0.0": [75], "set_pending": {"v1.0.0": "v1.1.0"}})
    assert home.boot() == 0
    assert home.runs() == ["v1.0.0 75", "v1.1.0 0"]


def test_failure_without_previous_stops(home):
    home.install("v1.0.0")
    home.control({"v1.0.0": [1, 1, 1]})
    assert home.boot() == 1
    assert home.runs() == ["v1.0.0 1", "v1.0.0 1"]


def test_missing_current_dir_falls_back_to_installed(home):
    home.install("v1.0.0")
    home.set_ptr("current", "v9.9.9")
    assert home.boot() == 0
    assert home.ptr("current") == "v1.0.0"


def test_invalid_pending_is_ignored(home):
    home.install("v1.0.0")
    home.set_ptr("current", "v1.0.0")
    home.set_ptr("pending", "../../evil")
    assert home.boot() == 0
    assert home.ptr("current") == "v1.0.0" and home.ptr("pending") is None


@pytest.mark.skipif(sys.platform == "win32", reason="struktur runtime Linux")
def test_runtime_selected_from_release_json(home):
    home.install("v1.0.0", runtime="py312-a")
    home.install("v1.1.0", runtime="py312-tidak-ada")
    rt = home.path / "runtimes" / "base"
    (rt / "bin").mkdir(parents=True)
    os.symlink(sys.executable, rt / "bin" / "python3")
    (rt / "RUNTIME_ID").write_text("py312-a\n")
    home.set_ptr("current", "v1.0.0")
    home.set_ptr("pending", "v1.1.0")
    # runtime v1.1.0 tidak ada: dua kali gagal lalu kembali ke v1.0.0
    assert home.boot() == 0
    assert home.runs() == ["v1.0.0 0"]
    assert home.bad() == ["v1.1.0"]


def test_state_format_matches_launcher(home, tmp_path):
    """Boot dan peluncur harus membaca/menulis file status yang sama."""
    from olympus_launcher.state import Layout
    home.install("v1.0.0", "v1.1.0")
    layout = Layout(home.path)
    layout.write_pointer("current", "v1.0.0")
    layout.write_pointer("pending", "v1.1.0")
    layout.add_bad("v0.9.0")
    b = boot.Boot(home.path)
    b.apply_pending()
    assert layout.read_pointer("current") == "v1.1.0"
    assert layout.read_pointer("previous") == "v1.0.0"
    assert b.bad() == {"v0.9.0"}
    layout.mark_healthy("v1.1.0")
    assert b.health() == {"version": "v1.1.0", "attempts": 0, "healthy": True}


def test_quit_request_stops_without_retry_or_rollback(home):
    """Installer menulis quit-request lalu mematikan proses: boot tidak boleh mengulang."""
    home.install("v1.0.0", "v1.1.0")
    home.set_ptr("current", "v1.1.0")
    home.set_ptr("previous", "v1.0.0")
    home.control({"v1.1.0": [1, 1], "set_quit": ["v1.1.0"]})
    assert home.boot() == 1
    assert home.runs() == ["v1.1.0 1"]
    assert home.ptr("current") == "v1.1.0" and home.bad() == []


def test_windows_session_end_is_not_a_failure(home):
    """PC dimatikan < 20 detik setelah mulai: bukan gagal, tidak ada rollback keliru."""
    home.install("v1.0.0", "v1.1.0")
    home.set_ptr("current", "v1.1.0")
    home.set_ptr("previous", "v1.0.0")
    for _ in range(3):                                   # tiga kali mati beruntun
        home.control({"v1.1.0": [1], "set_session_end": ["v1.1.0"]})
        assert home.boot() == 1
    assert home.ptr("current") == "v1.1.0" and home.bad() == []
    import json as _j
    assert _j.loads((home.path / "state" / "health.json").read_text()).get("attempts", 0) == 0


def test_session_end_code_and_stale_mark(home):
    b = boot.Boot(home.path)
    assert b.windows_ended_session(0x40010004) and b.windows_ended_session(1073807364)
    assert not b.windows_ended_session(1)
    home.install("v1.0.0", "v1.1.0")
    home.set_ptr("current", "v1.1.0")
    home.set_ptr("previous", "v1.0.0")
    home.set_ptr("session-end", "sisa sesi lalu")         # dihapus saat boot mulai
    home.control({"v1.1.0": [1, 1]})
    home.boot()
    assert home.ptr("current") == "v1.0.0"                # crash sungguhan tetap rollback


def test_stale_quit_request_is_cleared_on_start(home):
    home.install("v1.0.0")
    home.set_ptr("quit-request", "installer")
    assert home.boot() == 0
    assert home.ptr("quit-request") is None


def _clock(monkeypatch, step):
    """time.monotonic palsu di boot: tiap panggilan maju `step` detik."""
    t = [0.0]

    def fake():
        t[0] += step
        return t[0]
    monkeypatch.setattr(boot.time, "monotonic", fake)


def test_many_update_restarts_after_long_runs_keep_going(home, monkeypatch):
    # 8 kali update dalam satu sesi Windows, tiap versi dipakai lama dulu: tidak berhenti
    home.install("v1.0.0")
    home.set_ptr("current", "v1.0.0")
    home.control({"v1.0.0": [75] * 8})
    _clock(monkeypatch, boot.LONG_RUN_S)
    assert home.boot() == 0
    assert len(home.runs()) == 9


def test_quick_restart_loop_still_stops(home, monkeypatch):
    home.install("v1.0.0")
    home.set_ptr("current", "v1.0.0")
    home.control({"v1.0.0": [75] * 20})
    _clock(monkeypatch, 1.0)
    assert home.boot() == 1
    assert len(home.runs()) == boot.MAX_LOOPS
