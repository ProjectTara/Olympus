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
