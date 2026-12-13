"""Olympus: notch dan taskbar pengganti untuk Windows.

Tahap 1 hanya berisi aplikasi placeholder (ikon tray + cek update) untuk
menguji alur boot, update lewat Git, dan rollback dari ujung ke ujung.
"""
import os

APP_NAME = "Olympus"
VERSION = os.environ.get("OLYMPUS_VERSION", "dev")
