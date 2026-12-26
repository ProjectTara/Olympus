"""Diagnosa: mencatat macet dan crash, dan menyusun info untuk laporan masalah.

- StallWatchdog: thread pengawas mencatat posisi kode setiap thread ke olympus.log kalau
  thread GUI tidak merespons lebih dari STALL_S detik, dan menulis state/heartbeat selama
  thread GUI merespons (peluncur menghentikan aplikasi kalau heartbeat berhenti 60 detik).
- enable_crash_log: crash tingkat Windows/Python (faulthandler) ke logs/crash.log, galat
  Python yang tidak tertangkap ke olympus.log.
- report: teks "Salin info untuk laporan masalah".
"""
from __future__ import annotations

import faulthandler
import json
import logging
import os
import platform
import sys
import threading
import time
import traceback
from pathlib import Path

log = logging.getLogger("olympus.diag")

STALL_S = 3.0        # thread GUI diam selama ini = macet, dicatat
BEAT_EVERY_S = 5.0   # tulis heartbeat untuk peluncur
TICK_MS = 250        # thread GUI menandai dirinya hidup setiap TICK_MS
SLEEP_GAP_S = 15.0   # jeda pengawas sebesar ini = komputer tidur, bukan macet


def thread_stacks(main_first: bool = True) -> str:
    frames = sys._current_frames()
    names = {t.ident: t.name for t in threading.enumerate()}
    main = threading.main_thread().ident
    order = sorted(frames, key=lambda i: (i != main) if main_first else 0)
    out = []
    for ident in order:
        if ident == threading.get_ident():
            continue                                  # thread pengawas sendiri
        out.append(f"--- thread {names.get(ident, ident)}{' (GUI)' if ident == main else ''}")
        out.append("".join(traceback.format_stack(frames[ident])).rstrip())
    return "\n".join(out)


class StallWatchdog:
    def __init__(self, state_dir: Path | None, stall_s: float = STALL_S,
                 beat_every_s: float = BEAT_EVERY_S, check_s: float = 0.5):
        self.state_dir = Path(state_dir) if state_dir else None
        self.stall_s, self.beat_every_s, self.check_s = stall_s, beat_every_s, check_s
        self._alive = time.monotonic()
        self._stop = threading.Event()
        self._timer = None
        self._thread: threading.Thread | None = None
        self.stalls = 0          # jumlah macet tercatat (untuk tes dan info diagnosa)
        self.longest = 0.0
        self._count = 0

    def start(self):
        from PySide6.QtCore import QTimer
        self._timer = QTimer()
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self.tick)
        self._timer.start()
        self.tick()
        self._thread = threading.Thread(target=self._run, name="olympus-pengawas", daemon=True)
        self._thread.start()
        return self

    def stop(self):
        self._stop.set()
        if self._timer is not None:
            self._timer.stop()

    def tick(self):
        """Dipanggil di thread GUI: hanya menyimpan waktu (tanpa I/O)."""
        self._alive = time.monotonic()

    def _run(self):
        reported_at = None       # waktu mulai macet yang sudah dicatat
        last_beat = 0.0
        last_mark = time.monotonic()
        prev_wall = time.time()
        while not self._stop.wait(self.check_s):
            now, wall = time.monotonic(), time.time()
            if wall - prev_wall > SLEEP_GAP_S or wall < prev_wall:
                self._alive = now                     # baru bangun dari tidur
            prev_wall = wall
            age = now - self._alive
            if age > self.stall_s:
                if reported_at is None:
                    reported_at = self._alive
                    self.stalls += 1
                    log.warning("thread GUI tidak merespons %.1f detik; posisi kode:\n%s",
                                age, thread_stacks())
                continue                              # tanpa heartbeat selama macet
            if reported_at is not None:
                dur = now - reported_at
                self.longest = max(self.longest, dur)
                log.warning("thread GUI merespons lagi setelah %.1f detik", dur)
                reported_at = None
            if now - last_mark >= CRASH_MARK_EVERY_S:
                last_mark = now
                crash_note(f"masih berjalan ({usage()})")
            if now - last_beat >= self.beat_every_s:
                last_beat = now
                self._write_beat()

    def _write_beat(self):
        if self.state_dir is None:
            return
        self._count += 1
        path = self.state_dir / "heartbeat"
        tmp = path.with_name(f".heartbeat.{os.getpid()}")
        try:
            tmp.write_text(f"{os.getpid()} {self._count}\n", encoding="utf-8")
            os.replace(tmp, path)
        except OSError:
            pass


_crash_file = None
CRASH_MARK_EVERY_S = 30 * 60   # penanda waktu di crash.log (faulthandler tidak menulis waktu)


_usage_prev: tuple[float, float] | None = None   # (waktu, waktu CPU proses) pengukuran sebelumnya


