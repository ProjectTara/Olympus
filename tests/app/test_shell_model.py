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


# ------------------------------------------------------------ proses pembantu (Steam)
STEAM = "C:\\Program Files (x86)\\Steam\\steam.exe"
HELPER = "C:\\Program Files (x86)\\Steam\\bin\\cef\\cef.win7x64\\steamwebhelper.exe"
GAME = "C:\\Program Files (x86)\\Steam\\steamapps\\common\\Game\\game.exe"


def test_owner_exe_rules():
    from olympus.shell.model import is_helper, owner_exe
    assert is_helper(HELPER) and not is_helper(STEAM) and not is_helper("")
    assert owner_exe(HELPER, STEAM) == STEAM                    # induk di folder atasnya
    assert owner_exe("D:\\Steam\\steamwebhelper.exe", "D:\\Steam\\steam.exe") == "D:\\Steam\\steam.exe"
    assert owner_exe(GAME, STEAM) == GAME                       # game bukan pembantu
    assert owner_exe(HELPER, "C:\\Other\\launcher.exe") == HELPER  # induk di folder lain
    assert owner_exe(HELPER, EXPLORER) == HELPER                 # dijalankan Explorer
    assert owner_exe("C:\\Windows\\System32\\xhelper.exe", EXPLORER) == "C:\\Windows\\System32\\xhelper.exe"
    assert owner_exe("D:\\helper.exe", "D:\\app.exe") == "D:\\helper.exe"   # akar drive
    assert owner_exe(HELPER, "") == HELPER
    assert owner_exe(HELPER, HELPER) == HELPER


def test_steam_windows_one_entry_named_from_start_menu():
    from olympus.shell.model import app_key, owner_exe
    # list_windows memberi exe induk untuk jendela pembantu
    wins = [W(1, "Steam", owner_exe(HELPER, STEAM)), W(2, "Steam", STEAM)]
    names = {app_key(STEAM): "Steam"}
    entries = build_entries([], wins, names)
    assert len(entries) == 1 and entries[0].name == "Steam" and len(entries[0].windows) == 2
    # tanpa nama Menu Mulai: nama file exe
    assert build_entries([], wins)[0].name == "steam"
    # pin tanpa nama memakai nama Menu Mulai
    assert build_entries([Pin(STEAM)], [], names)[0].name == "Steam"


def test_pin_on_helper_moves_to_owner(tmp_path):
    from olympus.shell.model import app_key
    store = PinStore(tmp_path / "pins.json")
    store.pins = [Pin(HELPER, name="steamwebhelper"), Pin(CHROME, name="Chrome")]
    owners = {HELPER.lower(): STEAM}
    assert store.retarget_helpers(owners, {app_key(STEAM): "Steam"})
    assert [(p.path, p.name) for p in store.pins] == [(STEAM, "Steam"), (CHROME, "Chrome")]
    assert not store.retarget_helpers(owners)                     # sudah dipindah
    again = PinStore(tmp_path / "pins.json").load(import_from=tmp_path / "kosong")
    assert again.pins[0].key == app_key(STEAM)
    # induk sudah disematkan: tidak ada pin ganda; nama buatan pengguna dipertahankan
    store.pins = [Pin(STEAM, name="Steam"), Pin(HELPER, name="Game saya")]
    assert store.retarget_helpers(owners)
    assert [(p.path, p.name) for p in store.pins] == [(STEAM, "Steam")]
    store.pins = [Pin(HELPER, name="Game saya")]
    store.retarget_helpers(owners)
    assert store.pins[0].name == "Game saya"


