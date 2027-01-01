"""Panggilan Win32 untuk taskbar pengganti (ctypes, tanpa admin).

Di luar Windows semua fungsi aman: daftar jendela kosong dan aksi tidak melakukan apa-apa.
Prototipe ctypes dibuat lokal (WINFUNCTYPE), bukan lewat argtypes global, supaya tidak
bentrok dengan modul lain yang memakai fungsi Windows yang sama.
"""
from __future__ import annotations

import logging
import os
import sys

from .model import WinInfo, is_helper, owner_exe

log = logging.getLogger("olympus.shell.winapi")

IS_WINDOWS = sys.platform == "win32"

# Tombol virtual
VK_LWIN, VK_MENU = 0x5B, 0x12
VK_VOLUME_MUTE, VK_VOLUME_DOWN, VK_VOLUME_UP = 0xAD, 0xAE, 0xAF
KEY_S, KEY_A, KEY_N, KEY_T = 0x53, 0x41, 0x4E, 0x54
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x4000
WM_HOTKEY = 0x0312

ABM_NEW, ABM_REMOVE, ABM_QUERYPOS, ABM_SETPOS, ABM_GETSTATE, ABM_SETSTATE = 0, 1, 2, 3, 4, 10
ABE_TOP, ABE_BOTTOM = 1, 3
ABS_AUTOHIDE, ABS_ALWAYSONTOP = 1, 2
ABN_POSCHANGED, ABN_FULLSCREENAPP = 1, 2

