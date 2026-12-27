"""Tes Menu Mulai Olympus: daftar aplikasi, pencarian, sinkron pin, dan panel."""
from __future__ import annotations

import json
import os
import sys

import pytest

from olympus import background
from olympus.shell import apps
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


def test_pin_sync_follows_windows_unpin(tmp_path):
    folder = tmp_path / "TaskBar"
    folder.mkdir()
    for n in ("Brave", "Steam"):
        (folder / f"{n}.lnk").write_text("")
    store = PinStore(tmp_path / "pins.json").load(import_from=folder)
    store.pin("C:\\Tools\\putty.exe", "PuTTY")          # pin dari Olympus sendiri
    (folder / "Steam.lnk").unlink()                    # dilepas di taskbar Windows
    os.utime(folder, (5, 5))
    assert store.sync_windows_pins(folder) == 1
    assert [p.name for p in store.pins] == ["Brave", "PuTTY"]
    # dilepas di Olympus, lalu dilepas juga di Windows, lalu disematkan lagi di Windows
    store.unpin(store.pins[0].key)
    (folder / "Brave.lnk").unlink()
    os.utime(folder, (6, 6))
    store.sync_windows_pins(folder)
    (folder / "Brave.lnk").write_text("")
    os.utime(folder, (7, 7))
    store.sync_windows_pins(folder)
    assert [p.name for p in store.pins] == ["PuTTY", "Brave"]   # keputusan baru: ikut masuk


def test_pin_migration_from_old_format(tmp_path):
    folder = tmp_path / "TaskBar"
    folder.mkdir()
    for n in ("Brave", "Telegram"):
        (folder / f"{n}.lnk").write_text("")
        os.utime(folder / f"{n}.lnk", (100, 100))
    # v0.5.0: Telegram diimpor lalu dilepas pengguna; formatnya belum punya "dilepas"
    path = tmp_path / "pins.json"
    path.write_text(json.dumps({"pins": [{"path": str(folder / "Brave.lnk"), "target": "",
                                          "name": "Brave"}]}))
    os.utime(path, (200, 200))
    (folder / "Steam.lnk").write_text("")              # disematkan setelah itu (mtime sekarang)
    store = PinStore(path).load(import_from=folder)
    store.sync_windows_pins(folder)
    assert [p.name for p in store.pins] == ["Brave", "Steam"]   # Telegram tidak kembali
    saved = json.loads(path.read_text())
    assert any(k.endswith("telegram.lnk") for k in saved["dilepas"])


def test_win_tap_detector():
    from olympus.shell.winkey import VK_LWIN, VK_RWIN, WinTapDetector
    d = WinTapDetector()
    assert d.feed(VK_LWIN, True) is False
    assert d.feed(VK_LWIN, True) is False             # tahan: auto-repeat
    assert d.feed(VK_LWIN, False) is True             # ketukan tunggal
    d.feed(VK_LWIN, True)
    d.feed(0x45, True)                                # Win+E
    d.feed(0x45, False)
    assert d.feed(VK_LWIN, False) is False
    d.feed(VK_RWIN, True)
    assert d.feed(0xE8, True, injected=True) is False  # tombol semu kita sendiri diabaikan
    assert d.feed(VK_RWIN, False) is True
    assert d.feed(VK_LWIN, False) is False            # lepas tanpa tekan (mis. setelah hook dipasang)


def test_shell_class_names():
    from olympus.shell.winapi import is_shell_class
    assert is_shell_class("Shell_TrayWnd") and is_shell_class("TopLevelWindowForOverflowXamlIsland")
    assert not is_shell_class("Chrome_WidgetWin_1") and not is_shell_class("Progman")


@pytest.mark.gui
def test_dialog_buttons_are_indonesian(qapp_start):
    from olympus.ui.dialogs import build_question
    box, yes, no = build_question(None, "Matikan komputer sekarang?", yes="Ya, matikan")
    labels = [b.text() for b in box.buttons()]
    assert sorted(labels) == ["Batal", "Ya, matikan"]
    assert box.defaultButton() is no and box.escapeButton() is no
    box.deleteLater()


def test_no_untranslated_message_boxes():
    """Tombol standar QMessageBox ("Yes"/"No"/"OK") tidak diterjemahkan: wajib lewat ui/dialogs."""
    from pathlib import Path
    root = Path(__file__).resolve().parents[2] / "app" / "olympus"
    bad = [str(p.relative_to(root)) for p in root.rglob("*.py")
           if p.name != "dialogs.py" and "QMessageBox" in p.read_text(encoding="utf-8")]
    assert bad == []


