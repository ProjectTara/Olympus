"""Menjalankan modul Python (peluncur atau aplikasi) dengan interpreter yang sama."""
from __future__ import annotations

import os
import sys


def module_command(module: str, *args: str) -> list[str]:
    """Perintah untuk menjalankan `module` dengan interpreter ini.

    Python embeddable mengabaikan PYTHONPATH, jadi saat dijalankan boot kita
    memakai potongan kode OLYMPUS_RUN_MODULE yang memasang OLYMPUS_PATHS.
    """
    snippet = os.environ.get("OLYMPUS_RUN_MODULE")
    if snippet and os.environ.get("OLYMPUS_PATHS"):
        return [sys.executable, "-c", snippet, module, *args]
    return [sys.executable, "-m", module, *args]
