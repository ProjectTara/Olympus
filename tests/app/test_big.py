"""Tes notch besar, Live Activity, timer di notch, Clip, dan strip "Pesan ruang" (Qt offscreen)."""
from __future__ import annotations

import os

import pytest

pytestmark = pytest.mark.gui


def _flush_deletes(app):
    """Hapus objek Qt yang dijadwalkan deleteLater sebelum tes berikutnya.
    Tanpa ini objek tersisa dihancurkan setelah QApplication saat interpreter keluar
    (segfault)."""
    from PySide6.QtCore import QCoreApplication, QEvent
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()


@pytest.fixture(scope="module")
def qapp():
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def mgr(qapp, tmp_path):
    from olympus.config import Config
    from olympus.media.backend import FakeBackend
    from olympus.notch.manager import NotchManager
    from olympus_launcher.state import Layout
    config = Config(tmp_path / "settings.json").load()
    fake = FakeBackend()
    m = NotchManager(fake, config, Layout(tmp_path).ensure(), system_monitor=False)
    m.start()
    yield m, fake, config, qapp
    m.shutdown()
    _flush_deletes(qapp)


def _finish(anim, app):
    if anim.state() == anim.State.Running:
        anim.setCurrentTime(anim.duration())
    app.processEvents()


def _win(m):
    return next(iter(m.windows.values()))


def test_open_and_close_big_notch(mgr):
    from olympus.notch.geometry import BIG
    m, fake, config, app = mgr
    w = _win(m)
    m.open_big(w, "rak")
    _finish(m.big._anim, app)
    assert m.big.isVisible() and not w.isVisible()
    assert (m.big.width(), m.big.height()) == BIG
    assert m.big.current_tab == "rak"
    big = m.big
    assert big.content.isVisible() and not big._fade.isEnabled()   # terbuka: tanpa efek pudar
    big._apply_progress(0.7)                       # jendela masih kecil: isi belum tampil
    assert not big.content.isVisible()
    big._apply_progress(0.95)                      # hampir penuh: isi memudar masuk
    assert big.content.isVisible() and big._fade.isEnabled() and 0 < big._fade.opacity() < 1
    big._apply_progress(1.0)
    m.big.close_big()
    _finish(m.big._anim, app)
    assert not m.big.isVisible() and w.isVisible()


def test_click_on_notch_opens_big(mgr):
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    m, fake, config, app = mgr
    w = _win(m)
    pos = QPointF(20, 10)
    for kind, handler in ((QMouseEvent.Type.MouseButtonPress, w.mousePressEvent),
                          (QMouseEvent.Type.MouseButtonRelease, w.mouseReleaseEvent)):
        handler(QMouseEvent(kind, pos, pos, Qt.LeftButton, Qt.LeftButton, Qt.NoModifier))
    assert m.big is not None and m.big.isVisible()


def test_default_tab_is_music_when_playing(mgr):
    from olympus.media.model import MediaState
    m, fake, config, app = mgr
    fake.push(MediaState("Lagu", playing=True))
    app.processEvents()
    m.open_big(_win(m))
    assert m.big.current_tab == "musik"
    assert m.big.music.state.title == "Lagu"


def test_shelf_page_lists_files(mgr, tmp_path):
    m, fake, config, app = mgr
    f = tmp_path / "laporan.pdf"
    f.write_text("x")
    m.open_big(_win(m), "rak")
    m.shelf.add([f, tmp_path / "hilang.txt"])
    page = m.big.shelf_page
    assert page.list.count() == 2
    assert page.list.item(1).text() == "hilang.txt\n(hilang)"
    assert (tmp_path / "config" / "rak.json").exists()


def test_timer_shows_in_compact_notch(mgr):
    m, fake, config, app = mgr
    m.open_big(_win(m), "timer")
    m.big.timer_page._preset(5)
    assert m.timer.running
    assert m.timer.display() in ("5:00", "4:59")
    w = _win(m)
    assert w.timer is m.timer and not w.grab().isNull()


