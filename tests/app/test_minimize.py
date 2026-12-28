"""Animasi minimalkan (Scale / Genie): geometri dan pengaturan."""
from __future__ import annotations

import pytest

from olympus.shell.minimize import GENIE_STRIPS, genie_strips, scale_rects

SRC = (1366, 80, 1882, 992)      # jendela Telegram dari rekaman pengguna
DST = (884, 1028, 920, 1064)     # ikonnya di taskbar Olympus


def test_scale_starts_at_window_and_ends_at_icon():
    assert scale_rects(SRC, DST, 0.0) == SRC
    l, t, r, b = scale_rects(SRC, DST, 1.0)
    assert abs((l + r) / 2 - 902) <= 1 and abs((t + b) / 2 - 1046) <= 1
    assert b - t == pytest.approx(36, abs=1)                     # setinggi ikon
    w0, h0 = SRC[2] - SRC[0], SRC[3] - SRC[1]
    l, t, r, b = scale_rects(SRC, DST, 0.5)                      # rasio jendela tetap
    assert (r - l) / (b - t) == pytest.approx(w0 / h0, rel=0.02)


def test_genie_funnel_into_icon():
    start = genie_strips(SRC, DST, 0.0)
    assert len(start) == GENIE_STRIPS and all(s is not None for s in start)
    assert start[0][0][0] == SRC[0] and start[-1][0][2] == SRC[2]   # utuh di awal
    mid = [s for s in genie_strips(SRC, DST, 0.4) if s]
    top, bottom = mid[0][0], mid[-1][0]
    assert (bottom[2] - bottom[0]) < (top[2] - top[0])            # bawah menyempit ke ikon
    for a, b in zip(mid, mid[1:]):                                # tanpa celah antar pita
        assert b[0][1] <= a[0][3]
    end = [s for s in genie_strips(SRC, DST, 1.0) if s]
    assert all(s[0][3] - s[0][1] <= 2 for s in end)               # semua sudah masuk ikon
    assert all(s[1][0] < s[1][1] for s in mid)


@pytest.fixture(scope="module")
def qapp_min():
    import os
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_capture_black_frame_trimmed(qapp_min):
    """Bingkai tak terlihat Windows 11 tergambar hitam: dibuang dari gambar dan kotak asal."""
    from PySide6.QtGui import QColor, QImage, QPixmap
    from olympus.shell.minimize import black_margins, tidy_capture
    img = QImage(200, 120, QImage.Format_RGB32)
    img.fill(QColor(0, 0, 0))
    for x in range(7, 193):
        for y in range(0, 113):
            img.setPixelColor(x, y, QColor(40, 60, 90))
    assert black_margins(img) == (7, 0, 7, 7)
    pix, src = tidy_capture(QPixmap.fromImage(img), (100, 50, 300, 170))
    assert (pix.width(), pix.height()) == (186, 113) and src == (107, 50, 293, 163)


def test_overlay_draws_scale_and_genie(qapp_min):
    from PySide6.QtGui import QColor, QPixmap
    from olympus.shell.minimize import _Overlay
    ov = _Overlay()
    ov.resize(800, 600)
    pix = QPixmap(300, 400)
    pix.fill(QColor("#3070c0"))
    for effect in ("scale", "genie"):
        ov.pix, ov.origin, ov.scale = pix, (0, 0), 1.0
        ov.job = {"src": (400, 50, 700, 450), "dst": (100, 560, 136, 596), "effect": effect}
        for t in (0.0, 0.3, 0.7, 0.99):
            ov.t = t
            assert not ov.grab().isNull()
