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


def test_genie_rows_cover_window_without_gaps():
    from olympus.shell.minimize import genie_rows
    rows = genie_rows(SRC, DST, 0.0)
    assert rows[0][0] == SRC[1] and rows[-1][1] == SRC[3]
    assert all(r[2] == SRC[0] and r[3] == SRC[2] for r in rows)        # utuh di awal
    for t in (0.0, 0.25, 0.5, 0.75):
        rows = genie_rows(SRC, DST, t)
        assert rows and rows[0][4] == pytest.approx(0, abs=1e-6)
        assert rows[-1][5] == pytest.approx(1, abs=1e-6)                # seluruh isi jendela
        for a, b in zip(rows, rows[1:]):
            assert b[0] == a[1]                                         # baris layar bersambung
            assert b[4] == pytest.approx(a[5], abs=1e-9)                # isi jendela bersambung
        assert len(rows) <= 520
    mid = genie_rows(SRC, DST, 0.4)
    assert mid[-1][3] - mid[-1][2] < mid[0][3] - mid[0][2]              # bawah menyempit
    assert any(r[2] != int(r[2]) for r in mid)                          # posisi pecahan, bukan tangga
    end = genie_rows(SRC, DST, 1.0)
    assert sum(r[1] - r[0] for r in end) <= 2                           # sudah masuk ke ikon


def test_mip_level_for_squeezed_rows():
    from olympus.shell.minimize import MIP_LEVELS, mip_level
    assert mip_level(10, 10) == 0 and mip_level(10, 6) == 0
    assert mip_level(40, 10) == 2
    assert mip_level(1000, 1) == MIP_LEVELS - 1 and mip_level(5, 0) == MIP_LEVELS - 1


def _fake_windows(monkeypatch):
    from olympus.shell import winapi
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(winapi, "move_windows", lambda moves: None)
    monkeypatch.setattr(winapi, "dwm_flush", lambda: None)


def _wait(qapp, cond, ms=2000):
    import time
    end = time.monotonic() + ms / 1000
    while not cond() and time.monotonic() < end:
        qapp.processEvents()
        time.sleep(0.005)


def test_restore_plays_reverse_then_restores_window(qapp_min, monkeypatch):
    from PySide6.QtGui import QColor, QPixmap
    from olympus.shell import minimize
    _fake_windows(monkeypatch)
    an = minimize.Animator()
    pix = QPixmap(300, 400)
    pix.fill(QColor("#3070c0"))
    src = (400, 50, 700, 450)
    an._remember(7, pix, (402, 50, 698, 448), src)
    calls = []
    assert an.start_restore(7, DST, "scale", lambda: calls.append(1))
    assert an.running and an._overlay.t == 1.0                         # mulai dari ikon
    assert an._job["src"] == (402, 50, 698, 448)                       # tempat saat diminimalkan
    assert an.start_restore(7, DST, "scale", lambda: calls.append(2))   # klik kedua: abaikan
    _wait(qapp_min, lambda: calls)
    assert calls == [1]                                                # dipulihkan sekali, di akhir
    _wait(qapp_min, lambda: not an.running)
    assert not an.running and an._overlay.job is None                  # kanvas disimpan lagi
    # gambar terlalu tua: tanpa animasi, gambar dibuang
    pix2, tidy, raw, _when = an._cache[7]
    an._cache[7] = (pix2, tidy, raw, -1e9)
    assert not an.start_restore(7, DST, "scale", lambda: None)
    assert 7 not in an._cache
    an.close()


def test_restore_interrupted_still_restores(qapp_min, monkeypatch):
    from PySide6.QtGui import QColor, QPixmap
    from olympus.shell import minimize
    _fake_windows(monkeypatch)
    an = minimize.Animator()
    pix = QPixmap(300, 400)
    pix.fill(QColor("#3070c0"))
    src = (400, 50, 700, 450)
    an._remember(9, pix, src, src)
    calls = []
    assert an.start_restore(9, DST, "genie", lambda: calls.append(1))
    an.stop()                                                          # mis. jendela lain diminimalkan
    assert calls == [1]
    assert not an.start_restore(5, DST, "genie", lambda: None)         # tanpa gambar simpanan
    an.close()


def test_cache_keeps_latest_windows_only(qapp_min):
    from PySide6.QtGui import QPixmap
    from olympus.shell import minimize
    an = minimize.Animator()
    for h in range(minimize.CACHE_MAX + 3):
        an._remember(h, QPixmap(10, 10), SRC, SRC)
    assert list(an._cache) == list(range(3, minimize.CACHE_MAX + 3))
    an.close()


def test_island_click_uses_restorer_first():
    from olympus.shell.islands import IslandsWindow

    class Obj:
        def __init__(self, result):
            self.activated = []
            self.api = type("A", (), {"activate": lambda _s, h: self.activated.append(h)})()
            self.restorer = lambda h: result
    taken = Obj(True)
    IslandsWindow.restore_or_activate(taken, 5)
    assert taken.activated == []                     # animasi yang memulihkan
    plain = Obj(False)
    IslandsWindow.restore_or_activate(plain, 5)
    assert plain.activated == [5]
    plain.restorer = None
    IslandsWindow.restore_or_activate(plain, 6)
    assert plain.activated == [5, 6]


def _fake_min_animate(monkeypatch, now: bool, saved: bool):
    from olympus.shell import winapi
    state = {"now": now, "sets": []}
    monkeypatch.setattr(winapi, "min_animate", lambda: state["now"])
    monkeypatch.setattr(winapi, "min_animate_saved", lambda: saved)

    def set_(on):
        state["now"] = on
        state["sets"].append(on)
        return True
    monkeypatch.setattr(winapi, "set_min_animate", set_)
    return state


