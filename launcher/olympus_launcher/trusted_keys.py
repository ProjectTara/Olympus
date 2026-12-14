"""Kunci publik yang boleh menandatangani rilis Olympus.

Daftar ini disematkan di kode peluncur. Ia hanya bisa berubah lewat rilis
yang sudah ditandatangani oleh salah satu kunci di daftar lama, jadi rantai
kepercayaan tidak pernah putus.

Isinya harus sama dengan `keys/allowed_signers` di akar repo; tes memeriksa ini.
Kunci rahasianya hanya ada di perangkat pemiliknya (lihat docs/RILIS.md).
"""
from __future__ import annotations

from pathlib import Path

from .sshsig import parse_allowed_signers

# Format sama dengan baris allowed_signers: "<principal> ssh-ed25519 <base64>".
# Sejak v1.0.0: satu kunci di laptop pemilik (passphrase). Kunci cadangan bisa ditambahkan
# lewat rilis yang ditandatangani kunci ini.
ALLOWED_SIGNERS = """
olympus-rilis-laptop ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIGtJiYiU9l4NXg8uW8LPzCidSykqJ2AJW4fJBUGL+vul
"""


def trusted_keys(override_file: Path | None = None) -> list[bytes]:
    """Kunci tepercaya. `override_file` hanya boleh dipakai dalam mode dev."""
    if override_file is not None:
        return parse_allowed_signers(Path(override_file).read_text(encoding="utf-8"))
    return parse_allowed_signers(ALLOWED_SIGNERS)
