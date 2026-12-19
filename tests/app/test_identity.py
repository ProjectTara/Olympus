"""Identitas Windows: notifikasi atas nama "Olympus", bukan "Python"."""
from __future__ import annotations

import sys

import pytest

from olympus import identity


@pytest.fixture
def qapp():
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_aumid_and_values(tmp_path):
    assert identity.AUMID == "ProjectTara.Olympus"
    assert identity.REG_KEY == r"Software\Classes\AppUserModelId\ProjectTara.Olympus"
    icon = tmp_path / "x.png"
    assert identity.wanted_values(icon) == {"DisplayName": "Olympus", "IconUri": str(icon)}


def test_write_icon_png(tmp_path, qapp):
    path = tmp_path / "state" / identity.ICON_NAME
    assert identity.write_icon(path, size=64)
    assert path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert not path.with_suffix(".tmp.png").exists()
    from PySide6.QtGui import QImage
    img = QImage(str(path))
    assert img.width() == 64 and img.hasAlphaChannel()


def test_non_windows_does_nothing(tmp_path):
    if sys.platform == "win32":
        pytest.skip("khusus non-Windows")
    assert identity.set_process_id() is False
    assert identity.register(tmp_path) is False
    assert not (tmp_path / identity.ICON_NAME).exists()


@pytest.mark.skipif(sys.platform != "win32", reason="registry Windows")
def test_register_windows(tmp_path, qapp, monkeypatch):
    import winreg
    key = r"Software\Classes\AppUserModelId\ProjectTara.Olympus.Tes"
    monkeypatch.setattr(identity, "REG_KEY", key)
    try:
        assert identity.register(tmp_path)
        icon = tmp_path / identity.ICON_NAME
        assert icon.exists()
        assert identity._read_values() == identity.wanted_values(icon)
        assert identity.register(tmp_path)            # sudah sama: tidak ditulis ulang
    finally:
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
        except OSError:
            pass


@pytest.mark.skipif(sys.platform != "win32", reason="AppUserModelID Windows")
def test_set_process_id_windows():
    import ctypes
    assert identity.set_process_id()
    out = ctypes.c_wchar_p()
    fn = ctypes.windll.shell32.GetCurrentProcessExplicitAppUserModelID
    fn.restype = ctypes.c_long
    assert fn(ctypes.byref(out)) == 0
    assert out.value == identity.AUMID
    ctypes.windll.ole32.CoTaskMemFree(out)
