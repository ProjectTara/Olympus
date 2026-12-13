"""Lokasi folder dan file status Olympus.

Format file status di sini harus sama dengan yang dibaca `boot/boot.pyw`.
Boot sengaja tidak mengimpor modul ini (boot tidak pernah diperbarui),
jadi kalau format diubah, ubah juga boot dan tes `tests/launcher/test_boot.py`.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path


def default_home() -> Path:
    env = os.environ.get("OLYMPUS_HOME")
    if env:
        return Path(env)
    if sys.platform == "win32":
        return Path(os.environ["LOCALAPPDATA"]) / "Olympus"
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return Path(base) / "Olympus"


class Layout:
    def __init__(self, home: Path | None = None):
        self.home = Path(home) if home else default_home()
        self.versions = self.home / "versions"
        self.state = self.home / "state"
        self.repo = self.home / "repo"
        self.runtimes = self.home / "runtimes"
        self.logs = self.home / "logs"
        self.config = self.home / "config"

    def ensure(self):
        for p in (self.versions, self.state, self.logs, self.config):
            p.mkdir(parents=True, exist_ok=True)
        return self

    # ------------------------------------------------------------ pointers
    def _ptr(self, name: str) -> Path:
        return self.state / name

    def read_pointer(self, name: str) -> str | None:
        try:
            value = self._ptr(name).read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            return None
        return value or None

    def write_pointer(self, name: str, value: str | None):
        if value is None:
            try:
                self._ptr(name).unlink()
            except FileNotFoundError:
                pass
            return
        atomic_write_text(self._ptr(name), value + "\n")

    # ------------------------------------------------------------ health / bad
    def read_health(self) -> dict:
        return read_json(self.state / "health.json", {})

    def write_health(self, data: dict):
        atomic_write_text(self.state / "health.json", json.dumps(data))

    def mark_healthy(self, version: str):
        h = self.read_health()
        if h.get("version") == version:
            h["healthy"] = True
            self.write_health(h)

    def read_bad(self) -> set[str]:
        return set(read_json(self.state / "bad.json", {}).get("bad", []))

    def add_bad(self, version: str):
        bad = self.read_bad() | {version}
        atomic_write_text(self.state / "bad.json", json.dumps({"bad": sorted(bad)}))


def read_json(path: Path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return default


def atomic_write_text(path: Path, text: str):
    """Tulis ke file sementara di folder yang sama, lalu ganti dengan os.replace."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix="." + path.name + ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
        raise


class LockBusy(Exception):
    pass


@contextmanager
def file_lock(path: Path, stale_seconds: int = 1800):
    """Kunci sederhana berbasis O_EXCL. Kunci yang lebih tua dari 30 menit dianggap basi."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    for attempt in (1, 2):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            try:
                age = time.time() - path.stat().st_mtime
            except FileNotFoundError:
                continue
            if attempt == 1 and age > stale_seconds:
                path.unlink(missing_ok=True)
                continue
            raise LockBusy("proses update lain sedang berjalan")
    else:
        raise LockBusy("proses update lain sedang berjalan")
    try:
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        yield
    finally:
        path.unlink(missing_ok=True)