def test_start_menu_names(tmp_path):
    from pathlib import Path
    from olympus.shell import appnames
    from olympus.shell.model import app_key
    d = tmp_path / "Programs"
    (d / "Steam").mkdir(parents=True)
    targets = {"Steam.lnk": STEAM, "Steam - lama.lnk": STEAM, "Chrome.lnk": CHROME,
               "Uninstall Steam.lnk": STEAM, "Situs.lnk": "https://x"}
    for n in targets:
        (d / "Steam" / n).write_text("")
    got = appnames.scan([d, tmp_path / "tidak-ada"], resolve=lambda p: targets[Path(p).name])
    assert got == {app_key(STEAM): "Steam", app_key(CHROME): "Chrome"}


def test_app_exe_walks_up_helper_chain(monkeypatch):
    from olympus.shell import winapi
    exes = {10: STEAM, 11: HELPER, 12: HELPER, 20: GAME, 30: HELPER}
    parents = {11: 10, 12: 11, 20: 10, 30: 0}
    monkeypatch.setattr(winapi, "_exe_of", lambda pid: exes.get(pid, ""))
    monkeypatch.setattr(winapi, "_parent_pid", lambda pid: parents.get(pid, 0))
    monkeypatch.setattr(winapi, "_owner_cache", {})
    monkeypatch.setattr(winapi, "helper_owners", {})
    assert winapi._app_exe(12) == STEAM          # pembantu dari pembantu: naik ke steam.exe
    assert winapi._app_exe(11) == STEAM
    assert winapi._app_exe(20) == GAME           # game tetap sendiri
    assert winapi._app_exe(30) == HELPER         # induk tidak diketahui
    assert winapi.helper_owners == {HELPER.lower(): STEAM}


def test_owner_by_folder_for_closed_app():
    from olympus.shell.model import owner_by_folder
    cands = [CHROME, STEAM, GAME, EXPLORER, "C:\\Program Files (x86)\\Steam\\bin\\otherhelper.exe"]
    assert owner_by_folder(HELPER, cands) == STEAM
    # induk paling dekat menang
    near = "C:\\Program Files (x86)\\Steam\\bin\\steamtool.exe"
    assert owner_by_folder(HELPER, cands + [near]) == near
    assert owner_by_folder(HELPER, [CHROME, EXPLORER]) == ""
    assert owner_by_folder(STEAM, cands) == ""                   # bukan pembantu


def test_start_menu_paths(tmp_path):
    from olympus.shell import appnames
    from olympus.shell.model import app_key
    d = tmp_path / "P"
    d.mkdir()
    (d / "Steam.lnk").write_text("")
    paths = {}
    appnames.scan([d], resolve=lambda p: STEAM, paths=paths)
    assert paths == {app_key(STEAM): STEAM}


def test_stable_order_ignores_z_order():
    """Fokus pindah = urutan tumpukan Windows berubah; ikon tidak disematkan tidak melompat."""
    from olympus.shell.model import Pin, StableOrder, WinInfo, build_entries
    pins = [Pin("C:\\B\\brave.exe", "", "Brave")]
    order = StableOrder()
    a = WinInfo(1, "Bandicam", "C:\\Bc\\bdcam.exe")
    b = WinInfo(2, "PowerShell", "C:\\W\\powershell.exe")
    b2 = WinInfo(3, "PowerShell 2", "C:\\W\\powershell.exe")
    keys = lambda es: [e.name for e in es]
    first = order.apply(build_entries(pins, [a, b, b2]))
    names = keys(first)
    assert names[0] == "Brave" and len(names) == 3 and [e.key for e in first[1:]] == [
        first[1].key, first[2].key]
    assert first[1].windows[0].hwnd == 1
    again = order.apply(build_entries(pins, [b2, b, a]))      # PowerShell diaktifkan
    assert keys(again) == names
    assert [w.hwnd for w in again[2].windows] == [2, 3]         # jendela juga tetap urut
    gone = order.apply(build_entries(pins, [b]))                # Bandicam ditutup
    back = order.apply(build_entries(pins, [a, b]))             # dibuka lagi: ke belakang
    assert keys(gone)[1:] == [names[2]] and keys(back)[1:] == [names[2], names[1]]