if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes as wt

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    dwmapi = ctypes.windll.dwmapi
    shell32 = ctypes.windll.shell32

    def _fn(dll, name, restype, *argtypes):
        return ctypes.WINFUNCTYPE(restype, *argtypes)((name, dll))

    _EnumWindows = _fn(user32, "EnumWindows", wt.BOOL,
                       ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM), wt.LPARAM)
    WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    _GetWindowTextW = _fn(user32, "GetWindowTextW", ctypes.c_int, wt.HWND, wt.LPWSTR, ctypes.c_int)
    _GetWindowTextLengthW = _fn(user32, "GetWindowTextLengthW", ctypes.c_int, wt.HWND)
    _IsWindowVisible = _fn(user32, "IsWindowVisible", wt.BOOL, wt.HWND)
    _IsIconic = _fn(user32, "IsIconic", wt.BOOL, wt.HWND)
    _GetWindow = _fn(user32, "GetWindow", wt.HWND, wt.HWND, wt.UINT)
    _GetWindowLongPtrW = _fn(user32, "GetWindowLongPtrW", ctypes.c_ssize_t, wt.HWND, ctypes.c_int)
    _GetWindowThreadProcessId = _fn(user32, "GetWindowThreadProcessId", wt.DWORD, wt.HWND,
                                    ctypes.POINTER(wt.DWORD))
    _GetForegroundWindow = _fn(user32, "GetForegroundWindow", wt.HWND)
    _SetForegroundWindow = _fn(user32, "SetForegroundWindow", wt.BOOL, wt.HWND)
    _ShowWindow = _fn(user32, "ShowWindow", wt.BOOL, wt.HWND, ctypes.c_int)
    _PostMessageW = _fn(user32, "PostMessageW", wt.BOOL, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
    _FindWindowW = _fn(user32, "FindWindowW", wt.HWND, wt.LPCWSTR, wt.LPCWSTR)
    _FindWindowExW = _fn(user32, "FindWindowExW", wt.HWND, wt.HWND, wt.HWND, wt.LPCWSTR, wt.LPCWSTR)
    _keybd_event = _fn(user32, "keybd_event", None, wt.BYTE, wt.BYTE, wt.DWORD, ctypes.c_size_t)
    _GetCursorPos = _fn(user32, "GetCursorPos", wt.BOOL, ctypes.POINTER(wt.POINT))
    _WindowFromPoint = _fn(user32, "WindowFromPoint", wt.HWND, wt.POINT)
    _GetAncestor = _fn(user32, "GetAncestor", wt.HWND, wt.HWND, wt.UINT)
    _GetClassNameW = _fn(user32, "GetClassNameW", ctypes.c_int, wt.HWND, wt.LPWSTR, ctypes.c_int)
    _GetWindowRect = _fn(user32, "GetWindowRect", wt.BOOL, wt.HWND, ctypes.POINTER(wt.RECT))
    _IsWindow = _fn(user32, "IsWindow", wt.BOOL, wt.HWND)
    _MonitorFromWindow = _fn(user32, "MonitorFromWindow", wt.HMONITOR, wt.HWND, wt.DWORD)

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT),
                    ("dwFlags", wt.DWORD)]

    _GetMonitorInfoW = _fn(user32, "GetMonitorInfoW", wt.BOOL, wt.HMONITOR,
                           ctypes.POINTER(MONITORINFO))
    _RegisterHotKey = _fn(user32, "RegisterHotKey", wt.BOOL, wt.HWND, ctypes.c_int, wt.UINT, wt.UINT)
    _UnregisterHotKey = _fn(user32, "UnregisterHotKey", wt.BOOL, wt.HWND, ctypes.c_int)
    _RegisterWindowMessageW = _fn(user32, "RegisterWindowMessageW", wt.UINT, wt.LPCWSTR)
    _RegisterShellHookWindow = _fn(user32, "RegisterShellHookWindow", wt.BOOL, wt.HWND)
    _DeregisterShellHookWindow = _fn(user32, "DeregisterShellHookWindow", wt.BOOL, wt.HWND)
    _SetWindowPos = _fn(user32, "SetWindowPos", wt.BOOL, wt.HWND, wt.HWND, ctypes.c_int,
                        ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT)
    _BeginDeferWindowPos = _fn(user32, "BeginDeferWindowPos", wt.HANDLE, ctypes.c_int)
    _DeferWindowPos = _fn(user32, "DeferWindowPos", wt.HANDLE, wt.HANDLE, wt.HWND, wt.HWND,
                          ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT)
    _EndDeferWindowPos = _fn(user32, "EndDeferWindowPos", wt.BOOL, wt.HANDLE)

    class WINDOWPLACEMENT(ctypes.Structure):
        _fields_ = [("length", wt.UINT), ("flags", wt.UINT), ("showCmd", wt.UINT),
                    ("ptMinPosition", wt.POINT), ("ptMaxPosition", wt.POINT),
                    ("rcNormalPosition", wt.RECT), ("rcDevice", wt.RECT)]

    _GetWindowPlacement = _fn(user32, "GetWindowPlacement", wt.BOOL, wt.HWND,
                              ctypes.POINTER(WINDOWPLACEMENT))
    WINEVENTPROC = ctypes.WINFUNCTYPE(None, wt.HANDLE, wt.DWORD, wt.HWND, wt.LONG, wt.LONG,
                                      wt.DWORD, wt.DWORD)
    _SetWinEventHook = _fn(user32, "SetWinEventHook", wt.HANDLE, wt.DWORD, wt.DWORD, wt.HMODULE,
                           WINEVENTPROC, wt.DWORD, wt.DWORD, wt.DWORD)
    _UnhookWinEvent = _fn(user32, "UnhookWinEvent", wt.BOOL, wt.HANDLE)
    _DwmFlush = _fn(dwmapi, "DwmFlush", ctypes.c_long)
    _OpenProcess = _fn(kernel32, "OpenProcess", wt.HANDLE, wt.DWORD, wt.BOOL, wt.DWORD)
    _GetCurrentProcess = _fn(kernel32, "GetCurrentProcess", wt.HANDLE)
    advapi32 = ctypes.windll.advapi32
    _OpenProcessToken = _fn(advapi32, "OpenProcessToken", wt.BOOL, wt.HANDLE, wt.DWORD,
                            ctypes.POINTER(wt.HANDLE))
    _GetTokenInformation = _fn(advapi32, "GetTokenInformation", wt.BOOL, wt.HANDLE, ctypes.c_int,
                               ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD))
    _CloseHandle = _fn(kernel32, "CloseHandle", wt.BOOL, wt.HANDLE)
    _QueryFullProcessImageNameW = _fn(kernel32, "QueryFullProcessImageNameW", wt.BOOL, wt.HANDLE,
                                      wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD))
    _DwmGetWindowAttribute = _fn(dwmapi, "DwmGetWindowAttribute", ctypes.c_long, wt.HWND, wt.DWORD,
                                 ctypes.c_void_p, wt.DWORD)
    _SHAppBarMessage = _fn(shell32, "SHAppBarMessage", ctypes.c_size_t, wt.DWORD, ctypes.c_void_p)

    class APPBARDATA(ctypes.Structure):
        _fields_ = [("cbSize", wt.DWORD), ("hWnd", wt.HWND), ("uCallbackMessage", wt.UINT),
                    ("uEdge", wt.UINT), ("rc", wt.RECT), ("lParam", wt.LPARAM)]

    GW_OWNER = 4
    GWL_EXSTYLE = -20
    WS_EX_TOOLWINDOW, WS_EX_APPWINDOW = 0x80, 0x40000
    DWMWA_CLOAKED = 14
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    SW_HIDE, SW_SHOW, SW_RESTORE, SW_MINIMIZE = 0, 5, 9, 6
    WM_CLOSE = 0x0010
    WM_SYSCOMMAND, SC_CLOSE = 0x0112, 0xF060
    TOKEN_QUERY, TOKEN_ELEVATION = 0x0008, 20

    def _abd(hwnd=None) -> "APPBARDATA":
        d = APPBARDATA()
        d.cbSize = ctypes.sizeof(d)
        d.hWnd = hwnd
        return d

    def appbar_message(msg: int, d: "APPBARDATA") -> int:
        return _SHAppBarMessage(msg, ctypes.addressof(d))

    def register_window_message(name: str) -> int:
        return _RegisterWindowMessageW(name)

    def register_shell_hook(hwnd: int) -> int:
        """Terima pesan shell (jendela minta perhatian, jendela aktif). Hasil: nomor pesan
        "SHELLHOOK" yang datang ke jendela itu, atau 0 kalau ditolak."""
        if not _RegisterShellHookWindow(hwnd):
            return 0
        return _RegisterWindowMessageW("SHELLHOOK")

    def unregister_shell_hook(hwnd: int):
        _DeregisterShellHookWindow(hwnd)


