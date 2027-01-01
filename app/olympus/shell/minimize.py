"""Animasi minimalkan seperti macOS: Scale atau Genie, ke ikon aplikasi di taskbar Olympus.

Windows menganimasikan jendela yang diminimalkan ke tombol taskbar Windows (yang disembunyikan
Olympus). Olympus menjawab pertanyaan posisi tombol itu (HSHELL_GETMINRECT, di islands.py);
akibatnya animasi bawaan Windows tinggal pudar sekejap. Animasi yang terlihat digambar di sini:

* Gambar jendela dari DWM (DwmRegisterThumbnail, sama dengan pratinjau taskbar; tetap ada walau
  jendelanya sudah diminimalkan) ditaruh satu frame di posisi asli jendela, lalu diambil dari
  layar. Tepi hitam (bingkai tak terlihat Windows 11) dan sudutnya dirapikan.
* Animasinya digambar dari gambar itu di satu kanvas tembus pandang: Scale satu gambar yang
  diperkecil, Genie per baris layar (posisi pecahan, tepi halus) yang dipersempit membentuk
  corong. Bagian yang tergencet diambil dari salinan yang sudah diperkecil (mipmap) supaya
  tidak berkedip. Tiap frame menunggu komposisi DWM (DwmFlush): gerak rata dengan refresh.
* Versi sebelumnya memindahkan puluhan jendela DWM tiap frame: tepi bertangga dan tersendat.
* Jendela animasi dibuat sekali saat Olympus mulai dan menunggu di luar layar (tanpa kedip).

Buka kembali lewat ikon Olympus: animasinya dibalik dari gambar yang diambil saat minimalkan
(disimpan per jendela), baru di akhir jendela aslinya dipulihkan. Kanvas menahan frame terakhir
sebentar sampai jendela asli tampil. Jendela yang dipulihkan lewat Alt+Tab, notifikasi, atau
aplikasinya sendiri tetap langsung muncul: Olympus tidak bisa menahan jendela aplikasi lain.

Geometri (scale_rects, genie_strips) murni Python supaya bisa dites di luar Windows.
"""
from __future__ import annotations

import bisect
import logging
import math
import os
import time
from collections import OrderedDict

from PySide6.QtCore import QObject, QRect, Qt, QTimer
from PySide6.QtWidgets import QWidget

from . import winapi

log = logging.getLogger("olympus.shell.minimize")

EFFECTS = ("scale", "genie", "bawaan")
DURATION_MS = {"scale": 300, "genie": 450}
GENIE_STRIPS = 72          # pita untuk tes geometri; kanvas memakai satu pita per 2 baris
OFFSCREEN = -32000         # jendela animasi menunggu di luar layar (tetap tampil)
CACHE_MAX = 4              # gambar jendela yang disimpan untuk animasi buka kembali
CACHE_AGE_S = 30 * 60      # gambar lebih tua dari ini tidak dipakai (isi jendela sudah berubah)
RESTORE_HOLD_MS = 80       # frame terakhir ditahan sampai jendela asli tampil
PARK_DELAY_MS = 60         # kanvas dikosongkan dulu di tempat, baru dipindah keluar layar
MIP_LEVELS = 4             # gambar 1, 1/2, 1/4, 1/8
MAX_ROWS = 520             # baris Genie per frame (lebih tinggi = baris 2 px)
SEEN_FRESH_S = 3.0         # posisi yang dicatat saat GETMINRECT berlaku selama ini

# Posisi jendela yang sebenarnya, dicatat saat Windows bertanya ke mana animasi minimalkan
# (HSHELL_GETMINRECT, dikirim sebelum jendela dipindah keluar layar). GetWindowPlacement
# memberi posisi "normal", yang SALAH untuk jendela yang di-snap: jendelanya kembali ke
# posisi snap, bukan ke posisi normal itu.
_seen: dict[int, tuple[Rect, Rect | None, float]] = {}


