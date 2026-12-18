"""Pesan sesi Windows: hanya WM_ENDSESSION (TRUE) memicu beres-beres, sekali."""
import ctypes

from olympus.session import MSG, WM_ENDSESSION, WM_QUERYENDSESSION, SessionEndFilter, classify


def test_classify():
    assert classify(WM_QUERYENDSESSION, 0) == "akan"
    assert classify(WM_ENDSESSION, 1) == "berakhir"
    assert classify(WM_ENDSESSION, 0) == "batal"
    assert classify(0x0010, 0) is None


def test_native_filter_reads_msg_and_runs_once(tmp_path):
    calls = []
    f = SessionEndFilter(lambda: calls.append(1), tmp_path)
    for msg, wp in ((WM_QUERYENDSESSION, 0), (WM_ENDSESSION, 0), (0x0201, 0),
                    (WM_QUERYENDSESSION, 0), (WM_ENDSESSION, 1), (WM_ENDSESSION, 1)):
        m = MSG(None, msg, wp, 0, 0, 0, 0)
        assert f.nativeEventFilter(b"windows_generic_MSG", ctypes.addressof(m)) == (False, 0)
    assert calls == [1] and (tmp_path / "session-end").exists()


def test_failure_in_cleanup_is_logged_not_raised(tmp_path, caplog):
    def boom():
        raise RuntimeError("x")
    f = SessionEndFilter(boom, tmp_path)
    f.handle(WM_ENDSESSION, 1)
    assert "beres-beres saat sesi berakhir gagal" in caplog.text


def test_qt_closing_after_question_counts_as_session_end(tmp_path):
    from PySide6.QtCore import QByteArray
    f = SessionEndFilter(lambda: None, tmp_path)
    f.app_closing()                                     # keluar biasa: bukan akhir sesi
    assert not (tmp_path / "session-end").exists()
    m = MSG(None, WM_QUERYENDSESSION, 0, 0, 0, 0, 0)    # tipe event dari Qt: QByteArray
    f.nativeEventFilter(QByteArray(b"windows_generic_MSG"), ctypes.addressof(m))
    f.app_closing()                                     # Qt menutup aplikasi (WM_ENDSESSION)
    assert f.ended and (tmp_path / "session-end").exists()


@__import__("pytest").mark.skipif(__import__("sys").platform != "win32", reason="Windows")
def test_session_window_handles_endsession_before_replying(tmp_path):
    from olympus.session import SessionWindow
    calls = []
    f = SessionEndFilter(lambda: calls.append("beres"), tmp_path)
    w = SessionWindow(f)
    assert w.hwnd
    k32 = ctypes.WinDLL("kernel32")
    k32.GetModuleHandleW.restype = ctypes.c_void_p
    assert w._hinst == k32.GetModuleHandleW(None) and w._hinst > 0xFFFFFFFF   # handle 64-bit utuh
    user32 = ctypes.windll.user32
    user32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
    user32.SendMessageW.restype = ctypes.c_ssize_t
    assert user32.SendMessageW(w.hwnd, WM_QUERYENDSESSION, 0, 0) == 1     # boleh mati
    assert calls == []
    user32.SendMessageW(w.hwnd, WM_ENDSESSION, 1, 0)
    assert calls == ["beres"] and (tmp_path / "session-end").exists()   # selesai sebelum dijawab
    w.close()
