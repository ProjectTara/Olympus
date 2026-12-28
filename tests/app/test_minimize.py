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
