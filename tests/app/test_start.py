"""Tes Menu Mulai Olympus: daftar aplikasi, pencarian, sinkron pin, dan panel."""
from __future__ import annotations

import json
import os

import pytest

from olympus.shell import apps
from olympus.shell.model import Pin
from olympus.shell.pins import PinStore


def _apps(*names):
    return [apps.AppItem(n, f"C:/{n}.lnk") for n in names]


def test_search_ranking():
    items = _apps("Notepad", "Microsoft Teams", "Steam", "Team Viewer", "Paint", "Kalkulator")
    assert [a.name for a in apps.search(items, "tea")] == ["Team Viewer", "Microsoft Teams", "Steam"]
    assert [a.name for a in apps.search(items, "  ")] == [a.name for a in items]
    assert apps.search(items, "zzz") == []


def test_scan_shortcuts_skips_uninstallers(tmp_path):
    (tmp_path / "Steam").mkdir()
    (tmp_path / "Steam" / "Steam.lnk").write_text("")
    (tmp_path / "Steam" / "Uninstall Steam.lnk").write_text("")
    (tmp_path / "Notepad++.lnk").write_text("")
    (tmp_path / "catatan.txt").write_text("")
    names = sorted(a.name for a in apps.scan_shortcuts([tmp_path, tmp_path / "tidak-ada"]))
    assert names == ["Notepad++", "Steam"]


def test_parse_start_apps():
    text = json.dumps([
        {"Name": "Kalkulator", "AppID": "Microsoft.WindowsCalculator_8wekyb3d8bbwe!App"},
        {"Name": "Steam", "AppID": "C:\\Program Files (x86)\\Steam\\steam.exe"},
        {"Name": "Hapus instalasi X", "AppID": "X!App"}])
    items = apps.parse_start_apps(text)
    assert [(a.name, a.launch) for a in items] == [
        ("Kalkulator", "shell:AppsFolder\\Microsoft.WindowsCalculator_8wekyb3d8bbwe!App")]
    assert apps.parse_start_apps('{"Name": "Foto", "AppID": "Microsoft.Windows.Photos!App"}')[0].name == "Foto"
    assert apps.parse_start_apps("bukan json") == []


def test_merge_dedupes_by_name():
    merged = apps.merge(_apps("Steam", "Paint"), [apps.AppItem("steam", "shell:AppsFolder\\x!y")])
    assert [a.launch for a in merged] == ["C:/Paint.lnk", "C:/Steam.lnk"]


def test_pin_sync_adds_new_windows_pins_but_respects_unpinned(tmp_path):
    folder = tmp_path / "TaskBar"
    folder.mkdir()
    (folder / "Brave.lnk").write_text("")
    store = PinStore(tmp_path / "pins.json", resolve_lnk=lambda p: "").load(import_from=folder)
    assert [p.name for p in store.pins] == ["Brave"]
    (folder / "Steam.lnk").write_text("")
    os.utime(folder, (1, 1))                           # pastikan mtime folder berubah
    assert store.sync_windows_pins(folder) == 1
    assert [p.name for p in store.pins] == ["Brave", "Steam"]
    store.unpin(store.pins[1].key)
    (folder / "Telegram.lnk").write_text("")
    os.utime(folder, (2, 2))
    store.sync_windows_pins(folder)
    assert [p.name for p in store.pins] == ["Brave", "Telegram"]   # Steam tidak kembali
    assert PinStore(tmp_path / "pins.json").load(import_from=folder).unpinned


@pytest.fixture(scope="module")
def qapp_start():
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.mark.gui
def test_start_panel_search_and_launch(qapp_start, tmp_path):
    from PySide6.QtCore import QPoint
    from olympus.shell.startmenu import AppCatalog, StartPanel
    (tmp_path / "Steam.lnk").write_text("")
    (tmp_path / "Notepad.lnk").write_text("")
    catalog = AppCatalog(shortcut_dirs=[tmp_path],
                         store_loader=lambda: [apps.AppItem("Kalkulator", "shell:AppsFolder\\c!App")])
    import time
    for _ in range(50):
        qapp_start.processEvents()
        if len(catalog.items) == 3:
            break
        time.sleep(0.02)
    launched = []
    panel = StartPanel(catalog, api=None, launcher=launched.append)
    panel.open_at(QPoint(100, 900), qapp_start.primaryScreen())
    assert panel.list.count() == 3
    panel.search.setText("ste")
    assert panel.list.count() == 1 and "1 hasil" in panel.count.text()
    panel.launch_selected()
    assert [a.name for a in launched] == ["Steam"] and not panel.isVisible()
    geo = qapp_start.primaryScreen().availableGeometry()
    panel.open_at(QPoint(geo.right(), geo.bottom()), qapp_start.primaryScreen())
    assert panel.geometry().right() <= geo.right() and panel.geometry().bottom() <= geo.bottom()
    assert panel.geometry().left() >= geo.left() and panel.geometry().top() >= geo.top()
    assert [a.text() for a in panel.power_menu.actions()] == ["Keluar akun", "Mulai ulang", "Matikan"]
    panel.hide()
    panel.deleteLater()
