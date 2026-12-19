"""Aturan ctypes: fungsi Windows yang mengembalikan handle/pointer wajib punya restype.

Tanpa restype, ctypes menganggap hasilnya int 32-bit dan memotong handle 64-bit
(pratinjau.48: GetModuleHandleW tanpa restype -> "access violation" di crash.log).
Pakai WINFUNCTYPE/prototipe, atau set `.restype` di file yang sama sebelum dipanggil.
"""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HANDLE_FUNCS = {
    "GetModuleHandleW", "GetModuleHandleA", "LoadLibraryW", "LoadLibraryExW", "GetProcAddress",
    "FindWindowW", "FindWindowExW", "GetForegroundWindow", "GetDesktopWindow", "GetShellWindow",
    "GetWindow", "GetParent", "GetAncestor", "WindowFromPoint", "GetLastActivePopup",
    "MonitorFromWindow", "MonitorFromPoint", "MonitorFromRect", "GetDC", "GetWindowDC",
    "CreateWindowExW", "OpenProcess", "GetCurrentProcess", "SetWindowsHookExW",
    "CreateToolhelp32Snapshot", "CreateEventW", "CreateMutexW", "OpenMutexW",
    "GetWindowLongPtrW", "SetWindowLongPtrW", "SendMessageW", "SendMessageTimeoutW",
    "DefWindowProcW", "CallWindowProcW", "CallNextHookEx", "CopyIcon", "LoadImageW",
    "ExtractIconW", "SHAppBarMessage", "GlobalLock", "GlobalAlloc", "LocalFree",
    "CreateCompatibleDC", "SelectObject", "CreateDIBSection", "GetStockObject", "GetClipboardData",
}


def files():
    for base in ("app", "launcher", "scripts", "packaging"):
        yield from (ROOT / base).rglob("*.py")
    yield ROOT / "boot" / "boot.pyw"


def test_handle_returning_calls_have_restype():
    problems = []
    for path in files():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        typed = {node.targets[0].value.attr for node in ast.walk(tree)
                 if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Attribute)
                 and node.targets[0].attr == "restype"
                 and isinstance(node.targets[0].value, ast.Attribute)}
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr in HANDLE_FUNCS and node.func.attr not in typed):
                problems.append(f"{path.relative_to(ROOT)}:{node.lineno} {node.func.attr}")
    assert not problems, "panggilan tanpa restype:\n" + "\n".join(problems)