# ---------------------------------------------------------------- jendela
_exe_cache: dict[int, str] = {}


def _exe_of(pid: int) -> str:
    if pid in _exe_cache:
        return _exe_cache[pid]
    path = ""
    h = _OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if h:
        try:
            buf = ctypes.create_unicode_buffer(1024)
            size = wt.DWORD(len(buf))
            if _QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                path = buf.value
        finally:
            _CloseHandle(h)
    if len(_exe_cache) > 500:
        _exe_cache.clear()
    _exe_cache[pid] = path
    return path


_owner_cache: dict[int, str] = {}


def _prune_pid_caches(alive: set[int]):
    """Buang pid yang tidak punya jendela lagi: Windows memakai ulang nomor pid, jadi exe yang
    tersimpan untuk pid lama bisa salah untuk proses baru (ikon masuk kelompok yang salah)."""
    for cache in (_exe_cache, _owner_cache):
        for pid in [p for p in cache if p not in alive]:
            del cache[pid]
helper_owners: dict[str, str] = {}      # exe pembantu (huruf kecil) -> exe induk; untuk pin lama


def _parent_pid(pid: int) -> int:
    try:
        import psutil
        return psutil.Process(pid).ppid() or 0
    except Exception:
        return 0


def _app_exe(pid: int) -> str:
    """Exe untuk mengelompokkan jendela: exe proses, atau induknya kalau proses ini pembantu
    (model.owner_exe). Induk dicari hanya untuk exe pembantu, lalu disimpan per pid."""
    exe = _exe_of(pid)
    if not is_helper(exe):
        return exe
    if pid in _owner_cache:
        return _owner_cache[pid]
    owner, cur = exe, pid
    for _ in range(4):                     # pembantu yang dijalankan pembantu yang sama: naik lagi
        ppid = _parent_pid(cur)
        parent = _exe_of(ppid) if ppid else ""
        if parent and parent.lower() == exe.lower():
            cur = ppid
            continue
        owner = owner_exe(exe, parent)
        break
    if len(_owner_cache) > 500:
        _owner_cache.clear()
    _owner_cache[pid] = owner
    if owner != exe and helper_owners.get(exe.lower()) != owner:
        helper_owners[exe.lower()] = owner
        log.info("jendela %s dikelompokkan ke %s", exe.rsplit("\\", 1)[-1], owner)
    return owner


def list_windows() -> list[WinInfo]:
    """Semua jendela tingkat atas yang terlihat, dengan atribut untuk aturan taskbar."""
    if not IS_WINDOWS:
        return []
    own_pid = os.getpid()
    out: list[WinInfo] = []

    seen: set[int] = set()

    def cb(hwnd, _lparam):
        try:
            if not _IsWindowVisible(hwnd):
                return True
            pid = wt.DWORD(0)
            _GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            seen.add(pid.value)
            if pid.value == own_pid:
                return True
            n = _GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(n + 1)
            _GetWindowTextW(hwnd, buf, n + 1)
            ex = _GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
            cloaked = ctypes.c_int(0)
            _DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
            out.append(WinInfo(
                hwnd=int(hwnd), title=buf.value, exe=_app_exe(pid.value), visible=True,
                cloaked=bool(cloaked.value), tool_window=bool(ex & WS_EX_TOOLWINDOW),
                app_window=bool(ex & WS_EX_APPWINDOW), has_owner=bool(_GetWindow(hwnd, GW_OWNER)),
                minimized=bool(_IsIconic(hwnd))))
        except Exception:
            log.exception("membaca jendela gagal")
        return True

    _EnumWindows(WNDENUMPROC(cb), 0)
    _prune_pid_caches(seen)
    return out


def foreground() -> int:
    return int(_GetForegroundWindow() or 0) if IS_WINDOWS else 0


def activate(hwnd: int):
    """Bawa jendela ke depan. Jendela kita tidak menerima fokus (WS_EX_NOACTIVATE), jadi
    Windows bisa menolak SetForegroundWindow; tekan-lepas Alt membuka kunci itu."""
    if not IS_WINDOWS:
        return
    if _IsIconic(hwnd):
        _ShowWindow(hwnd, SW_RESTORE)
    if not _SetForegroundWindow(hwnd) or foreground() != hwnd:
        _keybd_event(VK_MENU, 0, 0, 0)
        _keybd_event(VK_MENU, 0, 2, 0)
        _SetForegroundWindow(hwnd)


