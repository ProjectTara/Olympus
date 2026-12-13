"""Manifest SHA-256 seluruh file sebuah versi.

Format teks manifest: satu baris per file, diurutkan menurut path (UTF-8):

    <sha256 isi file>  <path dengan garis miring />

Nilai manifest = SHA-256 dari teks itu. Nilainya ditulis di pesan tag yang
ditandatangani, sehingga isi versi terikat ke SHA-256, tidak hanya SHA-1 Git.
Mode file (executable) sengaja tidak dihitung, karena Windows tidak punya.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Iterable


def manifest_text(entries: Iterable[tuple[str, bytes]]) -> str:
    lines = []
    for path, data in entries:
        if "\\" in path or path.startswith("/") or ".." in path.split("/"):
            raise ValueError(f"path tidak sah di manifest: {path!r}")
        lines.append((path.encode("utf-8"), f"{hashlib.sha256(data).hexdigest()}  {path}\n"))
    lines.sort(key=lambda x: x[0])
    paths = [p for p, _ in lines]
    if len(paths) != len(set(paths)):
        raise ValueError("path ganda di manifest")
    return "".join(line for _, line in lines)


def manifest_hash(entries: Iterable[tuple[str, bytes]]) -> str:
    return hashlib.sha256(manifest_text(entries).encode("utf-8")).hexdigest()


def iter_dir(root: Path):
    """Semua file biasa di bawah `root`. Symlink ditolak."""
    root = Path(root)
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for name in dirnames:
            if os.path.islink(os.path.join(dirpath, name)):
                raise ValueError(f"symlink tidak diizinkan: {name}")
        for name in sorted(filenames):
            full = Path(dirpath) / name
            if full.is_symlink():
                raise ValueError(f"symlink tidak diizinkan: {name}")
            rel = full.relative_to(root).as_posix()
            yield rel, full.read_bytes()


def manifest_of_dir(root: Path) -> str:
    return manifest_hash(iter_dir(root))