def test_timer_finish_pushes_activity(mgr):
    m, fake, config, app = mgr
    m.timer.set_duration(1)
    m.timer.start()
    m.timer._started -= 5            # lompat ke masa depan
    m._on_timer_tick()
    assert m._current is not None and m._current.text == "Timer selesai"


def test_live_activity_widens_and_queues(mgr):
    from olympus.live.detector import Activity
    from olympus.notch.geometry import LIVE
    m, fake, config, app = mgr
    w = _win(m)
    m.push_activity(Activity("daya", "bolt", "Mengisi daya", "78%"))
    m.push_activity(Activity("internet", "wifi_off", "Internet terputus", "", "#ff6b6b"))
    _finish(w._anim_live, app)
    assert (w.width(), w.height()) == LIVE and w.activity.text == "Mengisi daya"
    m._next_activity()
    assert w.activity.text == "Internet terputus"
    m._next_activity()
    _finish(w._anim_live, app)
    assert w.activity is None and w.live == 0


def test_live_activity_can_be_disabled(mgr):
    from olympus.live.detector import Activity
    m, fake, config, app = mgr
    config["live_activity"] = False
    m.push_activity(Activity("daya", "bolt", "Mengisi daya"))
    assert m._current is None


def test_clipboard_history_skips_secrets(mgr):
    from PySide6.QtCore import QMimeData
    from PySide6.QtGui import QGuiApplication
    m, fake, config, app = mgr
    cb = QGuiApplication.clipboard()
    cb.setText("teks biasa")
    app.processEvents()
    m._on_clipboard()
    assert m.clip.items and m.clip.items[0].text == "teks biasa"
    secret = QMimeData()
    secret.setText("kata-sandi")
    secret.setData('application/x-qt-windows-mime;value="ExcludeClipboardContentFromMonitorProcessing"', b"")
    # Diberikan langsung (bukan lewat setMimeData): clipboard mengambil alih kepemilikan
    # objek dan PySide akan menghapusnya dua kali saat interpreter keluar.
    m._on_clipboard(secret)
    assert all(i.text != "kata-sandi" for i in m.clip.items)


def test_system_page_copies_value(qapp):
    from olympus.notch.big import SystemPage
    copied = []
    page = SystemPage(copied.append, snapshot=lambda: [("Hostname", "PC-ITS-0421"), ("Alamat IP", "10.20.4.57")])
    page._show(page.snapshot())
    assert page.cards[0].text() == "Hostname\nPC-ITS-0421"
    assert page.cards[0].minimumHeight() >= 2 * 12
    page.cards[1].click()
    page._copy_all()
    assert copied == ["10.20.4.57", "Hostname: PC-ITS-0421\nAlamat IP: 10.20.4.57"]


def test_reserve_space_mode_creates_strip(mgr):
    from olympus.notch.strip import STRIP_H
    m, fake, config, app = mgr
    config["perilaku_notch"] = "pesan_ruang"
    m.apply_config()
    assert len(m.strips) == 1
    strip = next(iter(m.strips.values()))
    geo = strip.screen_.geometry()
    assert (strip.x(), strip.y(), strip.width(), strip.height()) == (geo.x(), geo.y(), geo.width(), STRIP_H)
    assert _win(m).settings.behavior == "pesan_ruang"
    from olympus.notch import avoid
    _win(m).set_mode(avoid.YIELD)
    assert _win(m).mode == avoid.NORMAL           # tidak mengalah: ruangnya sudah dipesan
    config["perilaku_notch"] = "mengalah"
    m.apply_config()
    assert m.strips == {}


def test_watchdog_removes_leftover_appbars(tmp_path):
    from olympus_launcher.watchdog import remove_appbars
    (tmp_path / "appbars.json").write_text('{"hwnd": [123]}')
    remove_appbars(tmp_path)
    assert not (tmp_path / "appbars.json").exists()
    assert remove_appbars(tmp_path) == 0
