"""Kunci publik yang boleh menandatangani rilis Olympus.

Daftar ini disematkan di kode peluncur. Ia hanya bisa berubah lewat rilis
yang sudah ditandatangani oleh salah satu kunci di daftar lama, jadi rantai
kepercayaan tidak pernah putus.

Isinya harus sama dengan `keys/allowed_signers` di akar repo; tes memeriksa ini.
Selama daftar kosong, peluncur menolak semua update (tahap 1 belum punya kunci asli).
"""
from __future__ import annotations

from pathlib import Path

from .sshsig import parse_allowed_signers

# Format sama dengan baris allowed_signers: "<principal> ssh-ed25519 <base64>".
# Rencana: satu kunci per perangkat ditambah satu kunci cadangan offline.
ALLOWED_SIGNERS = """
"""


def trusted_keys(override_file: Path | None = None) -> list[bytes]:
    """Kunci tepercaya. `override_file` hanya boleh dipakai dalam mode dev."""
    if override_file is not None:
        return parse_allowed_signers(Path(override_file).read_text(encoding="utf-8"))
    return parse_allowed_signers(ALLOWED_SIGNERS)