def is_minimized(hwnd: int) -> bool:
    return bool(IS_WINDOWS and hwnd and _IsIconic(hwnd))


def minimize(hwnd: int):
    if IS_WINDOWS:
        _ShowWindow(hwnd, SW_MINIMIZE)


HSHELL_WINDOWACTIVATED, HSHELL_RUDEAPPACTIVATED, HSHELL_FLASH = 4, 0x8004, 0x8006
# Windows bertanya ke shell di mana tombol taskbar sebuah jendela (tujuan animasi minimalkan,
# asal animasi pulihkan). lParam menunjuk SHELLHOOKINFO; isi rc lalu jawab TRUE.
HSHELL_GETMINRECT = 5
if IS_WINDOWS:
    class SHELLHOOKINFO(ctypes.Structure):
        _fields_ = [("hwnd", ctypes.c_void_p), ("rc", wt.RECT)]


def close_window(hwnd: int) -> bool:
    """Tutup seperti tombol × jendela itu (SC_CLOSE), WM_CLOSE sebagai cadangan.
    Jendela milik aplikasi administrator mengabaikan pesan ini (UIPI); lihat is_elevated."""
    if not IS_WINDOWS:
        return False
    return bool(_PostMessageW(hwnd, WM_SYSCOMMAND, SC_CLOSE, 0) or _PostMessageW(hwnd, WM_CLOSE, 0, 0))


def window_open(hwnd: int) -> bool:
    return bool(IS_WINDOWS and hwnd and _IsWindow(hwnd) and _IsWindowVisible(hwnd))


def _token_elevated(handle) -> bool | None:
    tok = wt.HANDLE()
    if not _OpenProcessToken(handle, TOKEN_QUERY, ctypes.byref(tok)):
        return None
    try:
        val, size = wt.DWORD(), wt.DWORD()
        if not _GetTokenInformation(tok, TOKEN_ELEVATION, ctypes.byref(val), ctypes.sizeof(val),
                                    ctypes.byref(size)):
            return None
        return bool(val.value)
    finally:
        _CloseHandle(tok)


def window_exe(hwnd: int) -> str:
    """Exe (dikelompokkan seperti di taskbar) pemilik jendela; "" kalau tidak terbaca."""
    if not IS_WINDOWS or not hwnd:
        return ""
    pid = wt.DWORD()
    _GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return _app_exe(pid.value) if pid.value else ""


def root_owner(hwnd: int) -> int:
    """Jendela pemilik teratas (GA_ROOTOWNER): jendela tersembunyi aplikasi Electron dll."""
    if not IS_WINDOWS or not hwnd:
        return hwnd
    return int(_GetAncestor(hwnd, 3) or hwnd)


def is_elevated(hwnd: int) -> bool | None:
    """True kalau jendela milik proses administrator (dan Olympus tidak), None kalau tidak
    bisa dibaca (token proses administrator biasanya tertutup bagi proses biasa)."""
    if not IS_WINDOWS:
        return False
    pid = wt.DWORD()
    _GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    h = _OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not h:
        return None
    try:
        theirs = _token_elevated(h)
    finally:
        _CloseHandle(h)
    mine = _token_elevated(_GetCurrentProcess())
    if mine:
        return False                 # Olympus sendiri administrator: tidak terhalang
    return theirs


def launch(path: str):
    if IS_WINDOWS:
        os.startfile(path)  # noqa: S606 (path dari pin pengguna sendiri)


def press(*vks: int):
    """Tekan kombinasi tombol, mis. press(VK_LWIN, KEY_A) = Win+A."""
    if not IS_WINDOWS:
        return
    for vk in vks:
        _keybd_event(vk, 0, 0, 0)
    for vk in reversed(vks):
        _keybd_event(vk, 0, 2, 0)


def register_hotkey(hwnd: int, ident: int, mods: int, vk: int) -> bool:
    return bool(IS_WINDOWS and _RegisterHotKey(hwnd, ident, mods | MOD_NOREPEAT, vk))


def unregister_hotkey(hwnd: int, ident: int):
    if IS_WINDOWS:
        _UnregisterHotKey(hwnd, ident)


# ---------------------------------------------------------------- taskbar asli
def native_taskbars() -> list[int]:
    """Handle taskbar Explorer: utama + monitor lain."""
    if not IS_WINDOWS:
        return []
    out = []
    h = _FindWindowW("Shell_TrayWnd", None)
    if h:
        out.append(int(h))
    child = None
    while True:
        child = _FindWindowExW(None, child, "Shell_SecondaryTrayWnd", None)
        if not child:
            break
        out.append(int(child))
    return out


