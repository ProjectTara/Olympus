"""Titik masuk peluncur.

    python -m olympus_launcher run                 dipanggil boot: jalankan app + watchdog
    python -m olympus_launcher check               cek apakah ada rilis lebih baru (JSON)
    python -m olympus_launcher prepare TAG SHA     ambil, verifikasi, siapkan rilis (JSON)

Opsi `--remote` dan `--trusted-keys` hanya berlaku bersama `--dev`.
Mode dev ditujukan untuk uji coba dengan repo dan kunci lokal.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import subprocess
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from . import EXIT_RESTART, LAUNCHER_VERSION, hang, instance, net, update, watchdog
from .fetch import DEFAULT_REMOTE
from .procs import module_command
from .state import Layout
from .trusted_keys import trusted_keys

log = logging.getLogger("olympus.launcher")


def _setup_logging(layout: Layout):
    layout.logs.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(layout.logs / "launcher.log", maxBytes=512_000,
                                  backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger("olympus")
    root.setLevel(logging.INFO)
    root.addHandler(handler)


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="olympus_launcher")
    p.add_argument("--home", type=Path, default=None)
    p.add_argument("--dev", action="store_true", help="izinkan --remote dan --trusted-keys")
    p.add_argument("--remote", default=None)
    p.add_argument("--trusted-keys", type=Path, default=None)
    p.add_argument("--pratinjau", action="store_true",
                   help="ikut versi pratinjau bertanda tangan (pilihan pengguna di tray)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run")
    sub.add_parser("check")
    prep = sub.add_parser("prepare")
    prep.add_argument("tag")
    prep.add_argument("sha")
    sub.add_parser("version")
    return p


def _emit(data: dict) -> int:
    print(json.dumps(data, ensure_ascii=False), flush=True)
    return 0 if data.get("status") != "error" else 1


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    if (args.remote or args.trusted_keys) and not args.dev:
        print("--remote dan --trusted-keys hanya boleh dengan --dev", file=sys.stderr)
        return 2
    layout = Layout(args.home).ensure()
    _setup_logging(layout)
    remote = args.remote or DEFAULT_REMOTE
    current = os.environ.get("OLYMPUS_VERSION") or layout.read_pointer("current") or ""
    if args.dev:
        log.warning("MODE DEV: remote=%s, kunci=%s", remote, args.trusted_keys or "bawaan")

    if args.cmd == "version":
        return _emit({"status": "ok", "launcher": LAUNCHER_VERSION, "current": current})

    if args.cmd == "run":
        return _run_app(layout)

    if args.cmd in ("check", "prepare"):
        net.use_system_certs()

    if args.cmd == "check":
        try:
            info = update.check(remote, current, layout.read_bad(), previews=args.pratinjau)
        except Exception as e:
            log.exception("cek update gagal")
            return _emit({"status": "error", "message": str(e)})
        if info is None:
            return _emit({"status": "none", "current": current})
        return _emit({"status": "update", "current": current, "tag": info.tag, "sha": info.sha})

    if args.cmd == "prepare":
        try:
            keys = trusted_keys(args.trusted_keys if args.dev else None)
            dest = update.prepare(layout, remote, update.UpdateInfo(args.tag, args.sha), current,
                                  keys, require_runtime=layout.runtimes.is_dir(),
                                  previews=args.pratinjau)
        except Exception as e:
            log.exception("menyiapkan %s gagal", args.tag)
            return _emit({"status": "error", "tag": args.tag, "message": str(e)})
        return _emit({"status": "ready", "tag": args.tag, "path": str(dest)})
    return 2


def _crash_note(layout, text: str):
    """Baris bertanggal di logs/crash.log (galat fatal di atasnya terjadi sebelum waktu ini)."""
    import time
    try:
        with open(layout.logs / "crash.log", "a", encoding="utf-8") as f:
            f.write(f"--- {time.strftime('%Y-%m-%d %H:%M:%S')} peluncur: {text}\n")
    except OSError:
        pass


def _run_app(layout: Layout) -> int:
    """Jalankan aplikasi dengan interpreter yang sama, lalu pulihkan taskbar saat ia berhenti."""
    if instance.running():
        # Olympus lain sudah berjalan: jangan jalankan kedua kalinya, dan jangan sentuh
        # taskbar (pemulihan di bawah akan merusak taskbar milik proses yang berjalan).
        log.info("Olympus sudah berjalan; peluncur kedua berhenti")
        return 0
    version = os.environ.get("OLYMPUS_VERSION", "?")
    log.info("menjalankan aplikasi %s", version)
    try:
        proc = subprocess.Popen(module_command("olympus"), env=os.environ.copy())
    except OSError:
        log.exception("aplikasi tidak bisa dijalankan")
        proc = None
    rc = 1
    if proc is not None:
        rc, hung = hang.watch(proc, layout.state / hang.HEARTBEAT)
        if rc not in (0, EXIT_RESTART):
            _crash_note(layout, f"aplikasi berhenti dengan kode {rc} (0x{rc & 0xFFFFFFFF:08X})"
                        + (", macet" if hung else ""))
        if hung:
            h = layout.read_health()
            if h.get("version") == version and h.get("healthy"):
                log.error("%s macet setelah sehat; dimulai ulang", version)
                rc = EXIT_RESTART
            else:
                log.error("%s macet sebelum sehat; dihitung gagal", version)
    shown = watchdog.restore_taskbar(layout.state)
    try:
        watchdog.remove_appbars(layout.state)
    except Exception:
        log.exception("melepas AppBar gagal")
    if rc not in (0, EXIT_RESTART):
        log.error("aplikasi berhenti dengan kode %s; taskbar dipulihkan (%s jendela)", rc, shown)
    return rc


if __name__ == "__main__":
    sys.exit(main())
