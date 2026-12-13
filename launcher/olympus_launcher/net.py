"""Sertifikat TLS dari penyimpanan Windows (truststore).

Jaringan kantor sering memeriksa HTTPS dengan sertifikat CA perusahaan yang dipasang
admin di Windows. Daftar CA bawaan Python/certifi tidak mengenalnya, sehingga ambil
tag dari GitHub gagal dengan CERTIFICATE_VERIFY_FAILED. truststore membuat modul ssl
memakai verifikasi Windows sendiri: CA perusahaan diterima, verifikasi tetap penuh
(tidak pernah dimatikan).
"""
from __future__ import annotations

import logging

log = logging.getLogger("olympus.launcher.net")
_done = False


def use_system_certs() -> bool:
    global _done
    if _done:
        return True
    try:
        import truststore
        truststore.inject_into_ssl()
    except Exception as e:   # paket tidak ada (runtime lama) atau OS tidak didukung
        log.info("truststore tidak dipakai: %s", e)
        return False
    _done = True
    return True