def set_native_taskbar_visible(visible: bool, primary_only: bool = True):
    if not IS_WINDOWS:
        return
    bars = native_taskbars()
    for h in bars[:1] if primary_only else bars:
        _ShowWindow(h, SW_SHOW if visible else SW_HIDE)


def native_taskbar_visible(primary_only: bool = True) -> bool:
    """True kalau salah satu taskbar asli (utama saja, atau semua) sedang terlihat."""
    bars = native_taskbars()
    bars = bars[:1] if primary_only else bars
    return any(_IsWindowVisible(h) for h in bars)


def get_autohide() -> bool:
    if not IS_WINDOWS:
        return False
    return bool(appbar_message(ABM_GETSTATE, _abd()) & ABS_AUTOHIDE)


def set_autohide(on: bool):
    """Ubah pengaturan "sembunyikan taskbar otomatis" milik pengguna. Selalu dipulihkan
    oleh shell/taskbar.py, peluncur, boot, dan installer (lihat state/taskbar.json)."""
    if not IS_WINDOWS:
        return
    bars = native_taskbars()
    d = _abd(bars[0] if bars else None)
    d.lParam = ABS_AUTOHIDE if on else 0
    appbar_message(ABM_SETSTATE, d)


def set_window_pos(hwnd: int, rect: tuple[int, int, int, int]):
    if IS_WINDOWS:
        l, t, r, b = rect
        _SetWindowPos(hwnd, None, l, t, r - l, b - t, 0x0010 | 0x0004)  # NOACTIVATE | NOZORDER


# ---------------------------------------------------------------- daya & tray
# Jendela milik shell yang boleh "ditempati" kursor selama tombol ^ aktif: taskbar asli,
# panel ikon tersembunyi (Windows 10 dan 11), dan menu klik kanan ikon tray.
SHELL_CLASSES = frozenset({
    "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "NotifyIconOverflowWindow",
    "TopLevelWindowForOverflowXamlIsland", "Xaml_WindowedPopupClass", "#32768",
})


def is_shell_class(name: str) -> bool:
    return name in SHELL_CLASSES


def class_name(hwnd: int) -> str:
    if not IS_WINDOWS or not hwnd:
        return ""
    buf = ctypes.create_unicode_buffer(256)
    _GetClassNameW(hwnd, buf, 256)
    return buf.value


def cursor_over_shell() -> bool:
    """True kalau kursor ada di atas taskbar asli atau panel ikon tersembunyinya."""
    if not IS_WINDOWS:
        return False
    pt = wt.POINT()
    if not _GetCursorPos(ctypes.byref(pt)):
        return False
    h = _WindowFromPoint(pt)
    root = _GetAncestor(h, 2) if h else None   # GA_ROOT
    return is_shell_class(class_name(root or h))


def visible_thickness(win: tuple[int, int, int, int], mon: tuple[int, int, int, int]) -> int:
    """Tebal bagian jendela (l, t, r, b) yang ada di dalam monitor. Taskbar autohide yang
    sedang menciut hanya menyisakan ~2 px di tepi layar."""
    l, t = max(win[0], mon[0]), max(win[1], mon[1])
    r, b = min(win[2], mon[2]), min(win[3], mon[3])
    if r <= l or b <= t:
        return 0
    return min(r - l, b - t)


def native_taskbar_revealed(min_px: int = 12) -> bool:
    """True kalau taskbar asli monitor utama benar-benar terlihat (bukan menciut autohide)."""
    if not IS_WINDOWS:
        return True
    bars = native_taskbars()
    if not bars or not _IsWindowVisible(bars[0]):
        return False
    rc = wt.RECT()
    _GetWindowRect(bars[0], ctypes.byref(rc))
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(MONITORINFO)
    _GetMonitorInfoW(_MonitorFromWindow(bars[0], 2), ctypes.byref(info))   # MONITOR_DEFAULTTONEAREST
    m = info.rcMonitor
    return visible_thickness((rc.left, rc.top, rc.right, rc.bottom),
                             (m.left, m.top, m.right, m.bottom)) >= min_px


OVERFLOW_CLASSES = ("TopLevelWindowForOverflowXamlIsland", "NotifyIconOverflowWindow")


def overflow_window() -> int:
    """Panel "ikon tersembunyi" milik Explorer (Windows 11, lalu Windows 10), kalau terbuka."""
    if not IS_WINDOWS:
        return 0
    for cls in OVERFLOW_CLASSES:
        h = _FindWindowW(cls, None)
        if h and _IsWindowVisible(h):
            return int(h)
    return 0


def window_rect(hwnd: int) -> tuple[int, int, int, int]:
    if not IS_WINDOWS or not hwnd:
        return (0, 0, 0, 0)
    rc = wt.RECT()
    _GetWindowRect(hwnd, ctypes.byref(rc))
    return (rc.left, rc.top, rc.right, rc.bottom)


