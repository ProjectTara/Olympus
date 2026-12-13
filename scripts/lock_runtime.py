"""Buat requirements/runtime.lock: semua dependensi runtime Windows (termasuk turunan)
dengan versi tepat dan hash SHA-256 wheel win_amd64 / Python 3.12.

    python scripts/lock_runtime.py

Dijalankan oleh pengembang (atau Claude) setiap requirements/runtime.txt berubah.
Installer membangun runtime dengan `pip install --require-hashes -r runtime.lock`,
jadi paket yang isinya berbeda dari saat dikunci akan ditolak.
"""
from __future__ import annotations

import hashlib
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "requirements" / "runtime.txt"
OUT = ROOT / "requirements" / "runtime.lock"
WIN_ONLY = re.compile(r";\s*sys_platform\s*==\s*\"win32\"\s*$")


def _metadata_version(whl: Path) -> str:
    with zipfile.ZipFile(whl) as z:
        meta = next(n for n in z.namelist() if n.endswith(".dist-info/METADATA"))
        for line in z.read(meta).decode("utf-8").splitlines():
            if line.startswith("Version:"):
                return line.split(":", 1)[1].strip()
    raise ValueError(f"versi tidak ditemukan di {whl.name}")


def main() -> int:
    lines = [l.strip() for l in SRC.read_text(encoding="utf-8").splitlines()
             if l.strip() and not l.strip().startswith("#")]
    # pip mengevaluasi penanda platform terhadap mesin ini, bukan --platform; buang
    # penandanya saat mengunduh, lalu catat paket mana yang khusus Windows.
    win_only = {re.split(r"[=<>!; ]", l)[0].lower() for l in lines if WIN_ONLY.search(l)}
    plain = [WIN_ONLY.sub("", l) for l in lines]
    with tempfile.TemporaryDirectory() as tmp:
        req = Path(tmp) / "req.txt"
        req.write_text("\n".join(plain) + "\n", encoding="utf-8")
        wheels = Path(tmp) / "w"
        subprocess.run([sys.executable, "-m", "pip", "download", "--quiet", "--disable-pip-version-check",
                        "--only-binary=:all:", "--platform", "win_amd64", "--python-version", "3.12",
                        "--implementation", "cp", "-d", str(wheels), "-r", str(req)], check=True)
        out = ["# Dibuat oleh scripts/lock_runtime.py dari requirements/runtime.txt. Jangan diedit.",
               "# Wheel win_amd64, CPython 3.12. Dipasang dengan: pip install --require-hashes -r runtime.lock"]
        rows = []
        for whl in sorted(wheels.glob("*.whl")):
            name = whl.name.split("-")[0]
            norm = name.replace("_", "-").lower()
            version = _metadata_version(whl)   # nama file tidak memuat epoch (mis. 4!10.0...)
            digest = hashlib.sha256(whl.read_bytes()).hexdigest()
            marker = '; sys_platform == "win32"' if norm in win_only or norm.startswith("winrt") else ""
            rows.append(f"{norm}=={version}{marker} --hash=sha256:{digest}")   # penanda SEBELUM --hash
        if not rows:
            print("tidak ada wheel terunduh", file=sys.stderr)
            return 1
    OUT.write_text("\n".join(out + sorted(rows)) + "\n", encoding="utf-8")
    print(f"{len(rows)} paket dikunci di {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