def note_rect(hwnd: int):
    """Dipanggil pulau taskbar saat HSHELL_GETMINRECT: catat kotak luar + kotak terlihat."""
    if not winapi.IS_WINDOWS or not hwnd or winapi.is_minimized(hwnd):
        return
    outer = winapi.window_rect(hwnd)
    if outer[2] - outer[0] < 40 or outer[3] - outer[1] < 40 or outer[0] <= -30000:
        return
    _seen[hwnd] = (outer, winapi.visible_rect(hwnd), time.monotonic())
    for h in [h for h, v in _seen.items() if time.monotonic() - v[2] > 60]:
        _seen.pop(h, None)


def seen_rect(hwnd: int) -> tuple[Rect, Rect | None] | None:
    item = _seen.pop(hwnd, None)
    if item is None or time.monotonic() - item[2] > SEEN_FRESH_S:
        return None
    return item[0], item[1]

Rect = tuple[int, int, int, int]            # (left, top, right, bottom), piksel fisik


def _smooth(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def _ease_in_out(t: float) -> float:
    t = min(1.0, max(0.0, t))
    return 4 * t * t * t if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


def scale_rects(src: Rect, dst: Rect, t: float) -> Rect:
    """Scale: jendela mengecil seragam sambil meluncur ke ikon (t 0..1)."""
    return tuple(round(v) for v in scale_rectf(src, dst, t))


def scale_rectf(src: Rect, dst: Rect, t: float) -> tuple[float, float, float, float]:
    """scale_rects tanpa pembulatan: kanvas menggambar di posisi pecahan (tidak bergetar)."""
    l0, t0, r0, b0 = src
    w0, h0 = r0 - l0, b0 - t0
    cx0, cy0 = (l0 + r0) / 2, (t0 + b0) / 2
    cx1, cy1 = (dst[0] + dst[2]) / 2, (dst[1] + dst[3]) / 2
    e = _ease_in_out(t)
    end = max(1.0, dst[3] - dst[1]) / max(1, h0)        # akhirnya setinggi ikon
    s = 1 + (end - 1) * e
    w, h = max(2.0, w0 * s), max(2.0, h0 * s)
    cx, cy = cx0 + (cx1 - cx0) * e, cy0 + (cy1 - cy0) * e
    return (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)


def scale_alpha(t: float) -> float:
    """Gambar Scale memudar di 25% terakhir (masuk ke ikon), atau muncul pelan saat dibalik."""
    return 1.0 if t < 0.75 else max(0.0, 1 - (t - 0.75) / 0.25)


def genie_strips(src: Rect, dst: Rect, t: float, n: int = GENIE_STRIPS
                 ) -> list[tuple[Rect, tuple[float, float]] | None]:
    """Genie: tiap pita (bagian v0..v1 dari tinggi jendela) ke kotak tujuannya.

    Tahap 1 (t 0..0,45): sisi bawah jendela menyempit ke arah ikon (corong).
    Tahap 2 (t 0,3..1): isi tersedot turun ke ikon, pita bawah lebih dulu.
    None = pita sudah masuk ke ikon (tidak digambar)."""
    l0, t0, r0, b0 = src
    h0 = b0 - t0
    il, ir = dst[0], dst[2]
    iy = (dst[1] + dst[3]) / 2
    bend = _smooth(t / 0.45)
    slide = _smooth((t - 0.3) / 0.7)
    span = max(1.0, iy - t0)

    def ypos(v: float) -> float:
        y = t0 + v * h0
        s = _smooth(slide * 1.35 - (1 - v) * 0.35)
        return y + (iy - y) * s

    out: list[tuple[Rect, tuple[float, float]] | None] = []
    for k in range(n):
        v0, v1 = k / n, (k + 1) / n
        ya, yb = ypos(v0), ypos(v1)
        if yb - ya < 0.5:
            out.append(None)
            continue
        p = min(1.0, max(0.0, ((ya + yb) / 2 - t0) / span))
        f = bend * _smooth(p ** 0.8)
        left, right = l0 + (il - l0) * f, r0 + (ir - r0) * f
        if right - left < 1:
            out.append(None)
            continue
        out.append(((round(left), math.floor(ya), round(right), math.ceil(yb)), (v0, v1)))
    return out


def _genie_ypos(src: Rect, iy: float, slide: float, v: float) -> float:
    y = src[1] + v * (src[3] - src[1])
    s = _smooth(slide * 1.35 - (1 - v) * 0.35)
    return y + (iy - y) * s


def genie_rows(src: Rect, dst: Rect, t: float, max_rows: int = MAX_ROWS
               ) -> list[tuple[int, int, float, float, float, float]]:
    """Genie per baris layar: (y atas, y bawah, kiri, kanan, v0, v1), piksel fisik.

    Kebalikan genie_strips: bukan pita jendela yang ditaruh di layar, tapi tiap baris layar
    mencari bagian jendela (v0..v1) yang jatuh di situ. Tidak ada celah atau tangga antar pita,
    kiri/kanan pecahan (tepi digambar halus). Bentuk dan gerak sama dengan genie_strips."""
    l0, t0, r0, b0 = src
    il, ir = dst[0], dst[2]
    iy = (dst[1] + dst[3]) / 2
    bend = _smooth(t / 0.45)
    slide = _smooth((t - 0.3) / 0.7)
    span = max(1.0, iy - t0)
    n = 256
    vs = [k / n for k in range(n + 1)]
    ys, top = [], -math.inf
    for v in vs:                                   # posisi naik terus (dijaga monoton)
        top = max(top, _genie_ypos(src, iy, slide, v))
        ys.append(top)
    ya, yb = ys[0], ys[-1]
    if yb - ya < 0.5:
        return []
    first, last = math.floor(ya), math.ceil(yb)
    step = max(1, math.ceil((last - first) / max_rows))

    def v_at(y: float) -> float:
        if y <= ya:
            return 0.0
        if y >= yb:
            return 1.0
        i = bisect.bisect_right(ys, y)
        y_lo, y_hi = ys[i - 1], ys[i]
        f = 0.0 if y_hi <= y_lo else (y - y_lo) / (y_hi - y_lo)
        return vs[i - 1] + (vs[i] - vs[i - 1]) * f

    out = []
    for y in range(first, last, step):
        y2 = min(last, y + step)
        v0, v1 = v_at(y), v_at(y2)
        if v1 - v0 <= 1e-6:
            continue
        p = min(1.0, max(0.0, ((y + y2) / 2 - t0) / span))
        f = bend * _smooth(p ** 0.8)
        left, right = l0 + (il - l0) * f, r0 + (ir - r0) * f
        if right - left < 0.5:
            continue
        out.append((y, y2, left, right, v0, v1))
    return out


def mip_level(src_px: float, dst_px: float) -> int:
    """Salinan mana yang dipakai: tiap turun satu tingkat ukurannya separuh. Baris yang
    tergencet (banyak piksel sumber ke sedikit piksel layar) memakai salinan yang lebih kecil
    supaya tidak berkedip."""
    if dst_px <= 0:
        return MIP_LEVELS - 1
    k = src_px / dst_px
    return 0 if k < 2 else min(MIP_LEVELS - 1, int(math.log2(k)))


def _dark(c) -> bool:
    return c.red() + c.green() + c.blue() < 18


def black_margins(img, limit: int = 16) -> tuple[int, int, int, int]:
    """Lebar tepi hitam pekat (kiri, atas, kanan, bawah) hasil bingkai tak terlihat jendela:
    bagian thumbnail yang transparan tergambar di atas latar hitam jendela pengambil."""
    w, h = img.width(), img.height()
    step_x, step_y = max(1, w // 24), max(1, h // 24)

    def col_dark(x):
        return all(_dark(img.pixelColor(x, y)) for y in range(h // 8, h - h // 8, step_y))

    def row_dark(y):
        return all(_dark(img.pixelColor(x, y)) for x in range(w // 8, w - w // 8, step_x))
    left = next((i for i in range(min(limit, w // 4)) if not col_dark(i)), 0)
    right = next((i for i in range(min(limit, w // 4)) if not col_dark(w - 1 - i)), 0)
    top = next((i for i in range(min(limit, h // 4)) if not row_dark(i)), 0)
    bottom = next((i for i in range(min(limit, h // 4)) if not row_dark(h - 1 - i)), 0)
    return left, top, right, bottom


def visible_box(outer: Rect, visible: Rect | None, thumb: tuple[int, int]) -> Rect | None:
    """Kotak bagian jendela yang terlihat, seukuran gambar DWM-nya (DwmQueryThumbnailSource
    Size memberi ukuran TERLIHAT, tanpa bingkai tak terlihat). Dari kotak terlihat DWM kalau
    ada dan ukurannya cocok; selain itu bingkai tak terlihat Windows 10/11: kiri = kanan,
    atas 0, sisanya di bawah. None = ukurannya tidak masuk akal."""
    sw, sh = thumb
    if sw <= 0 or sh <= 0:
        return None
    if visible is not None and (visible[2] - visible[0], visible[3] - visible[1]) == (sw, sh):
        return visible
    w, h = outer[2] - outer[0], outer[3] - outer[1]
    dw, dh = w - sw, h - sh
    if not (0 <= dw <= 40 and 0 <= dh <= 40):
        return None
    left = outer[0] + dw // 2
    return (left, outer[1], left + sw, outer[1] + sh)


def tidy_capture(pix, src: Rect, insets=None):
    """Buang tepi tak terlihat, bulatkan sudut (Windows 11, 8 px). Mengembalikan (pixmap,
    src baru). `insets` (0,0,0,0) = gambar sudah persis bagian terlihat; None = tebak dari
    tepi hitam."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QImage, QPainter, QPainterPath, QPixmap
    img = pix.toImage()
    l, t, r, b = insets if insets is not None else black_margins(img)
    w, h = img.width() - l - r, img.height() - t - b
    if w < 8 or h < 8:
        return pix, src
    kx = (src[2] - src[0]) / img.width()
    ky = (src[3] - src[1]) / img.height()
    new_src = (round(src[0] + l * kx), round(src[1] + t * ky),
               round(src[2] - r * kx), round(src[3] - b * ky))
    out = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    out.fill(0)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, w, h), 8, 8)
    p.setClipPath(path)
    p.drawImage(0, 0, img, l, t, w, h)
    p.end()
    return QPixmap.fromImage(out), new_src


class _Strip(QWidget):
    """Jendela tanpa bingkai (tidak berlapis) yang memuat gambar DWM jendela yang
    diminimalkan, tepat di posisi aslinya, satu frame lamanya: untuk diambil gambarnya."""

    def __init__(self):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint
                         | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.thumb = None

    def paintEvent(self, _e):
        pass                                    # isinya digambar DWM


class _Overlay(QWidget):
    """Kanvas tembus pandang tempat animasi digambar dari gambar jendela yang sudah diambil.

    Satu jendela, digambar per baris layar dengan perataan halus (posisi pecahan): tepi corong
    Genie mulus, tidak bertangga seperti potongan jendela DWM."""

    def __init__(self):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint
                         | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.pix = None                         # QPixmap jendela (piksel fisik)
        self.mips: list = []                    # pix, 1/2, 1/4, 1/8 (dibuat saat dipasang)
        self.job = None
        self.t = 0.0
        self.origin = (0, 0)                    # pojok kanvas, piksel fisik
        self.scale = 1.0                        # piksel fisik per piksel Qt

    def paintEvent(self, _e):
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QPainter
        job, pix = self.job, self.pix
        p = QPainter(self)
        p.setCompositionMode(QPainter.CompositionMode_Source)
        p.fillRect(self.rect(), Qt.transparent)       # selalu bersih, juga saat dikosongkan
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        if job is None or pix is None:
            p.end()
            return
        mips = self.mips or [pix]
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setRenderHint(QPainter.Antialiasing)      # tepi di posisi pecahan digambar halus
        ox, oy, k = self.origin[0], self.origin[1], self.scale
        pw, ph = pix.width(), pix.height()

        def local(l, t, r, b):
            return QRectF((l - ox) / k, (t - oy) / k, (r - l) / k, (b - t) / k)
        if job["effect"] == "scale":
            l, t, r, b = scale_rectf(job["src"], job["dst"], self.t)
            img = mips[min(len(mips) - 1, mip_level(ph, b - t))]
            p.setOpacity(scale_alpha(self.t))
            p.drawPixmap(local(l, t, r, b), img, QRectF(0, 0, img.width(), img.height()))
        else:
            for y, y2, l, r, v0, v1 in genie_rows(job["src"], job["dst"], self.t):
                lvl = min(len(mips) - 1, max(mip_level((v1 - v0) * ph, y2 - y),
                                             mip_level(pw, r - l)))
                img = mips[lvl]
                iw, ih = img.width(), img.height()
                # +1 px ke bawah: baris berikutnya menimpa, tanpa garis tipis di antaranya
                p.drawPixmap(local(l, y, r, y2 + 1), img,
                             QRectF(0, v0 * ih, iw, max(0.5, (v1 - v0) * ih)))
        p.end()

    def set_image(self, pix):
        """Pasang gambar jendela beserta salinan kecilnya (dibuat sekali per animasi)."""
        self.pix = pix
        self.mips = [pix] if pix is not None else []
        while pix is not None and len(self.mips) < MIP_LEVELS:
            prev = self.mips[-1]
            if prev.width() < 16 or prev.height() < 16:
                break
            self.mips.append(prev.scaled(prev.width() // 2, prev.height() // 2,
                                         Qt.IgnoreAspectRatio, Qt.SmoothTransformation))


class Animator(QObject):
    """Satu animasi sekaligus.

    Minimalkan: gambar DWM jendela ditaruh di posisi aslinya (satu frame) lalu diambil dari
    layar, dan disimpan untuk animasi buka kembali. Buka kembali: animasi dibalik dari gambar
    simpanan, `done` (memulihkan jendela asli) dipanggil di akhirnya, lalu kanvas menahan frame
    terakhir sebentar. Animasi dihentikan di tengah = `done` tetap dipanggil (jendela tidak
    pernah tertinggal diminimalkan). Kanvas dan jendela pengambil dibuat sekali."""

    def __init__(self):
        super().__init__()
        self._strip = None
        self._overlay = None
        self._timer = QTimer(self, interval=1)
        self._timer.setTimerType(Qt.PreciseTimer)
        self._timer.timeout.connect(self._frame)
        self._job = None
        self._seq = 0
        self._cache: OrderedDict = OrderedDict()   # hwnd -> (pixmap, src rapi, src asli, waktu)

    @property
    def running(self) -> bool:
        return self._job is not None

    def prewarm(self):
        """Buat jendela sekarang (di luar layar), bukan saat animasi dimulai."""
        if self._strip is None:
            self._strip = _Strip()
            self._strip.setGeometry(QRect(OFFSCREEN, OFFSCREEN, 1, 1))
            self._strip.show()
        if self._overlay is None:
            self._overlay = _Overlay()
            self._overlay.setGeometry(QRect(OFFSCREEN, OFFSCREEN, 1, 1))
            self._overlay.show()

    # ------------------------------------------------------------ minimalkan
    def start(self, hwnd: int, src: Rect, dst: Rect, effect: str,
              visible: Rect | None = None) -> bool:
        if effect not in DURATION_MS or not winapi.IS_WINDOWS:
            return False
        if src[2] - src[0] < 40 or src[3] - src[1] < 40:
            return False
        self.stop()
        self.prewarm()
        from .thumbs import Thumbnail
        strip = self._strip
        strip.thumb = Thumbnail(int(strip.winId()), hwnd)
        if strip.thumb.handle is None:
            self.stop()
            return False
        sw, sh = strip.thumb.source_size()
        vis = visible_box(src, visible, (sw, sh))
        exact = vis is not None
        if vis is None:                           # ukurannya tidak cocok: tebak dari tepi hitam
            log.info("ukuran gambar DWM %sx%s tidak cocok dengan jendela %s", sw, sh, src)
            vis, sw, sh = src, src[2] - src[0], src[3] - src[1]
        w, h = vis[2] - vis[0], vis[3] - vis[1]
        # Gambar DWM = bagian jendela yang terlihat, 1:1 (tidak diregangkan ke kotak luar).
        strip.thumb.place((0, 0, w, h), (0, 0, sw, sh))
        winapi.move_windows([(int(strip.winId()), vis[0], vis[1], w, h)])
        self._job = {"hwnd": hwnd, "src": vis, "raw": src, "dst": dst, "effect": effect,
                     "ms": DURATION_MS[effect], "reverse": False, "done": None,
                     "exact": exact}
        # Ambil gambarnya setelah DWM menggambar thumbnail itu di layar.
        QTimer.singleShot(0, self._capture)
        return True

    def _screen_scale(self, src: Rect):
        from PySide6.QtCore import QPoint
        from PySide6.QtGui import QGuiApplication
        k0 = (QGuiApplication.primaryScreen().devicePixelRatio() or 1.0)
        center = QPoint(round((src[0] + src[2]) / 2 / k0), round((src[1] + src[3]) / 2 / k0))
        screen = QGuiApplication.screenAt(center) or QGuiApplication.primaryScreen()
        return screen, (screen.devicePixelRatio() or 1.0)

    def _capture(self):
        job = self._job
        if job is None or job["reverse"]:
            return
        winapi.dwm_flush()
        winapi.dwm_flush()
        src = job["src"]
        screen, k = self._screen_scale(src)
        g = screen.geometry()                     # grabWindow(0, ...) memakai koordinat layar itu
        pix = screen.grabWindow(0, round(src[0] / k) - g.x(), round(src[1] / k) - g.y(),
                                round((src[2] - src[0]) / k), round((src[3] - src[1]) / k))
        if pix.isNull() or pix.width() < 8 or pix.height() < 8:
            log.info("gambar jendela tidak bisa diambil; animasi dilewati")
            self.stop()
            return
        pix, src = tidy_capture(pix, src, (0, 0, 0, 0) if job.get("exact") else None)
        job["src"] = src
        self._remember(job["hwnd"], pix, src, job["raw"])
        self._run(job, pix, k)

    def _remember(self, hwnd: int, pix, src: Rect, raw: Rect):
        self._cache.pop(hwnd, None)
        self._cache[hwnd] = (pix, src, raw, time.monotonic())
        while len(self._cache) > CACHE_MAX:
            self._cache.popitem(last=False)

    def forget(self, hwnd: int):
        self._cache.pop(hwnd, None)

    # ------------------------------------------------------------ buka kembali
    def start_restore(self, hwnd: int, dst: Rect, effect: str, done) -> bool:
        """Animasi dibalik dari ikon ke tempat jendela diminimalkan (jendela kembali ke sana,
        juga yang di-snap), lalu `done()`. False = tidak ada animasi (panggil `done` sendiri):
        gambar simpanan tidak ada atau terlalu tua."""
        if effect not in DURATION_MS or not winapi.IS_WINDOWS:
            return False
        job = self._job
        if job is not None and job["reverse"] and job["hwnd"] == hwnd:
            return True                           # klik kedua saat animasi yang sama berjalan
        item = self._cache.get(hwnd)
        if item is None:
            return False
        pix, tidy, raw, when = item
        if time.monotonic() - when > CACHE_AGE_S:
            self.forget(hwnd)
            return False
        self.stop()
        self.prewarm()
        _screen, k = self._screen_scale(tidy)
        job = {"hwnd": hwnd, "src": tidy, "raw": raw, "dst": dst, "effect": effect,
               "ms": DURATION_MS[effect], "reverse": True, "done": done}
        self._job = job
        self._run(job, pix, k)
        # Pengaman: apa pun yang terjadi, jendela dipulihkan sesudah durasi animasi.
        seq = job["seq"]
        QTimer.singleShot(job["ms"] + 400, lambda: self._finish_restore(seq))
        return True

    # ------------------------------------------------------------ jalan
    def _run(self, job: dict, pix, k: float):
        self._seq += 1
        job["seq"] = self._seq
        src, dst = job["src"], job["dst"]
        ov = self._overlay
        ov.set_image(pix)
        ov.job, ov.scale = job, k
        ov.t = 1.0 if job["reverse"] else 0.0
        self._place_overlay(src, dst, k)
        ov.repaint()                              # frame pertama, baru pengambil disimpan
        self._park_strip()
        job["t0"] = time.monotonic()
        self._timer.start()

    def _place_overlay(self, src: Rect, dst: Rect, k: float):
        ov = self._overlay
        left, top = min(src[0], dst[0]), min(src[1], dst[1])
        right, bottom = max(src[2], dst[2]), max(src[3], dst[3]) + 2
        ov.origin = (left, top)
        ov.setGeometry(QRect(round(left / k), round(top / k), round((right - left) / k) + 1,
                             round((bottom - top) / k) + 1))

    def _frame(self):
        job = self._job
        if job is None or "t0" not in job or job.get("ended"):
            return
        t = (time.monotonic() - job["t0"]) * 1000 / job["ms"]
        if t >= 1.0:
            if job["reverse"]:
                self._finish_restore(job["seq"])
            else:
                self.stop()
            return
        self._overlay.t = 1.0 - t if job["reverse"] else t
        self._overlay.repaint()
        winapi.dwm_flush()                        # satu frame per komposisi layar

    def _finish_restore(self, seq: int):
        """Akhir buka kembali: kanvas di frame jendela utuh, jendela asli dipulihkan, kanvas
        disimpan setelah jendela asli sempat tampil."""
        job = self._job
        if job is None or job.get("seq") != seq or job.get("ended"):
            return
        job["ended"] = True
        self._timer.stop()
        ov = self._overlay
        if ov is not None:
            ov.t = 0.0
            ov.repaint()
        self._call_done(job)
        self._match_restored(job)
        QTimer.singleShot(RESTORE_HOLD_MS, lambda: self._end_hold(seq))

    def _match_restored(self, job: dict):
        """Jendela asli sudah dipulihkan (ShowWindow selesai): kalau tempatnya beda dengan
        gambar yang ditahan, gambar dipindah ke sana (tidak ada loncatan) dan simpanan
        diperbaiki untuk berikutnya. Bedanya dicatat di log."""
        hwnd = job["hwnd"]
        try:
            if winapi.is_minimized(hwnd):
                return
            outer = winapi.window_rect(hwnd)
            if outer[2] - outer[0] < 40 or outer[3] - outer[1] < 40:
                return
            raw, tidy = job["raw"], job["src"]
            actual = tuple(o + (t - r) for o, t, r in zip(outer, tidy, raw))
            if max(abs(a - b) for a, b in zip(actual, tidy)) <= 2:
                return
            log.info("jendela dipulihkan di %s, gambar animasi di %s (simpanan: %s)",
                     actual, tidy, raw)
            job["src"], job["raw"] = actual, outer
            item = self._cache.get(hwnd)
            if item is not None:
                self._cache[hwnd] = (item[0], actual, outer, item[3])
            ov = self._overlay
            if ov is not None and ov.job is job:
                self._place_overlay(actual, job["dst"], ov.scale)
                ov.repaint()
        except Exception:
            log.exception("mencocokkan jendela yang dipulihkan gagal")

    def _end_hold(self, seq: int):
        job = self._job
        if job is not None and job.get("seq") == seq:
            self.stop()

    @staticmethod
    def _call_done(job: dict):
        done, job["done"] = job.get("done"), None
        if done is not None:
            try:
                done()
            except Exception:
                log.exception("memulihkan jendela gagal")

    def _park_strip(self):
        s = self._strip
        if s is None:
            return
        winapi.move_windows([(int(s.winId()), OFFSCREEN, OFFSCREEN, 1, 1)])
        if s.thumb is not None:
            s.thumb.close()
            s.thumb = None

    def stop(self):
        self._timer.stop()
        self._park_strip()
        job, self._job = self._job, None
        ov = self._overlay
        if ov is not None and ov.job is not None:
            # Kosongkan DI TEMPAT dulu, baru dipindah keluar layar sesudah DWM menampilkan
            # kanvas kosong itu. Memindah/mengecilkan kanvas yang masih berisi gambar jendela
            # membuat gambar itu sempat tampil bergeser satu frame (jendela terlihat dobel).
            ov.job = None
            ov.repaint()
            QTimer.singleShot(PARK_DELAY_MS, self._park_overlay)
        if job is not None:
            self._call_done(job)                  # buka kembali yang dihentikan: tetap dipulihkan

    def _park_overlay(self):
        ov = self._overlay
        if ov is None or self._job is not None:      # animasi baru sudah memakainya
            return
        ov.set_image(None)
        ov.setGeometry(QRect(OFFSCREEN, OFFSCREEN, 1, 1))

    def close(self):
        self.stop()
        self._cache.clear()
        for w in (self._strip, self._overlay):
            if w is not None:
                w.close()
                w.deleteLater()
        self._strip = self._overlay = None


class NativeAnimation:
    """Animasi minimalkan bawaan Windows dimatikan selama Olympus menggambar animasinya
    sendiri (kalau tidak, keduanya jalan bersamaan dan jendela terlihat dobel).

    Hanya untuk sesi ini (registri tidak disentuh). Saat dilepas, nilainya dikembalikan ke
    pilihan pengguna yang tersimpan, bukan ke nilai saat Olympus mulai: setelah Olympus mati
    mendadak, nilai sesi bisa tertinggal mati dan tidak boleh dianggap pilihan pengguna."""

    def __init__(self):
        self.suppressed = False

    def apply(self, suppress: bool):
        if suppress == self.suppressed:
            return
        try:
            if suppress:
                if winapi.min_animate() is not False:
                    winapi.set_min_animate(False)
                log.info("animasi minimalkan bawaan Windows dimatikan selama taskbar Olympus "
                         "menggambar animasinya")
            else:
                winapi.set_min_animate(winapi.min_animate_saved())
                log.info("animasi minimalkan bawaan Windows dikembalikan")
            self.suppressed = suppress
        except Exception:
            log.exception("mengubah animasi bawaan Windows gagal")

    def release(self):
        self.apply(False)


class MinimizeWatcher:
    """Menangkap jendela yang mulai diminimalkan (SetWinEventHook) dan menjalankan animasi.

    `target(hwnd) -> Rect | None`: kotak ikon tujuan (piksel fisik), dari pulau taskbar.
    `effect() -> str`: "scale", "genie", atau "bawaan" (Windows, tanpa animasi Olympus)."""

    def __init__(self, target, effect, animations_on):
        self.target, self.effect, self.animations_on = target, effect, animations_on
        self.animator = Animator()
        self._hook = None
        self._own_pid = os.getpid()
        if winapi.IS_WINDOWS:
            self._hook = winapi.hook_minimize_start(self._on_minimize)
            if not self._hook:
                log.warning("hook minimalkan tidak bisa dipasang; animasi Olympus mati")
            else:
                self.animator.prewarm()

    def _on_minimize(self, hwnd: int):
        try:
            effect = self.effect()
            if effect not in DURATION_MS or not self.animations_on():
                return
            if winapi.window_pid(hwnd) == self._own_pid:
                return
            dst = self.target(hwnd)
            if dst is None:
                return
            seen = seen_rect(hwnd)
            placed = winapi.restored_rect(hwnd)
            if seen is not None:
                src, visible = seen
            else:
                src, visible = placed, None
            log.debug("minimalkan (%s): posisi %s dari %s, terlihat %s, normal %s", effect, src,
                     "GETMINRECT" if seen is not None else "posisi normal", visible, placed)
            if src is None:
                return
            self.animator.start(hwnd, src, dst, effect, visible)
        except Exception:
            log.exception("animasi minimalkan gagal")

    def restore(self, hwnd: int) -> bool:
        """Buka kembali jendela yang diminimalkan lewat ikon Olympus, dengan animasi dibalik.
        True = animasi berjalan dan jendela dipulihkan di akhirnya; False = pemanggil
        memulihkan sendiri (tanpa animasi)."""
        try:
            effect = self.effect()
            if effect not in DURATION_MS or not self.animations_on():
                return False
            if not winapi.is_minimized(hwnd):
                return False
            dst = self.target(hwnd)
            if dst is None:
                return False
            return self.animator.start_restore(hwnd, dst, effect, lambda: winapi.activate(hwnd))
        except Exception:
            log.exception("animasi buka kembali gagal")
            return False

    def close(self):
        self.animator.close()
        if self._hook:
            winapi.unhook_win_event(self._hook)
            self._hook = None
