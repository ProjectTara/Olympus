"""Peluncur Olympus: mengambil, memverifikasi, dan memasang versi aplikasi dari Git.

Paket ini hanya bergantung pada pustaka standar ditambah `dulwich` dan
`cryptography`. Ia tidak boleh mengimpor PySide6 atau kode aplikasi, supaya
peluncur tetap bisa memulihkan keadaan walaupun aplikasi rusak.
"""

LAUNCHER_VERSION = "1.0.0"

# Kode keluar yang dipakai bersama oleh boot, peluncur, dan aplikasi.
EXIT_OK = 0
EXIT_RESTART = 75  # aplikasi minta dimulai ulang (misalnya setelah update siap)
