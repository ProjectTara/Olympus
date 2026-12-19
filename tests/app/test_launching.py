"""Pin aplikasi Store tetap terbuka setelah aplikasinya update (folder WindowsApps berganti)."""
import pytest

from olympus.shell import launching
from olympus.shell.model import WinInfo, app_key, package_family

OLD = r"C:\Program Files\WindowsApps\Claude_19.28495.1.0_x64__pzs8sxrjxfjjc\app\claude.exe"
NEW = r"C:\Program Files\WindowsApps\Claude_19.30001.2.0_x64__pzs8sxrjxfjjc\app\claude.exe"
IDS = ["Microsoft.WindowsCalculator_8wekyb3d8bbwe!App", "Claude_pzs8sxrjxfjjc!Claude",
       "Contoso.Suite_abc!Editor", "Contoso.Suite_abc!Viewer"]


def test_package_family_and_key_survive_updates():
    assert package_family(OLD) == "Claude_pzs8sxrjxfjjc"
    assert package_family(r"C:\Program Files\Claude\claude.exe") is None
    assert package_family(r"C:\x\WindowsApps\rusak\a.exe") is None
    assert app_key(OLD) == app_key(NEW) == app_key(r"shell:AppsFolder\Claude_pzs8sxrjxfjjc!Claude")
    assert app_key(r"C:\Windows\Explorer.EXE") == r"c:\windows\explorer.exe"


def test_resolve_store_exe_to_appsfolder():
    ids = lambda: IDS  # noqa: E731
    assert launching.resolve(OLD, ids) == r"shell:AppsFolder\Claude_pzs8sxrjxfjjc!Claude"
    viewer = r"C:\Program Files\WindowsApps\Contoso.Suite_2.0.0.0_x64__abc\Viewer.exe"
    assert launching.resolve(viewer, ids) == r"shell:AppsFolder\Contoso.Suite_abc!Viewer"
    assert launching.resolve(r"C:\Windows\notepad.exe", ids) == r"C:\Windows\notepad.exe"
    gone = r"C:\Program Files\WindowsApps\Gone_1.0.0.0_x64__zzz\gone.exe"
    with pytest.raises(launching.LaunchError, match="tidak ditemukan"):
        launching.resolve(gone, ids)


def test_open_app_and_failure_text():
    opened = []
    used = launching.open_app(OLD, opened.append, lambda: IDS)
    assert opened == [used] == [r"shell:AppsFolder\Claude_pzs8sxrjxfjjc!Claude"]
    msg = launching.failure_text("Claude", FileNotFoundError(3, "x"))
    assert msg.startswith("Claude tidak bisa dibuka:") and "Lepas sematan" in msg
    assert "akses ditolak" in launching.failure_text("X", PermissionError(5, "y"))


def test_running_store_app_matches_its_pin_after_update():
    from olympus.shell.model import Pin, build_entries
    pins = [Pin(r"shell:AppsFolder\Claude_pzs8sxrjxfjjc!Claude", "", "Claude")]
    entries = build_entries(pins, [WinInfo(1, "Claude", NEW)])
    assert len(entries) == 1 and entries[0].pin is not None and len(entries[0].windows) == 1


@pytest.mark.skipif(__import__("sys").platform != "win32", reason="Windows")
def test_real_start_apps_resolve():
    ids = launching.store_app_ids()
    if not ids:
        pytest.skip("tidak ada aplikasi Store di mesin ini")
    fam, app = ids[0].split("!", 1)
    name, pub = fam.rsplit("_", 1)
    fake = rf"C:\Program Files\WindowsApps\{name}_1.0.0.0_x64__{pub}\{app}.exe"
    assert launching.resolve(fake).lower().startswith(f"shell:appsfolder\\{fam.lower()}!")


def test_store_exe_icon_comes_from_appsfolder():
    from olympus.shell.iconloader import store_icon_source
    ids = lambda: IDS  # noqa: E731
    assert store_icon_source(NEW, ids) == r"shell:AppsFolder\Claude_pzs8sxrjxfjjc!Claude"
    assert store_icon_source(r"C:\Windows\notepad.exe", ids) == r"C:\Windows\notepad.exe"
    gone = r"C:\Program Files\WindowsApps\Gone_1.0.0.0_x64__zzz\gone.exe"
    assert store_icon_source(gone, ids) == gone            # tidak ketemu: tetap coba path aslinya


@pytest.mark.skipif(__import__("sys").platform != "win32", reason="Windows")
def test_real_appsfolder_icon(qapp_shell=None):
    from PySide6.QtWidgets import QApplication
    from olympus.shell import shellicon
    QApplication.instance() or QApplication([])
    ids = launching.store_app_ids()
    if not ids:
        pytest.skip("tidak ada aplikasi Store di mesin ini")
    img = shellicon.icon_image("shell:AppsFolder\\" + ids[0], 96)
    assert img is not None and not img.isNull()