def visible_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    """Kotak jendela yang terlihat (tanpa bingkai tak terlihat Windows 10/11), piksel fisik."""
    if not IS_WINDOWS or not hwnd:
        return None
    DWMWA_EXTENDED_FRAME_BOUNDS = 9
    rc = wt.RECT()
    if _DwmGetWindowAttribute(hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(rc),
                              ctypes.sizeof(rc)) != 0:
        return None
    return (rc.left, rc.top, rc.right, rc.bottom)


def monitor_rect(hwnd: int) -> tuple[int, int, int, int]:
    """Area kerja monitor tempat jendela berada (piksel fisik)."""
    if not IS_WINDOWS or not hwnd:
        return (0, 0, 0, 0)
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(MONITORINFO)
    _GetMonitorInfoW(_MonitorFromWindow(hwnd, 2), ctypes.byref(info))
    m = info.rcMonitor
    return (m.left, m.top, m.right, m.bottom)


def move_windows(moves: list[tuple[int, int, int, int, int]]):
    """Pindah + ubah ukuran banyak jendela sekaligus (satu langkah, tanpa fokus/urutan).

    moves: (hwnd, x, y, lebar, tinggi) dalam piksel fisik."""
    if not IS_WINDOWS or not moves:
        return
    flags = 0x0010 | 0x0004 | 0x0200          # NOACTIVATE | NOZORDER | NOOWNERZORDER
    h = _BeginDeferWindowPos(len(moves))
    for hwnd, x, y, w, ht in moves:
        if h:
            h = _DeferWindowPos(h, hwnd, None, x, y, max(1, w), max(1, ht), flags)
        else:
            _SetWindowPos(hwnd, None, x, y, max(1, w), max(1, ht), flags)
    if h:
        _EndDeferWindowPos(h)


def dwm_flush():
    """Tunggu komposisi DWM berikutnya (±16 ms di 60 Hz): animasi pas dengan refresh layar."""
    if IS_WINDOWS:
        _DwmFlush()


def window_pid(hwnd: int) -> int:
    if not IS_WINDOWS or not hwnd:
        return 0
    pid = wt.DWORD()
    _GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def restored_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    """Kotak jendela sebelum diminimalkan (piksel fisik layar).

    Saat event minimalkan sampai, jendelanya biasanya sudah di -32000, jadi dipakai posisi
    normal dari GetWindowPlacement; jendela yang tadinya maksimal = area kerja monitornya."""
    if not IS_WINDOWS or not hwnd:
        return None
    wp = WINDOWPLACEMENT()
    wp.length = ctypes.sizeof(WINDOWPLACEMENT)
    if not _GetWindowPlacement(hwnd, ctypes.byref(wp)):
        return None
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(MONITORINFO)
    _GetMonitorInfoW(_MonitorFromWindow(hwnd, 2), ctypes.byref(info))
    work, mon = info.rcWork, info.rcMonitor
    WPF_RESTORETOMAXIMIZED, SW_SHOWMAXIMIZED = 0x2, 3
    if wp.flags & WPF_RESTORETOMAXIMIZED or wp.showCmd == SW_SHOWMAXIMIZED:
        return (work.left, work.top, work.right, work.bottom)
    r = wp.rcNormalPosition                  # koordinat area kerja: geser ke koordinat layar
    dx, dy = work.left - mon.left, work.top - mon.top
    return (r.left + dx, r.top + dy, r.right + dx, r.bottom + dy)


# Callback hook tidak pernah dibebaskan (event yang sudah antre bisa datang sesudah unhook).
_HOOK_KEEPALIVE: list = []


def hook_minimize_start(callback):
    """callback(hwnd) saat jendela tingkat atas mulai diminimalkan (thread GUI). Handle/0."""
    if not IS_WINDOWS:
        return 0
    EVENT_SYSTEM_MINIMIZESTART, OBJID_WINDOW = 0x0016, 0

    def on_event(_hook, _event, hwnd, id_object, id_child, _thread, _time):
        if hwnd and id_object == OBJID_WINDOW and id_child == 0:
            callback(int(hwnd))
    proc = WINEVENTPROC(on_event)
    _HOOK_KEEPALIVE.append(proc)
    flags = 0x0000 | 0x0002                  # OUTOFCONTEXT | SKIPOWNPROCESS
    return _SetWinEventHook(EVENT_SYSTEM_MINIMIZESTART, EVENT_SYSTEM_MINIMIZESTART, None, proc,
                            0, 0, flags) or 0


def unhook_win_event(handle):
    if IS_WINDOWS and handle:
        _UnhookWinEvent(handle)


def move_window(hwnd: int, x: int, y: int):
    """Pindahkan tanpa mengubah ukuran, urutan, atau fokus."""
    if IS_WINDOWS and hwnd:
        _SetWindowPos(hwnd, None, x, y, 0, 0, 0x0001 | 0x0004 | 0x0010)  # NOSIZE|NOZORDER|NOACTIVATE


