"""Mendeteksi aplikasi yang macet (thread GUI berhenti merespons).

Aplikasi menulis state/heartbeat setiap beberapa detik, HANYA selama thread GUI-nya
merespons (lihat app/olympus/diag.py). Peluncur memantau file itu. Kalau isinya tidak
berubah selama HANG_S detik, aplikasi dihentikan paksa:
  - sebelum versi itu dinyatakan sehat: dihitung gagal (boot bisa rollback);
  - sesudah sehat: dimulai ulang (EXIT_RESTART), dengan batas restart dari boot.

Komputer tidur/hibernasi tidak dihitung macet: jeda panjang di loop pemantau (jam dinding
melompat) mengulang hitungan.
"""
from __future__ import annotations

import logging
import time
from pathlib import Path

log = logging.getLogger("olympus.launcher.hang")

HEARTBEAT = "heartbeat"
HANG_S = 60.0          # tidak merespons selama ini = macet
START_GRACE_S = 180.0  # batas sampai heartbeat pertama (start pertama bisa lambat: antivirus)
POLL_S = 2.0
SLEEP_GAP_S = 15.0     # jeda loop sebesar ini = komputer tidur, bukan macet
EXIT_HUNG = 3


def read_beat(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def watch(proc, beat_path: Path, hang_s: float = HANG_S, grace_s: float = START_GRACE_S,
          poll_s: float = POLL_S, clock=time.monotonic, wall=time.time,
          sleep=time.sleep) -> tuple[int, bool]:
    """Tunggu `proc` selesai. Kembali (kode keluar, macet?)."""
    last_val = read_beat(beat_path)    # sisa sesi lalu tidak dihitung
    now = clock()
    last_change, prev_wall = now, wall()
    seen = False
    while True:
        rc = proc.poll()
        if rc is not None:
            return rc, False
        sleep(poll_s)
        now, w = clock(), wall()
        if w - prev_wall > SLEEP_GAP_S or w < prev_wall:
            log.info("jeda %.0f detik (komputer tidur?); hitungan macet diulang", w - prev_wall)
            last_change = now
        prev_wall = w
        val = read_beat(beat_path)
        if val is not None and val != last_val:
            last_val, last_change, seen = val, now, True
        limit = hang_s if seen else grace_s
        if now - last_change > limit:
            rc = proc.poll()
            if rc is not None:
                return rc, False
            log.error("aplikasi tidak merespons selama %.0f detik%s; dihentikan paksa",
                      now - last_change, "" if seen else " sejak mulai")
            try:
                proc.kill()
                proc.wait(timeout=10)
            except Exception:
                log.exception("menghentikan aplikasi yang macet gagal")
            return EXIT_HUNG, True