def usage() -> str:
    """RAM pribadi dan rata-rata CPU proses ini sejak pengukuran sebelumnya.

    CPU dalam persen dari seluruh inti, sama seperti kolom CPU di Task Manager."""
    global _usage_prev
    try:
        import psutil
        p = psutil.Process()
        # Seperti kolom Memori di Task Manager: working set PRIBADI (USS). rss ikut menghitung
        # DLL bersama (Qt, Python) yang dipakai proses lain juga, jadi tampak jauh lebih besar.
        try:
            mem = p.memory_full_info().uss / (1024 * 1024)
        except Exception:
            mem = p.memory_info().rss / (1024 * 1024)
        t = p.cpu_times()
        cpu_s = t.user + t.system
        now = time.monotonic()
        text = f"RAM {mem:.0f} MB"
        try:                                       # peluncur (boot.pyw) yang menunggu aplikasi
            parent = p.parent()
            if parent is not None and "python" in parent.name().lower():
                text += f" (+ peluncur {parent.memory_full_info().uss / (1024 * 1024):.0f} MB)"
        except Exception:
            pass
        if _usage_prev is not None and now - _usage_prev[0] >= 1.0:
            pct = (cpu_s - _usage_prev[1]) / (now - _usage_prev[0]) / (os.cpu_count() or 1) * 100
            text += f", CPU rata-rata {pct:.1f}%"
        else:
            alive = time.time() - p.create_time()
            if alive >= 1.0:
                pct = cpu_s / alive / (os.cpu_count() or 1) * 100
                text += f", CPU rata-rata {pct:.1f}% sejak mulai"
        _usage_prev = (now, cpu_s)
        return text
    except Exception:
        return "RAM/CPU tidak terbaca"


def crash_note(text: str):
    """Baris bertanggal di crash.log, supaya galat di antaranya bisa dicocokkan dengan log lain."""
    if _crash_file is None:
        return
    try:
        _crash_file.write(f"--- {time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")
        _crash_file.flush()
    except (OSError, ValueError):
        pass


def enable_crash_log(logs_dir: Path):
    """Crash di kode C (Qt, ctypes) ke logs/crash.log; galat Python tak tertangkap ke log."""
    global _crash_file
    try:
        _crash_file = open(Path(logs_dir) / "crash.log", "a", encoding="utf-8")  # noqa: SIM115
        _crash_file.write(f"\n=== mulai {time.strftime('%Y-%m-%d %H:%M:%S')} pid {os.getpid()}\n")
        _crash_file.flush()
        faulthandler.enable(file=_crash_file, all_threads=True)
    except OSError:
        log.exception("crash.log tidak bisa dibuka")

    def hook(kind, value, tb):
        log.error("galat tidak tertangkap", exc_info=(kind, value, tb))

    sys.excepthook = hook
    threading.excepthook = lambda a: log.error(
        "galat tidak tertangkap di thread %s", a.thread.name if a.thread else "?",
        exc_info=(a.exc_type, a.exc_value, a.exc_traceback))


# ---------------------------------------------------------------- laporan masalah
def _tail(path: Path, lines: int) -> str:
    try:
        data = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return "(tidak ada)"
    return "\n".join(data[-lines:]) or "(kosong)"


def _windows() -> str:
    if sys.platform != "win32":
        return platform.platform()
    v = sys.getwindowsversion()
    name = "Windows 11" if v.build >= 22000 else "Windows 10"
    return f"{name} (build {v.build}.{platform.version().split('.')[-1]})"


def report(version: str, home: Path, config=None, screens=(), watchdog: StallWatchdog | None = None,
           extra: dict | None = None) -> str:
    """Teks untuk ditempel di chat/laporan. Nama pengguna dan nama komputer disamarkan."""
    home = Path(home)
    lines = [
        "== Info Olympus untuk laporan masalah ==",
        f"Versi Olympus : {version}",
        f"Windows       : {_windows()}",
        f"Python        : {sys.version.split()[0]}",
    ]
    try:
        from PySide6 import __version__ as pyside
        lines.append(f"PySide6       : {pyside}")
    except ImportError:
        pass
    for i, s in enumerate(screens):
        g = s.geometry()
        lines.append(f"Monitor {i + 1}     : {g.width()}x{g.height()} di ({g.x()},{g.y()}), "
                     f"skala {round(s.devicePixelRatio() * 100)}%")
    for name in ("current", "previous", "pending"):
        try:
            val = (home / "state" / name).read_text(encoding="utf-8").strip()
        except OSError:
            val = "-"
        lines.append(f"state/{name:<8}: {val}")
    lines.append(f"Pemakaian     : {usage()}")
    if watchdog is not None:
        lines.append(f"Macet tercatat: {watchdog.stalls} kali (terlama {watchdog.longest:.1f} detik)")
    for k, v in (extra or {}).items():
        lines.append(f"{k:<14}: {v}")
    if config is not None:
        try:
            lines.append("Pengaturan    : " + json.dumps(dict(config.values), ensure_ascii=False,
                                                         sort_keys=True))
        except Exception:
            pass
    lines += ["", "-- logs/olympus.log (akhir) --", _tail(home / "logs" / "olympus.log", 60),
              "", "-- logs/boot.log (akhir) --", _tail(home / "logs" / "boot.log", 15),
              "", "-- logs/crash.log (akhir) --", _tail(home / "logs" / "crash.log", 30)]
    return scrub("\n".join(lines))


def scrub(text: str) -> str:
    """Samarkan nama pengguna dan nama komputer (sering muncul di path log)."""
    import getpass
    import socket
    secrets = set()
    for get in (getpass.getuser, socket.gethostname, lambda: os.environ.get("USERNAME", ""),
                lambda: os.environ.get("COMPUTERNAME", "")):
        try:
            v = get()
        except Exception:
            continue
        if v and len(v) >= 3:
            secrets.add(v)
    import re
    for v in sorted(secrets, key=len, reverse=True):
        text = re.sub(re.escape(v), "<disamarkan>", text, flags=re.IGNORECASE)
    return text
