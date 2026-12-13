"""Tes logika murni taskbar pengganti."""
from __future__ import annotations

from olympus.shell.model import (AppEntry, Pin, WinInfo, build_entries, click_action,
                                 display_name, shows_in_taskbar)
from olympus.shell.pins import PinStore

CHROME = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe"
EXPLORER = "C:\\Windows\\explorer.exe"
TEAMS = "C:\\Users\\u\\AppData\\Local\\Microsoft\\Teams\\ms-teams.exe"


def W(hwnd, title="Judul", exe=CHROME, **kw):
    return WinInfo(hwnd, title, exe, **kw)


def test_taskbar_rules():
    assert shows_in_taskbar(W(1))
    assert not shows_in_taskbar(W(1, visible=False))
    assert not shows_in_taskbar(W(1, cloaked=True))
    assert not shows_in_taskbar(W(1, title="  "))
    assert not shows_in_taskbar(W(1, tool_window=True))
    assert not shows_in_taskbar(W(1, has_owner=True))
    assert shows_in_taskbar(W(1, has_owner=True, app_window=True))
    assert not shows_in_taskbar(W(1, exe="C:\\Windows\\SystemApps\\x\\TextInputHost.exe"))


def test_entries_pins_first_then_running_grouped():
    pins = [Pin("C:\\pins\\Explorer.lnk", EXPLORER, "File Explorer"), Pin(CHROME)]
    wins = [W(10, "Tiket", TEAMS), W(11, "Portal", CHROME), W(12, "Wiki", CHROME.upper()),
            W(13, "tool", CHROME, tool_window=True)]
    entries = build_entries(pins, wins)
    assert [e.name for e in entries] == ["File Explorer", "chrome", "ms-teams"]
    assert [w.hwnd for w in entries[1].windows] == [11, 12]   # huruf besar/kecil path disamakan
    assert not entries[0].running and entries[2].pin is None


def test_window_without_exe_is_own_group():
    entries = build_entries([], [W(5, "Admin tool", ""), W(6, "Lain", "")])
    assert [e.key for e in entries] == ["hwnd:5", "hwnd:6"]
    assert entries[0].name == "Admin tool"


def test_click_actions():
    e = AppEntry("k", "x")
    assert click_action(e, 0) == ("launch", None)
    e.windows = [W(7)]
    assert click_action(e, 0) == ("activate", 7)
    assert click_action(e, 7) == ("minimize", 7)
    e.windows = [W(7, minimized=True)]
    assert click_action(e, 7) == ("activate", 7)
    e.windows = [W(7), W(8)]
    assert click_action(e, 7) == ("choose", None)


def test_display_name():
    assert display_name(CHROME) == "chrome"
    assert display_name("C:/x/Notepad++.EXE") == "Notepad++"


def test_pin_store_imports_once_then_persists(tmp_path):
    folder = tmp_path / "TaskBar"
    folder.mkdir()
    (folder / "File Explorer.lnk").write_text("")
    (folder / "Google Chrome.lnk").write_text("")
    targets = {"File Explorer.lnk": EXPLORER, "Google Chrome.lnk": CHROME}
    store = PinStore(tmp_path / "pins.json", resolve_lnk=lambda p: targets[p.split("\\")[-1].split("/")[-1]])
    store.load(import_from=folder)
    assert [p.name for p in store.pins] == ["File Explorer", "Google Chrome"]
    assert store.is_pinned(CHROME.lower())
    store.pin(TEAMS, "Teams")
    store.pin(TEAMS)                         # tidak dobel
    store.move(TEAMS.lower(), 0)
    store.unpin(EXPLORER.lower())
    again = PinStore(tmp_path / "pins.json").load(import_from=folder)  # tidak impor ulang
    assert [p.name for p in again.pins] == ["Teams", "Google Chrome"]


def test_pin_store_without_windows_folder(tmp_path):
    store = PinStore(tmp_path / "pins.json").load(import_from=tmp_path / "tidak-ada")
    assert store.pins == [] and (tmp_path / "pins.json").exists()