def test_visible_thickness():
    from olympus.shell.winapi import visible_thickness
    mon = (0, 0, 1920, 1080)
    assert visible_thickness((0, 1032, 1920, 1080), mon) == 48     # taskbar bawah terlihat
    assert visible_thickness((0, 1078, 1920, 1126), mon) == 2      # autohide menciut
    assert visible_thickness((0, 1080, 1920, 1128), mon) == 0
    assert visible_thickness((1920, 1032, 3840, 1080), mon) == 0   # monitor lain


@pytest.mark.gui
def test_bitmap_bytes_to_image(qapp_start):
    from olympus.shell.shellicon import hbitmap_bytes_to_image, shell_image
    from PySide6.QtGui import QImage
    img = hbitmap_bytes_to_image(bytes([10, 20, 30, 255]) * 4, 2, 2)
    assert img.format() == QImage.Format_ARGB32_Premultiplied and img.pixelColor(0, 0).red() == 30
    opaque = hbitmap_bytes_to_image(bytes([10, 20, 30, 0]) * 4, 2, 2)   # tanpa alfa
    assert opaque.format() == QImage.Format_RGB32 and opaque.pixelColor(1, 1).alpha() == 255
    if sys.platform == "win32":                                          # ikon shell asli
        real = shell_image(os.path.join(os.environ["WINDIR"], "explorer.exe"), 48)
        assert real is not None and real.width() >= 16
    else:
        assert shell_image("shell:AppsFolder\\x!App") is None


@pytest.mark.gui
def test_start_panel_icons_load_in_background(qapp_start, tmp_path):
    import threading
    import time
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QColor, QImage
    from olympus.shell.iconloader import IconLoader
    from olympus.shell.startmenu import AppCatalog, StartPanel
    for i in range(30):
        (tmp_path / f"Aplikasi {i:02}.lnk").write_text("")
    gate = threading.Event()
    gui = threading.current_thread()
    seen_threads = set()

    def slow_load(src):                      # meniru shell Windows yang lambat
        seen_threads.add(threading.current_thread() is gui)
        gate.wait(5)
        img = QImage(8, 8, QImage.Format_ARGB32)
        img.fill(QColor("#ff8800"))
        return None if src.endswith("29.lnk") else img

    loader = IconLoader(load=slow_load)
    catalog = AppCatalog(shortcut_dirs=[tmp_path], store_loader=lambda: [])
    panel = StartPanel(catalog, api=None, launcher=lambda a: None, loader=loader)
    t0 = time.monotonic()
    panel.open_at(QPoint(100, 900), qapp_start.primaryScreen())
    assert time.monotonic() - t0 < 1.0                     # panel tidak menunggu ikon
    assert panel.list.count() == 30 and len(panel._pending) == 30
    gate.set()
    deadline = time.monotonic() + 5
    while panel._pending and time.monotonic() < deadline:
        qapp_start.processEvents()
        time.sleep(0.01)
    assert not panel._pending and seen_threads == {False}  # semua dimuat di luar thread GUI
    assert len(panel._icons) == 30
    assert all(not panel.list.item(i).icon().isNull() for i in range(30))
    panel.search.setText("aplikasi 0")                      # sudah di cache: tanpa antrean
    assert panel.list.count() == 10 and not panel._pending
    panel.hide()
    panel.deleteLater()


def test_place_above_stays_on_monitor():
    from olympus.shell.winapi import place_above
    mon = (0, 0, 1920, 1080)
    assert place_above(1000, 1010, (214, 130), mon) == (893, 872)
    assert place_above(1910, 1010, (214, 130), mon) == (1920 - 214 - 8, 872)   # tepi kanan
    assert place_above(5, 100, (214, 130), mon) == (8, 8)                      # tepi kiri/atas
    assert place_above(2500, 1010, (214, 130), (1920, 0, 3840, 1080)) == (2393, 872)


@pytest.mark.gui
def test_icon_alpha_and_dark_plate(qapp_start):
    from PySide6.QtGui import QColor, QImage
    from olympus.shell.shellicon import hbitmap_bytes_to_image, is_dark_glyph, with_plate
    # alfa lurus: kanal warna > alfa -> bukan premultiplied (dulu jadi bintik-bintik terang)
    straight = hbitmap_bytes_to_image(bytes([250, 250, 250, 40]) * 4, 2, 2)
    assert straight.format() == QImage.Format_ARGB32
    pre = hbitmap_bytes_to_image(bytes([30, 30, 30, 40]) * 4, 2, 2)
    assert pre.format() == QImage.Format_ARGB32_Premultiplied
    glyph = QImage(48, 48, QImage.Format_ARGB32)
    glyph.fill(QColor(0, 0, 0, 0))
    for x in range(14, 34):
        for y in range(14, 34):
            glyph.setPixelColor(x, y, QColor(10, 10, 10, 255))   # logo hitam di latar transparan
    assert is_dark_glyph(glyph)
    plated = with_plate(glyph)
    assert plated.pixelColor(3, 24).lightness() > 200 and plated.pixelColor(24, 24).lightness() < 40
    colorful = QImage(48, 48, QImage.Format_ARGB32)
    colorful.fill(QColor(240, 90, 40, 255))
    assert not is_dark_glyph(colorful)


