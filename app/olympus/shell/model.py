"""Logika murni taskbar pengganti: jendela mana yang tampil, grup per aplikasi, dan pin.

Tidak memakai Qt atau ctypes, supaya bisa dites di semua OS. Data jendela
datang dari shell/winapi.py (Windows) atau dari tes.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

# Proses sistem yang jendelanya tidak pernah tampil di taskbar.
HIDDEN_EXES = {"textinputhost.exe", "shellexperiencehost.exe", "searchhost.exe",
               "startmenuexperiencehost.exe", "lockapp.exe", "systemsettingsbroker.exe"}


@dataclass(frozen=True)
class WinInfo:
    hwnd: int
    title: str
    exe: str                 # path lengkap exe pemilik (bisa "" kalau tidak bisa dibaca)
    visible: bool = True
    cloaked: bool = False    # disembunyikan DWM (mis. aplikasi di desktop virtual lain)
    tool_window: bool = False
    app_window: bool = False  # WS_EX_APPWINDOW: paksa tampil walau punya owner
    has_owner: bool = False
    minimized: bool = False


def shows_in_taskbar(w: WinInfo) -> bool:
    """Aturan yang mirip taskbar Windows."""
    if not w.visible or w.cloaked or not w.title.strip():
        return False
    if _basename(w.exe).lower() in HIDDEN_EXES:
        return False
    if w.app_window:
        return True
    return not w.tool_window and not w.has_owner


def _basename(path: str) -> str:
    """Nama file dari path Windows atau POSIX (tes berjalan juga di Linux)."""
    return path.replace("\\", "/").rsplit("/", 1)[-1]


_WINDOWSAPPS = re.compile(r"\\windowsapps\\([^\\]+)\\", re.IGNORECASE)


def package_family(path: str) -> str | None:
    """Nama keluarga paket aplikasi Store dari path di WindowsApps.

    `...\\WindowsApps\\Claude_19.28495.1.0_x64__pzs8sxrjxfjjc\\app\\claude.exe` -> `Claude_pzs8sxrjxfjjc`.
    Nama lengkap paket: Nama_Versi_Arsitektur_ResourceId_PublisherId (Nama tanpa garis bawah).
    Folder versi berganti setiap update; keluarga paketnya tetap."""
    m = _WINDOWSAPPS.search(path.replace("/", "\\"))
    if not m:
        return None
    parts = m.group(1).split("_")
    if len(parts) < 5 or not parts[0] or not parts[-1]:
        return None
    return f"{parts[0]}_{parts[-1]}"


def app_key(exe: str) -> str:
    """Kunci grup aplikasi: path exe, huruf kecil, pemisah seragam.

    Aplikasi Store dikunci per keluarga paket ("pkg:claude_pzs8sxrjxfjjc"), baik dari path
    exe di WindowsApps (versi berapa pun) maupun dari "shell:AppsFolder\\<keluarga>!<id>"."""
    p = exe.replace("/", "\\")
    fam = package_family(p)
    if fam:
        return "pkg:" + fam.lower()
    low = p.lower()
    if low.startswith("shell:appsfolder\\") and "!" in low:
        return "pkg:" + low.split("\\", 1)[1].split("!", 1)[0]
    return low


def display_name(exe: str) -> str:
    base = _basename(exe)
    return base[:-4] if base.lower().endswith(".exe") else base


def is_helper(exe: str) -> bool:
    """Proses pembantu (mis. steamwebhelper.exe): jendelanya milik aplikasi yang menjalankannya."""
    return bool(exe) and "helper" in display_name(exe).lower()


def _folder(path: str) -> str:
    p = path.replace("/", "\\").rstrip("\\").lower()
    return p.rsplit("\\", 1)[0] if "\\" in p else ""


def owner_exe(exe: str, parent_exe: str) -> str:
    """Exe yang dipakai untuk mengelompokkan jendela.

    Jendela proses pembantu ikut aplikasi induknya kalau induk ada di folder yang sama atau
    folder di atasnya: Steam\\steam.exe menjalankan Steam\\bin\\cef\\...\\steamwebhelper.exe.
    Selain itu (exe biasa, game yang dijalankan Steam, induk di folder lain) tetap exe-nya sendiri.
    Induk di akar drive atau folder Windows tidak dihitung."""
    if not exe or not parent_exe or not is_helper(exe) or is_helper(parent_exe):
        return exe
    child, parent = _folder(exe), _folder(parent_exe)
    windir = os.environ.get("WINDIR", "C:\\Windows").replace("/", "\\").rstrip("\\").lower()
    if "\\" not in parent or parent == windir or parent.startswith(windir + "\\"):
        return exe
    if child == parent or child.startswith(parent + "\\"):
        return parent_exe
    return exe


@dataclass
class Pin:
    path: str               # yang dijalankan: .lnk atau .exe
    target: str = ""        # exe tujuan (.lnk yang sudah diurai); kosong = sama dengan path
    name: str = ""

    @property
    def key(self) -> str:
        return app_key(self.target or self.path)


@dataclass
class AppEntry:
    key: str
    name: str
    pin: Pin | None = None
    windows: list[WinInfo] = field(default_factory=list)
    exe: str = ""

    @property
    def running(self) -> bool:
        return bool(self.windows)


def owner_by_folder(exe: str, candidates) -> str:
    """Induk exe pembantu tanpa proses berjalan (pin lama saat aplikasinya tertutup): exe bukan
    pembantu dari `candidates` (exe di Menu Mulai) yang foldernya paling dekat di atas folder
    pembantu. Aturan folder sama dengan owner_exe. Tidak ketemu: ""."""
    if not is_helper(exe):
        return ""
    best, depth = "", -1
    for cand in candidates:
        if owner_exe(exe, cand) == cand and cand.lower() != exe.lower():
            d = _folder(cand).count("\\")
            if d > depth:
                best, depth = cand, d
    return best


def build_entries(pins: list[Pin], windows: list[WinInfo],
                  names: dict[str, str] | None = None) -> list[AppEntry]:
    """Pin lebih dulu (urutan pin), lalu aplikasi berjalan yang tidak disematkan
    (urutan kemunculan). Jendela dikelompokkan per exe. `names`: kunci aplikasi -> nama di
    Menu Mulai (dipakai kalau pin tidak punya nama dan untuk aplikasi yang tidak disematkan)."""
    names = names or {}
    entries: dict[str, AppEntry] = {}
    order: list[str] = []
    for pin in pins:
        if pin.key in entries:
            continue
        entries[pin.key] = AppEntry(pin.key, pin.name or names.get(pin.key)
                                    or display_name(pin.target or pin.path),
                                    pin=pin, exe=pin.target or pin.path)
        order.append(pin.key)
    for w in windows:
        if not shows_in_taskbar(w):
            continue
        # Jendela tanpa path exe (proses yang tidak bisa dibaca) jadi grup sendiri.
        key = app_key(w.exe) if w.exe else f"hwnd:{w.hwnd}"
        if key not in entries:
            name = (names.get(key) or display_name(w.exe)) if w.exe else w.title
            entries[key] = AppEntry(key, name, exe=w.exe)
            order.append(key)
        entries[key].windows.append(w)
    return [entries[k] for k in order]


class StableOrder:
    """Urutan tetap untuk aplikasi yang tidak disematkan dan jendela di dalamnya.

    Windows memberi jendela dalam urutan tumpukan (z-order): jendela yang baru diaktifkan pindah
    ke depan, jadi ikon yang tidak disematkan ikut melompat tiap kali fokus berpindah. Di sini
    yang pertama terlihat tetap di depan, sampai aplikasinya ditutup."""

    def __init__(self):
        self._seq = 0
        self._apps: dict[str, int] = {}
        self._wins: dict[int, int] = {}

    def _rank(self, table: dict, key) -> int:
        if key not in table:
            self._seq += 1
            table[key] = self._seq
        return table[key]

    def apply(self, entries: list[AppEntry]) -> list[AppEntry]:
        alive_apps = {e.key for e in entries if not e.pin}
        alive_wins = {w.hwnd for e in entries for w in e.windows}
        for table, alive in ((self._apps, alive_apps), (self._wins, alive_wins)):
            for k in [k for k in table if k not in alive]:
                del table[k]
        for e in entries:
            e.windows.sort(key=lambda w: self._rank(self._wins, w.hwnd))
        pinned = [e for e in entries if e.pin]
        others = sorted((e for e in entries if not e.pin), key=lambda e: self._rank(self._apps, e.key))
        return pinned + others


def click_action(entry: AppEntry, foreground: int) -> tuple[str, int | None]:
    """Apa yang terjadi saat ikon diklik: ("launch", None), ("activate", hwnd),
    ("minimize", hwnd), atau ("choose", None) untuk aplikasi dengan banyak jendela."""
    if not entry.windows:
        return "launch", None
    if len(entry.windows) == 1:
        w = entry.windows[0]
        if w.hwnd == foreground and not w.minimized:
            return "minimize", w.hwnd
        return "activate", w.hwnd
    return "choose", None
