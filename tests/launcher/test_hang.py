"""Peluncur menghentikan aplikasi yang macet (heartbeat berhenti)."""
from __future__ import annotations

from olympus_launcher import hang


class FakeProc:
    def __init__(self, exit_at=None):
        self.exit_at, self.killed, self.t = exit_at, False, None

    def poll(self):
        if self.killed:
            return -9
        return 0 if self.exit_at is not None and self.t() >= self.exit_at else None

    def kill(self):
        self.killed = True

    def wait(self, timeout=None):
        return -9


class Clock:
    """Jam palsu; `beats` = {detik: isi heartbeat}, `jumps` = {detik: lompatan jam dinding}."""
    def __init__(self, path, beats=None, jumps=None):
        self.now, self.wall_offset = 0.0, 0.0
        self.path, self.beats, self.jumps = path, dict(beats or {}), dict(jumps or {})

    def mono(self):
        return self.now

    def wall(self):
        return 1_000_000 + self.now + self.wall_offset

    def sleep(self, s):
        self.now += s
        for t in [t for t in self.jumps if t <= self.now]:
            self.wall_offset += self.jumps.pop(t)
        for t in sorted(t for t in self.beats if t <= self.now):
            self.path.write_text(self.beats.pop(t))


def run(tmp_path, proc, **kw):
    beat = tmp_path / "heartbeat"
    c = Clock(beat, kw.pop("beats", None), kw.pop("jumps", None))
    proc.t = c.mono
    return hang.watch(proc, beat, clock=c.mono, wall=c.wall, sleep=c.sleep, **kw), c


def test_normal_exit_is_not_a_hang(tmp_path):
    beats = {t: f"1 {t}" for t in range(2, 30, 4)}
    (rc, hung), _ = run(tmp_path, FakeProc(exit_at=30), beats=beats)
    assert (rc, hung) == (0, False)


def test_stopped_heartbeat_is_killed_after_limit(tmp_path):
    proc = FakeProc()
    (rc, hung), c = run(tmp_path, proc, beats={2: "1 1", 6: "1 2"})
    assert (rc, hung) == (hang.EXIT_HUNG, True) and proc.killed
    assert 6 + hang.HANG_S < c.now <= 6 + hang.HANG_S + hang.POLL_S


def test_stale_file_from_last_session_does_not_count(tmp_path):
    (tmp_path / "heartbeat").write_text("99 500")
    proc = FakeProc()
    (rc, hung), c = run(tmp_path, proc)               # aplikasi tidak pernah menulis heartbeat
    assert hung and c.now > hang.START_GRACE_S          # batas awal, bukan batas macet


def test_computer_sleep_is_not_a_hang(tmp_path):
    proc = FakeProc(exit_at=200)
    beats = {2: "1 1"}
    beats.update({t: f"1 {t}" for t in range(100, 200, 4)})
    # detik 4..100 tanpa heartbeat, tapi di detik 50 jam dinding melompat 2 jam (hibernasi)
    (rc, hung), _ = run(tmp_path, proc, beats=beats, jumps={50: 7200})
    assert (rc, hung) == (0, False) and not proc.killed


def test_run_app_restarts_after_healthy_hang_and_fails_before(tmp_path, monkeypatch):
    import olympus_launcher.__main__ as m
    from olympus_launcher import EXIT_RESTART
    from olympus_launcher.state import Layout
    layout = Layout(tmp_path / "home").ensure()
    monkeypatch.setenv("OLYMPUS_VERSION", "v1.1.0")
    monkeypatch.setattr(m.instance, "running", lambda: False)
    monkeypatch.setattr(m.subprocess, "Popen", lambda *a, **k: object())
    monkeypatch.setattr(m.hang, "watch", lambda proc, path: (hang.EXIT_HUNG, True))
    monkeypatch.setattr(m.watchdog, "restore_taskbar", lambda state: 0)
    monkeypatch.setattr(m.watchdog, "remove_appbars", lambda state: None)
    layout.write_health({"version": "v1.1.0", "attempts": 0, "healthy": False})
    assert m._run_app(layout) == hang.EXIT_HUNG            # sebelum sehat: gagal (rollback)
    layout.mark_healthy("v1.1.0")
    assert m._run_app(layout) == EXIT_RESTART              # sesudah sehat: mulai ulang