def test_windows_tools_grouped(tmp_path):
    (tmp_path / "Administrative Tools").mkdir()
    (tmp_path / "Administrative Tools" / "Event Viewer.lnk").write_text("")
    (tmp_path / "Administrative Tools" / "Component Services.lnk").write_text("")
    (tmp_path / "Brave.lnk").write_text("")
    names = sorted(a.name for a in apps.scan_shortcuts([tmp_path]))
    assert names == ["Alat Windows", "Brave"]


@pytest.mark.gui
def test_power_inline_confirmation(qapp_start, tmp_path):
    from PySide6.QtCore import QPoint
    from olympus.shell.startmenu import AppCatalog, StartPanel

    class Api:
        def __init__(self):
            self.calls, self.answer = [], None

        def power(self, action):
            self.calls.append(action)
            return self.answer

        def sign_out(self):
            self.calls.append("signout")
            return self.answer

    api = Api()
    panel = StartPanel(AppCatalog(shortcut_dirs=[tmp_path], store_loader=lambda: []), api=api,
                       launcher=lambda a: None)
    panel.open_at(QPoint(100, 900), qapp_start.primaryScreen())
    panel.power_menu.actions()[2].trigger()                     # Daya > Matikan
    assert panel.confirm_bar.isVisible() and panel.confirm_yes.text() == "Ya, matikan"
    assert api.calls == []                                     # belum ada yang dijalankan
    panel.cancel_confirm()
    assert not panel.confirm_bar.isVisible() and panel.isVisible()
    api.answer = "shutdown.exe 5: Akses ditolak"                # Windows menolak: tampilkan
    panel.power_menu.actions()[2].trigger()
    panel.confirm_yes.click()
    assert "Mengirim" in panel.confirm_text.text()               # tidak menunggu di thread GUI
    assert background.wait()
    assert api.calls == ["shutdown"] and panel.isVisible()
    assert "Akses ditolak" in panel.confirm_text.text() and panel.confirm_no.text() == "Tutup"
    api.answer = None
    panel.power_menu.actions()[0].trigger()                     # Keluar akun
    panel.confirm_yes.click()
    assert background.wait()
    assert api.calls == ["shutdown", "signout"] and not panel.isVisible()
    panel.deleteLater()


@pytest.mark.gui
def test_enter_on_empty_search_opens_nothing(qapp_start, tmp_path):
    from PySide6.QtCore import QPoint
    from olympus.shell.startmenu import AppCatalog, StartPanel
    (tmp_path / "Brave.lnk").write_text("")
    launched = []
    panel = StartPanel(AppCatalog(shortcut_dirs=[tmp_path], store_loader=lambda: []), api=None,
                       launcher=launched.append)
    panel.open_at(QPoint(100, 900), qapp_start.primaryScreen())
    assert panel.list.currentRow() == -1
    panel.launch_selected()
    assert launched == [] and panel.isVisible()
    panel.search.setText("bra")
    assert panel.list.currentRow() == 0
    panel.launch_selected()
    assert [a.name for a in launched] == ["Brave"]
    panel.deleteLater()


@pytest.mark.gui
def test_logo_is_vector_at_every_size(qapp_start):
    from olympus.ui.logo import SIZES, app_icon
    icon = app_icon()
    got = {s.width() for s in icon.availableSizes()}
    assert set(SIZES) <= got


@pytest.mark.gui
def test_write_ico_has_all_sizes(qapp_start, tmp_path):
    import struct
    from olympus.ui.logo import write_ico
    p = tmp_path / "olympus.ico"
    write_ico(p)
    data = p.read_bytes()
    reserved, kind, count = struct.unpack("<HHH", data[:6])
    assert (reserved, kind, count) == (0, 1, 8)
    dims = [data[6 + 16 * i] or 256 for i in range(count)]
    assert dims == [16, 20, 24, 32, 40, 48, 64, 256]
    first_offset = struct.unpack("<I", data[6 + 12:6 + 16])[0]
    assert data[first_offset:first_offset + 8] == b"\x89PNG\r\n\x1a\n"


