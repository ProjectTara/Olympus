"""Menyusun folder instalasi Olympus untuk installer pratinjau (dijalankan di Windows).

Hasil di build/Olympus/:
    boot.pyw
    Olympus.cmd                      pemicu untuk versi portable
    runtimes/base/                   Python embeddable + dependensi + RUNTIME_ID
    versions/<versi>/                isi commit saat ini (git archive HEAD)
    state/current, state/pending     penunjuk versi awal

Pemakaian (dari akar repo, dengan Python 3.12 64-bit yang sama ABI-nya):
    python packaging/build_preview.py --version v0.1.0
    python packaging/build_preview.py --version v0.1.0 --smoke   + uji asap

Ini installer PRATINJAU. Versi resmi (tahap 4) memakai tag bertanda tangan,
hash dependensi yang disematkan, dan hash Python embeddable yang disematkan.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build" / "Olympus"
PY_VERSION = "3.12.10"  # versi 3.12 terakhir yang punya paket embeddable resmi
PY_URL = f"https://www.python.org/ftp/python/{PY_VERSION}/python-{PY_VERSION}-embed-amd64.zip"
# Diisi setelah dicek manual; selama None, hash hanya dicatat di log build.
PY_SHA256: str | None = None

LAUNCH_CMD = """@echo off
rem Menjalankan Olympus versi portable tanpa jendela konsol.
start "" "%~dp0runtimes\\base\\pythonw.exe" "%~dp0boot.pyw"
"""


def log(msg: str):
    print(f"[build] {msg}", flush=True)


def download_python(dest: Path):
    log(f"mengunduh {PY_URL}")
    data = urllib.request.urlopen(PY_URL, timeout=120).read()
    digest = hashlib.sha256(data).hexdigest()
    log(f"SHA-256 python embeddable: {digest}")
    if PY_SHA256 and digest != PY_SHA256:
        raise SystemExit("hash Python embeddable tidak cocok; build dihentikan")
    zipfile.ZipFile(io.BytesIO(data)).extractall(dest)
    # Aktifkan site-packages. Python embeddable membaca path HANYA dari file ._pth.
    pth = next(dest.glob("python*._pth"))
    lines = [ln for ln in pth.read_text().splitlines() if ln.strip() and not ln.startswith("#")]
    lines += ["Lib\\site-packages", "import site"]
    pth.write_text("\n".join(lines) + "\n")
    log(f"{pth.name}: {lines}")


def install_packages(dest: Path):
    target = dest / "Lib" / "site-packages"
    target.mkdir(parents=True, exist_ok=True)
    log("memasang dependensi runtime")
    subprocess.run([sys.executable, "-m", "pip", "install", "--no-compile", "--disable-pip-version-check",
                    "--target", str(target), "-r", str(ROOT / "requirements" / "runtime.txt")],
                   check=True)
    # Buang file yang tidak dipakai saat runtime supaya installer lebih kecil.
    for pattern in ("**/__pycache__", "**/*.dist-info/RECORD"):
        for p in target.glob(pattern):
            shutil.rmtree(p, ignore_errors=True) if p.is_dir() else p.unlink(missing_ok=True)


def export_version(dest: Path):
    log(f"mengekspor HEAD ke {dest}")
    data = subprocess.run(["git", "archive", "--format=tar", "HEAD"], cwd=ROOT, check=True,
                          capture_output=True).stdout
    dest.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        tar.extractall(dest, filter="data")


def build(version: str) -> Path:
    if BUILD.exists():
        shutil.rmtree(BUILD)
    runtime_id = json.loads((ROOT / "release.json").read_text())["runtime"]
    rt = BUILD / "runtimes" / "base"
    rt.mkdir(parents=True)
    download_python(rt)
    install_packages(rt)
    (rt / "RUNTIME_ID").write_text(runtime_id + "\n")
    export_version(BUILD / "versions" / version)
    shutil.copy2(ROOT / "boot" / "boot.pyw", BUILD / "boot.pyw")
    (BUILD / "Olympus.cmd").write_text(LAUNCH_CMD, newline="\r\n")
    (BUILD / "state").mkdir()
    (BUILD / "state" / "current").write_text(version + "\n")
    # Installer menulis "pending" (selalu) dan "current" (hanya instalasi pertama).
    # Saat memasang di atas versi lama, boot memasang pending dan menyimpan versi
    # lama sebagai "previous", jadi rollback tetap mungkin.
    (BUILD / "state" / "pending").write_text(version + "\n")
    log(f"selesai: {BUILD} (runtime {runtime_id}, versi {version})")
    return BUILD


def smoke(build_dir: Path, version: str):
    """Jalankan boot dari salinan build dengan Python embeddable asli, Qt offscreen."""
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "Olympus"
        shutil.copytree(build_dir, copy)
        env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "OLYMPUS_SMOKE_TEST": "1",
               "OLYMPUS_BOOT_QUIET": "1"}
        for k in ("OLYMPUS_HOME", "PYTHONPATH", "PYTHONHOME"):
            env.pop(k, None)
        py = copy / "runtimes" / "base" / "python.exe"
        log("uji asap: boot dengan Python embeddable")
        rc = subprocess.run([str(py), str(copy / "boot.pyw")], env=env, timeout=180).returncode
        health = json.loads((copy / "state" / "health.json").read_text())
        for name in ("boot.log", "launcher.log", "olympus.log"):
            p = copy / "logs" / name
            if p.exists():
                log(f"--- {name} ---\n{p.read_text(encoding='utf-8', errors='replace')}")
        if rc != 0 or health != {"version": version, "attempts": 0, "healthy": True}:
            raise SystemExit(f"uji asap gagal: kode {rc}, health {health}")
        log("uji asap lulus")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--version", required=True)
    p.add_argument("--smoke", action="store_true")
    args = p.parse_args()
    if sys.platform != "win32":
        raise SystemExit("skrip ini harus dijalankan di Windows")
    out = build(args.version)
    if args.smoke:
        smoke(out, args.version)


if __name__ == "__main__":
    main()