def test_native_animation_off_while_olympus_animates(monkeypatch):
    """Animasi bawaan Windows ikut jalan ke ikon Olympus = jendela dobel: dimatikan, lalu
    dikembalikan ke pilihan pengguna yang tersimpan."""
    from olympus.shell.minimize import NativeAnimation
    st = _fake_min_animate(monkeypatch, now=True, saved=True)
    na = NativeAnimation()
    na.apply(True)
    na.apply(True)                                   # tidak diubah dua kali
    assert st["now"] is False and st["sets"] == [False]
    na.release()
    assert st["now"] is True and st["sets"] == [False, True]
    na.release()
    assert st["sets"] == [False, True]               # tidak menyentuh apa pun lagi


def test_native_animation_restores_saved_choice_not_leftover(monkeypatch):
    """Sisa Olympus yang mati mendadak (sesi mati, registri menyala): dilepas = menyala.
    Pengguna yang memang mematikannya (registri mati): tetap mati."""
    from olympus.shell.minimize import NativeAnimation
    st = _fake_min_animate(monkeypatch, now=False, saved=True)
    na = NativeAnimation()
    na.apply(True)
    assert st["sets"] == []                          # sudah mati: tidak perlu diubah
    na.release()
    assert st["now"] is True
    st = _fake_min_animate(monkeypatch, now=True, saved=False)
    na = NativeAnimation()
    na.apply(True)
    na.release()
    assert st["now"] is False


def test_seen_rect_beats_normal_position(monkeypatch):
    """Jendela di-snap: GetWindowPlacement memberi posisi normal yang salah. Posisi yang dicatat
    saat GETMINRECT (jendela masih di tempatnya) yang dipakai, lalu dibuang."""
    from olympus.shell import minimize, winapi
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(winapi, "is_minimized", lambda h: False)
    monkeypatch.setattr(winapi, "window_rect", lambda h: (953, -7, 1927, 1039))
    monkeypatch.setattr(winapi, "visible_rect", lambda h: (960, 0, 1920, 1032))
    minimize.note_rect(42)
    assert minimize.seen_rect(42) == ((953, -7, 1927, 1039), (960, 0, 1920, 1032))
    assert minimize.seen_rect(42) is None                      # sekali pakai
    monkeypatch.setattr(winapi, "is_minimized", lambda h: True)
    minimize.note_rect(43)                                     # sudah diminimalkan: tidak dicatat
    assert minimize.seen_rect(43) is None


def test_visible_box_matches_dwm_thumbnail_size():
    """Angka dari log laptop (.88): kotak luar 524x915, gambar DWM 510x908 = bagian terlihat.
    Gambar dulu diregangkan ke kotak luar lalu dipotong: isinya bergeser dan memendek."""
    from olympus.shell.minimize import visible_box
    outer, vis = (1360, 82, 1884, 997), (1367, 82, 1877, 990)
    assert visible_box(outer, vis, (510, 908)) == vis
    assert visible_box(outer, None, (510, 908)) == vis          # tanpa GETMINRECT: sama
    assert visible_box(outer, None, (524, 915)) == outer        # tanpa bingkai tak terlihat
    assert visible_box(outer, None, (300, 908)) is None         # tidak masuk akal
    assert visible_box(outer, None, (0, 0)) is None

def test_restore_end_moves_held_frame_to_real_window(qapp_min, monkeypatch):
    """Jendela asli ternyata dipulihkan di tempat lain: gambar yang ditahan ikut pindah ke
    sana dan simpanan diperbaiki (tanpa loncatan berikutnya)."""
    from PySide6.QtGui import QColor, QPixmap
    from olympus.shell import minimize, winapi
    _fake_windows(monkeypatch)
    monkeypatch.setattr(winapi, "is_minimized", lambda h: False)
    monkeypatch.setattr(winapi, "window_rect", lambda h: (350, 40, 650, 440))
    an = minimize.Animator()
    pix = QPixmap(300, 400)
    pix.fill(QColor("#3070c0"))
    an._remember(7, pix, (407, 50, 693, 443), (400, 50, 700, 450))   # tepi tak terlihat 7 px
    calls = []
    assert an.start_restore(7, DST, "scale", lambda: calls.append(1))
    _wait(qapp_min, lambda: calls)
    assert an._job["src"] == (357, 40, 643, 433)
    assert an._cache[7][1:3] == ((357, 40, 643, 433), (350, 40, 650, 440))
    an.close()


def test_overlay_cleared_in_place_before_parking(qapp_min, monkeypatch):
    """Kanvas berisi gambar jendela yang langsung dipindah/dikecilkan sempat tampil bergeser
    satu frame (dobel di akhir buka kembali). Dikosongkan di tempat dulu, baru diparkir."""
    from PySide6.QtGui import QColor, QPixmap
    from olympus.shell import minimize
    _fake_windows(monkeypatch)
    an = minimize.Animator()
    pix = QPixmap(300, 400)
    pix.fill(QColor("#3070c0"))
    an._remember(7, pix, (400, 50, 700, 450), (400, 50, 700, 450))
    assert an.start_restore(7, DST, "scale", lambda: None)
    geo = an._overlay.geometry()
    an.stop()
    assert an._overlay.job is None and an._overlay.geometry() == geo     # kosong, di tempat
    img = an._overlay.grab().toImage()
    assert img.pixelColor(img.width() // 2, img.height() // 3).alpha() == 0
    _wait(qapp_min, lambda: an._overlay.geometry().x() == minimize.OFFSCREEN, 1000)
    assert an._overlay.geometry().x() == minimize.OFFSCREEN
    an.close()