def test_keyboard_arrows_then_enter_launches(qapp_start, tmp_path):
    from PySide6.QtCore import QEvent, QPoint, Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtWidgets import QApplication
    from olympus.shell.startmenu import AppCatalog, StartPanel
    for n in ("Brave", "Chrome", "Discord"):
        (tmp_path / f"{n}.lnk").write_text("")
    launched = []
    panel = StartPanel(AppCatalog(shortcut_dirs=[tmp_path], store_loader=lambda: []), api=None,
                       launcher=launched.append)
    panel.open_at(QPoint(100, 900), qapp_start.primaryScreen())

    def key(target, k, text=""):
        QApplication.sendEvent(target, QKeyEvent(QEvent.KeyPress, k, Qt.NoModifier, text))
    key(panel, Qt.Key_Right)                                # panah: sorotan masuk daftar
    key(panel.list, Qt.Key_Right)
    assert panel.list.currentItem() is not None
    chosen = panel.list.currentItem().text()
    key(panel.list, Qt.Key_Return)                          # Enter di daftar: buka yang disorot
    assert [a.name for a in launched] == [chosen]
    panel.open_at(QPoint(100, 900), qapp_start.primaryScreen())
    key(panel, Qt.Key_Down)
    key(panel.list, Qt.Key_D, "d")                          # mengetik di daftar: ke kotak cari
    assert panel.search.text() == "d"
    panel.deleteLater()


def test_start_home_pinned_recent_and_jump(qapp_start, tmp_path):
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QListView
    from olympus.shell.model import Pin
    from olympus.shell.pins import PinStore
    from olympus.shell.startmenu import AppCatalog, StartPanel, initial, match_span
    d = tmp_path / "menu"
    d.mkdir()
    for n in ("Brave", "Chrome", "Discord", "Telegram", "7-Zip"):
        (d / f"{n}.lnk").write_text("")
    cat = AppCatalog(shortcut_dirs=[d], store_loader=lambda: [])
    import time
    for _ in range(50):
        qapp_start.processEvents()
        if len(cat.items) == 5:
            break
        time.sleep(0.02)
    pins = PinStore(tmp_path / "pins.json").load(import_from=tmp_path / "x")
    pins.pins = [Pin(str(d / "Telegram.lnk"), name="Telegram"), Pin("C:\\Apps\\notes.exe", name="Catatan")]
    launched = []
    recent_file = tmp_path / "state" / "terakhir.json"
    panel = StartPanel(cat, api=None, launcher=launched.append, pins=pins, recent_path=recent_file)
    panel.open_at(QPoint(100, 900), qapp_start.primaryScreen())
    assert [panel.pinned_list.item(i).text() for i in range(panel.pinned_list.count())] == ["Telegram", "Catatan"]
    assert panel.recent_list.isHidden()                  # belum ada riwayat
    letters = [panel.az.itemAt(i).widget().text() for i in range(panel.az.count() - 1)]
    assert letters == ["B", "C", "D", "T", "#"]
    panel.jump_to("D")
    assert panel.list.currentItem().text() == "Discord"
    panel.launch_item(panel.list.currentItem())
    assert [a.name for a in launched] == ["Discord"]
    panel2 = StartPanel(cat, api=None, launcher=launched.append, pins=pins, recent_path=recent_file)
    panel2.open_at(QPoint(100, 900), qapp_start.primaryScreen())
    assert panel2.recent_list.count() == 1 and panel2.recent_list.item(0).text() == "Discord"
    panel2.search.setText("leg")                         # cari: baris dengan sorotan cocokan
    assert panel2.home.isHidden() and panel2.list.viewMode() == QListView.ListMode
    panel2.grab()
    panel2.search.clear()
    assert panel2.list.viewMode() == QListView.IconMode and not panel2.home.isHidden()
    assert match_span("Telegram", "leg") == (2, 3) and match_span("Telegram", "") == (-1, 0)
    assert initial("7-Zip") == "#" and initial("brave") == "B"
    # aplikasi dihapus: hilang dari Terakhir dibuka; gagal dibuka: tidak dicatat
    from olympus.shell.apps import AppItem
    panel2.recent.add(AppItem("Sudah dihapus", str(d / "Hilang.lnk")))
    assert [i.name for i in panel2.recent_items()] == ["Discord"]

    def broken(_item):
        raise OSError("tidak bisa dibuka")
    panel2.launcher = broken
    panel2.search.setText("brave")
    panel2.launch_item(panel2.list.item(0))
    assert "Brave" not in [i.name for i in panel2.recent.items]
    panel.deleteLater()
    panel2.deleteLater()


def test_icon_cache_is_bounded(monkeypatch):
    pytest.importorskip("PySide6")
    from olympus.shell import iconloader
    monkeypatch.setattr(iconloader, "CACHE_MAX", 3)
    loader = iconloader.IconLoader(load=lambda src: None)
    for i in range(5):
        loader._cache[f"a{i}"] = None
    loader.get("a2")                                       # baru dipakai: tidak dibuang dulu
    loader._q.put("b")
    import threading
    done = threading.Event()
    loader.ready.connect(lambda s: done.set())
    loader._queued.add("b")
    t = threading.Thread(target=loader._run, daemon=True)
    t.start()
    done.wait(3)
    assert len(loader._cache) == 3 and "a2" in loader._cache and "b" in loader._cache