def place_above(anchor_x: int, anchor_top: int, size: tuple[int, int],
                mon: tuple[int, int, int, int], gap: int = 8) -> tuple[int, int]:
    """Posisi kiri-atas supaya kotak berukuran `size` berada di atas titik jangkar, di
    tengah secara horizontal, dan tetap di dalam monitor."""
    w, h = size
    x = max(mon[0] + gap, min(anchor_x - w // 2, mon[2] - w - gap))
    y = max(mon[1] + gap, anchor_top - h - gap)
    return x, y


def is_window(hwnd: int) -> bool:
    return bool(IS_WINDOWS and hwnd and _IsWindow(hwnd))


def shell_has_focus() -> bool:
    """True kalau fokus keyboard ada di taskbar asli atau panel ikon tersembunyinya."""
    if not IS_WINDOWS:
        return False
    h = foreground()
    return bool(h) and is_shell_class(class_name(_GetAncestor(h, 2) or h))


def dismiss_shell_focus():
    """Esc: tutup panel ikon tersembunyi. Hanya dikirim kalau fokus memang di shell,
    supaya Esc tidak pernah sampai ke aplikasi pengguna."""
    if shell_has_focus():
        press(0x1B)


def desktop_window() -> int:
    """Jendela desktop (ikon desktop). Tujuan fokus kalau tidak ada jendela sebelumnya."""
    return int(_FindWindowW("Progman", None) or 0) if IS_WINDOWS else 0


def bring_to_top(hwnd: int):
    """Naikkan jendela topmost kita di atas taskbar asli (keduanya topmost)."""
    if IS_WINDOWS and hwnd:
        _SetWindowPos(hwnd, wt.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)  # TOPMOST; NOSIZE|NOMOVE|NOACTIVATE


def tray_has_overflow() -> bool:
    """False kalau pengguna memilih "selalu tampilkan semua ikon" (tidak ada tombol
    ikon tersembunyi; Enter setelah Win+B akan membuka ikon tray pertama)."""
    if not IS_WINDOWS:
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer") as k:
            return winreg.QueryValueEx(k, "EnableAutoTray")[0] != 0
    except OSError:
        return True   # nilai tidak ada = bawaan Windows (ikon disembunyikan)


def focus_tray():
    """Win+B: fokus ke area tray taskbar asli (yang pertama: tombol ikon tersembunyi).
    Taskbar yang autohide ikut naik karena mendapat fokus, tanpa mengubah ruang layar."""
    press(VK_LWIN, 0x42)


def open_overflow_if_safe() -> bool:
    """Tekan Enter hanya kalau fokus benar di taskbar asli dan ada tombol ikon tersembunyi.
    Kalau tidak, Enter bisa membuka aplikasi lain (ikon tray pertama atau jendela aktif)."""
    if not IS_WINDOWS:
        return False
    if class_name(foreground()) != "Shell_TrayWnd" or not tray_has_overflow():
        return False
    press(0x0D)
    return True


def lock_workstation():
    if IS_WINDOWS:
        ctypes.windll.user32.LockWorkStation()


EWX_LOGOFF, EWX_SHUTDOWN, EWX_REBOOT, EWX_POWEROFF = 0x0, 0x1, 0x2, 0x8
SHTDN_REASON_PLANNED_OTHER = 0x80000000   # SHTDN_REASON_FLAG_PLANNED | MAJOR_OTHER


def _exit_windows(flags: int) -> str | None:
    """ExitWindowsEx setelah mengaktifkan hak SeShutdownPrivilege milik pengguna sendiri.
    Kembali: None kalau berhasil, atau pesan galat."""
    from ctypes import wintypes as wt

    class LUID(ctypes.Structure):
        _fields_ = [("LowPart", wt.DWORD), ("HighPart", wt.LONG)]

    class TOKEN_PRIVILEGES(ctypes.Structure):
        _fields_ = [("PrivilegeCount", wt.DWORD), ("Luid", LUID), ("Attributes", wt.DWORD)]

    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    u32 = ctypes.WinDLL("user32", use_last_error=True)
    proto = lambda dll, name, res, *args: ctypes.WINFUNCTYPE(res, *args, use_last_error=True)((name, dll))
    get_proc = proto(k32, "GetCurrentProcess", wt.HANDLE)
    open_tok = proto(advapi, "OpenProcessToken", wt.BOOL, wt.HANDLE, wt.DWORD, ctypes.POINTER(wt.HANDLE))
    lookup = proto(advapi, "LookupPrivilegeValueW", wt.BOOL, wt.LPCWSTR, wt.LPCWSTR, ctypes.POINTER(LUID))
    adjust = proto(advapi, "AdjustTokenPrivileges", wt.BOOL, wt.HANDLE, wt.BOOL,
                   ctypes.POINTER(TOKEN_PRIVILEGES), wt.DWORD, ctypes.c_void_p, ctypes.c_void_p)
    close = proto(k32, "CloseHandle", wt.BOOL, wt.HANDLE)
    exit_ex = proto(u32, "ExitWindowsEx", wt.BOOL, wt.UINT, wt.DWORD)
    if flags != EWX_LOGOFF:
        tok = wt.HANDLE()
        if not open_tok(get_proc(), 0x0020 | 0x0008, ctypes.byref(tok)):   # ADJUST_PRIVILEGES|QUERY
            return f"OpenProcessToken gagal ({ctypes.get_last_error()})"
        try:
            tp = TOKEN_PRIVILEGES(1, LUID(), 0x2)                          # SE_PRIVILEGE_ENABLED
            if not lookup(None, "SeShutdownPrivilege", ctypes.byref(tp.Luid)):
                return f"LookupPrivilegeValue gagal ({ctypes.get_last_error()})"
            adjust(tok, False, ctypes.byref(tp), 0, None, None)
            if ctypes.get_last_error() not in (0,):
                return f"hak mematikan tidak diberikan ({ctypes.get_last_error()})"
        finally:
            close(tok)
    if not exit_ex(flags, SHTDN_REASON_PLANNED_OTHER):
        return f"ExitWindowsEx gagal ({ctypes.get_last_error()})"
    return None


def sign_out() -> str | None:
    return power("signout")


def power(action: str) -> str | None:
    """action: "signout", "restart", atau "shutdown". Kembali: None kalau Windows menerima
    perintahnya, atau pesan galat (supaya tombol Daya tidak pernah gagal diam-diam).

    Mulai ulang/matikan memakai shutdown.exe (path lengkap, hak pengguna biasa); kalau
    ditolak, dicoba lagi lewat ExitWindowsEx."""
    if not IS_WINDOWS:
        return "hanya tersedia di Windows"
    if action == "signout":
        return _exit_windows(EWX_LOGOFF)
    import os
    import subprocess
    flag = {"restart": "/r", "shutdown": "/s"}[action]
    exe = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "shutdown.exe")
    first = None
    try:
        r = subprocess.run([exe, flag, "/t", "0"], creationflags=0x08000000,
                           capture_output=True, text=True, timeout=15)
        if r.returncode == 0:
            return None
        first = f"shutdown.exe {r.returncode}: {(r.stderr or r.stdout).strip()}"
    except (OSError, subprocess.SubprocessError) as e:
        first = f"shutdown.exe: {e}"
    flags = (EWX_REBOOT if action == "restart" else EWX_SHUTDOWN | EWX_POWEROFF)
    second = _exit_windows(flags)
    return None if second is None else f"{first}; {second}"


# Animasi minimalkan/maksimalkan bawaan Windows ("Animate windows when minimizing and
# maximizing"). Saat Olympus menggambar animasinya sendiri, animasi bawaan ini ikut berjalan
# ke ikon Olympus (jawaban GETMINRECT) dan terlihat dobel, jadi dimatikan selama itu.
# Diubah TANPA SPIF_UPDATEINIFILE: hanya untuk sesi ini, registri (pilihan pengguna) tidak
# disentuh, jadi kalau Olympus mati mendadak, Windows kembali normal saat masuk akun berikutnya.
SPI_GETANIMATION, SPI_SETANIMATION = 0x0048, 0x0049
if IS_WINDOWS:
    class ANIMATIONINFO(ctypes.Structure):
        _fields_ = [("cbSize", wt.UINT), ("iMinAnimate", ctypes.c_int)]


def min_animate() -> bool | None:
    """Animasi bawaan sedang menyala (sesi ini)? None = tidak bisa dibaca."""
    if not IS_WINDOWS:
        return None
    info = ANIMATIONINFO(ctypes.sizeof(ANIMATIONINFO), 0)
    if not ctypes.windll.user32.SystemParametersInfoW(SPI_GETANIMATION, info.cbSize,
                                                      ctypes.byref(info), 0):
        return None
    return bool(info.iMinAnimate)


def set_min_animate(on: bool) -> bool:
    if not IS_WINDOWS:
        return False
    info = ANIMATIONINFO(ctypes.sizeof(ANIMATIONINFO), 1 if on else 0)
    return bool(ctypes.windll.user32.SystemParametersInfoW(SPI_SETANIMATION, info.cbSize,
                                                           ctypes.byref(info), 0))


def min_animate_saved() -> bool:
    """Pilihan pengguna yang tersimpan (registri). Tidak ada = menyala (bawaan Windows)."""
    if not IS_WINDOWS:
        return True
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Control Panel\Desktop\WindowMetrics") as k:
            return str(winreg.QueryValueEx(k, "MinAnimate")[0]).strip() != "0"
    except OSError:
        return True
