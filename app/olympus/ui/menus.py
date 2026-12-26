"""Submenu pengaturan notch. Dipakai menu tray dan menu klik kanan notch (menu yang sama)."""
from __future__ import annotations

from typing import Callable

from PySide6.QtGui import QActionGroup
from PySide6.QtWidgets import QMenu

# (kunci pengaturan, judul submenu, [(nilai, label), ...])
CHOICE_MENUS = [
    ("bentuk_notch", "Bentuk", [
        ("notch", "Notch (menempel di tepi atas)"),
        ("island", "Dynamic Island (mengambang)"),
    ]),
    ("jam_notch", "Jam di notch", [
        ("selalu", "Selalu tampil"),
        ("tanpa_media", "Hanya saat tidak ada media"),
        ("mati", "Mati"),
    ]),
    ("monitor_notch", "Monitor", [
        ("utama", "Monitor utama saja"),
        ("semua", "Semua monitor"),
    ]),
    ("perilaku_notch", "Saat jendela menutupi notch", [
        ("mengalah", "Mengalah jadi garis tipis (disarankan)"),
        ("pesan_ruang", "Pesan ruang: strip 32 px, jam selalu terlihat"),
        ("selalu_di_atas", "Tetap di atas"),
    ]),
    ("buka_kartu", "Buka kartu", [
        ("arahkan", "Saat kursor diam di notch"),
        ("klik", "Hanya saat diklik"),
    ]),
]


TASKBAR_CHOICES = [
    ("ukuran_taskbar", "Ukuran", [("kecil", "Kecil"), ("sedang", "Sedang"), ("besar", "Besar")]),
    ("posisi_ikon_taskbar", "Posisi ikon", [("tengah", "Tengah"), ("kiri", "Kiri")]),
    ("monitor_taskbar", "Monitor", [("semua", "Semua monitor"), ("utama", "Monitor utama saja")]),
]


def _choice(menu: QMenu, config, key: str, title: str, options, on_change):
    sub = menu.addMenu(title)
    group = QActionGroup(sub)
    for value, label in options:
        a = sub.addAction(label)
        a.setCheckable(True)
        a.setChecked(config[key] == value)
        a.triggered.connect(lambda _=False, k=key, v=value: on_change(k, v))
        group.addAction(a)
    return sub


def add_taskbar_look(menu: QMenu, config, on_change: Callable[[str, object], None]):
    """Ukuran, posisi ikon, monitor, sembunyi otomatis, jam detik. Dipakai di menu tray dan
    klik kanan pulau kanan (menu "Taskbar Olympus")."""
    for key, title, options in TASKBAR_CHOICES:
        _choice(menu, config, key, title, options, on_change)
    for key, label in (("taskbar_sembunyi_otomatis", "Sembunyikan otomatis"),
                       ("jam_taskbar_detik", "Jam pakai detik")):
        a = menu.addAction(label)
        a.setCheckable(True)
        a.setChecked(config[key])
        a.toggled.connect(lambda on, k=key: on_change(k, on))


def add_taskbar_setting(menu: QMenu, config, on_change: Callable[[str, object], None]):
    act = menu.addAction("Ganti taskbar Windows (beta)")
    act.setCheckable(True)
    act.setChecked(config["taskbar_aktif"])
    act.toggled.connect(lambda on: on_change("taskbar_aktif", on))
    look = menu.addMenu("Taskbar Olympus")
    add_taskbar_look(look, config, on_change)
    win = menu.addAction("Tombol Win membuka Menu Mulai Olympus")
    win.setCheckable(True)
    win.setChecked(config["tombol_win_mulai"])
    win.setToolTip("Memakai hook keyboard. Matikan kalau antivirus kantor mempermasalahkannya.")
    win.toggled.connect(lambda on: on_change("tombol_win_mulai", on))
    return act


def add_notch_settings(menu: QMenu, config, on_change: Callable[[str, object], None]):
    show = menu.addAction("Tampilkan notch")
    show.setCheckable(True)
    show.setChecked(config["notch_aktif"])
    show.toggled.connect(lambda on: on_change("notch_aktif", on))

    for key, label in (("live_activity", "Live Activity (charger, internet, VPN)"),
                       ("riwayat_clip", "Riwayat clipboard di tab Clip")):
        act = menu.addAction(label)
        act.setCheckable(True)
        act.setChecked(config[key])
        act.toggled.connect(lambda on, k=key: on_change(k, on))

    for key, title, options in CHOICE_MENUS:
        sub = menu.addMenu(title)
        group = QActionGroup(sub)
        for value, label in options:
            act = sub.addAction(label)
            act.setCheckable(True)
            act.setChecked(config[key] == value)
            act.triggered.connect(lambda _=False, k=key, v=value: on_change(k, v))
            group.addAction(act)
        if key == "jam_notch":
            sub.addSeparator()
            sec = sub.addAction("Tampilkan detik")
            sec.setCheckable(True)
            sec.setChecked(config["jam_detik"])
            sec.toggled.connect(lambda on: on_change("jam_detik", on))
