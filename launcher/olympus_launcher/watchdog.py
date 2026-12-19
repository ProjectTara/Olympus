"""Pemulihan darurat: memunculkan lagi taskbar asli Windows.

Dipanggil peluncur setiap kali aplikasi berhenti, termasuk saat crash,
supaya pengguna tidak pernah tertinggal tanpa taskbar.
"""
from __future__ import annotations

import sys

SW_SHOW = 5


def restore_taskbar(state_dir=None) -> int:
    """Tampilkan semua taskbar Explorer dan pulihkan pengaturan autohide yang dicatat
    taskbar pengganti di state/taskbar.json. Kembalikan jumlah jendela yang ditampilkan."""
    if state_dir is not None:
        _restore_autohide(state_dir)
    if sys.platform != "win32":
        return 0
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    user32.FindWindowW.restype = wintypes.HWND          # handle utuh 64-bit (tests/test_ctypes_rules)
    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    shown = 0
    hwnd = user32.FindWindowW("Shell_TrayWnd", None)
    if hwnd:
        user32.ShowWindow(hwnd, SW_SHOW)
        shown += 1

    found = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(h, _lparam):
        buf = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(h, buf, 64)
        if buf.value == "Shell_SecondaryTrayWnd":
            found.append(h)
        return True

    user32.EnumWindows(WNDENUMPROC(_cb), 0)
    for h in found:
        user32.ShowWindow(h, SW_SHOW)
        shown += 1
    return shown


def remove_appbars(state_dir) -> int:
    """Lepas AppBar (mode "Pesan ruang") yang tertinggal kalau aplikasi crash.

    Handle dicatat aplikasi di state/appbars.json. Tanpa ini, ruang di atas
    layar bisa tetap terpesan sampai Explorer dimulai ulang.
    """
    import json
    from pathlib import Path
    path = Path(state_dir) / "appbars.json"
    try:
        hwnds = json.loads(path.read_text(encoding="utf-8")).get("hwnd", [])
    except (FileNotFoundError, ValueError, AttributeError):
        return 0
    removed = 0
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class APPBARDATA(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND),
                        ("uCallbackMessage", wintypes.UINT), ("uEdge", wintypes.UINT),
                        ("rc", wintypes.RECT), ("lParam", wintypes.LPARAM)]

        # Prototipe sendiri: jangan bergantung pada argtypes global yang mungkin
        # sudah diatur modul lain untuk struktur APPBARDATA yang berbeda kelasnya.
        sh_appbar = ctypes.WINFUNCTYPE(ctypes.c_size_t, wintypes.DWORD, ctypes.c_void_p)(
            ("SHAppBarMessage", ctypes.windll.shell32))
        for h in hwnds:
            d = APPBARDATA()
            d.cbSize = ctypes.sizeof(d)
            d.hWnd = int(h)
            sh_appbar(1, ctypes.addressof(d))  # ABM_REMOVE
            removed += 1
    path.unlink(missing_ok=True)
    return removed


def _restore_autohide(state_dir):
    """Kembalikan "sembunyikan taskbar otomatis" ke nilai aslinya, lalu hapus catatannya."""
    import json
    from pathlib import Path
    path = Path(state_dir) / "taskbar.json"
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return
    # Selalu tulis nilai asli (nyala atau mati): tombol ^ bisa saja mematikan autohide
    # sementara saat aplikasi crash, jadi "asli = nyala" juga perlu dipulihkan.
    original = saved.get("autohide_original") if isinstance(saved, dict) else None
    if sys.platform == "win32" and isinstance(original, bool):
        import ctypes
        from ctypes import wintypes

        class APPBARDATA(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND),
                        ("uCallbackMessage", wintypes.UINT), ("uEdge", wintypes.UINT),
                        ("rc", wintypes.RECT), ("lParam", wintypes.LPARAM)]

        sh_appbar = ctypes.WINFUNCTYPE(ctypes.c_size_t, wintypes.DWORD, ctypes.c_void_p)(
            ("SHAppBarMessage", ctypes.windll.shell32))
        d = APPBARDATA()
        d.cbSize = ctypes.sizeof(d)
        find = ctypes.windll.user32.FindWindowW
        find.restype, find.argtypes = wintypes.HWND, [wintypes.LPCWSTR, wintypes.LPCWSTR]
        d.hWnd = find("Shell_TrayWnd", None)
        d.lParam = 1 if original else 0     # ABS_AUTOHIDE
        sh_appbar(10, ctypes.addressof(d))  # ABM_SETSTATE
    path.unlink(missing_ok=True)
