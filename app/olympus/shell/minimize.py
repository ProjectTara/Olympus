"""Animasi minimalkan seperti macOS: Scale atau Genie, ke ikon aplikasi di taskbar Olympus.

Windows menganimasikan jendela yang diminimalkan ke tombol taskbar Windows (yang disembunyikan
Olympus). Olympus menjawab pertanyaan posisi tombol itu (HSHELL_GETMINRECT, di islands.py);
akibatnya animasi bawaan Windows tinggal pudar sekejap. Animasi yang terlihat digambar di sini:

* Gambar jendela dari DWM (DwmRegisterThumbnail, sama dengan pratinjau taskbar; tetap ada walau
  jendelanya sudah diminimalkan) ditaruh satu frame di posisi asli jendela, lalu diambil dari
  layar. Tepi hitam (bingkai tak terlihat Windows 11) dan sudutnya dirapikan.
* Animasinya digambar dari gambar itu di satu kanvas tembus pandang: Scale satu gambar yang
  diperkecil, Genie per baris 2 px yang masing-masing dipersempit membentuk corong. Tiap frame
  menunggu komposisi DWM (DwmFlush), jadi geraknya rata dengan refresh layar.
* Versi sebelumnya memindahkan puluhan jendela DWM tiap frame: tepi bertangga dan tersendat.
* Jendela animasi dibuat sekali saat Olympus mulai dan menunggu di luar layar (tanpa kedip).

Saat jendela dipulihkan tidak ada animasi: Windows langsung menampilkan jendela utuh, dan
Olympus tidak bisa menyembunyikan jendela aplikasi lain selama animasi berjalan.

Geometri (scale_rects, genie_strips) murni Python supaya bisa dites di luar Windows.
"""
from __future__ import annotations

import logging
import math
import os
import time

from PySide6.QtCore import QObject, QRect, Qt, QTimer
from PySide6.QtWidgets import QWidget

from . import winapi

log = logging.getLogger("olympus.shell.minimize")

EFFECTS = ("scale", "genie", "bawaan")
DURATION_MS = {"scale": 300, "genie": 450}
GENIE_STRIPS = 72          # pita untuk tes geometri; kanvas memakai satu pita per 2 baris
OFFSCREEN = -32000         # jendela animasi menunggu di luar layar (tetap tampil)

Rect = tuple[int, int, int, int]            # (left, top, right, bottom), piksel fisik


def _smooth(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def _ease_in_out(t: float) -> float:
    t = min(1.0, max(0.0, t))
    return 4 * t * t * t if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


def scale_rects(src: Rect, dst: Rect, t: float) -> Rect:
    """Scale: jendela mengecil seragam sambil meluncur ke ikon (t 0..1)."""
    l0, t0, r0, b0 = src
    w0, h0 = r0 - l0, b0 - t0
    cx0, cy0 = (l0 + r0) / 2, (t0 + b0) / 2
    cx1, cy1 = (dst[0] + dst[2]) / 2, (dst[1] + dst[3]) / 2
    e = _ease_in_out(t)
    end = max(1.0, dst[3] - dst[1]) / max(1, h0)        # akhirnya setinggi ikon
    s = 1 + (end - 1) * e
    w, h = max(2.0, w0 * s), max(2.0, h0 * s)
    cx, cy = cx0 + (cx1 - cx0) * e, cy0 + (cy1 - cy0) * e
    return (round(cx - w / 2), round(cy - h / 2), round(cx + w / 2), round(cy + h / 2))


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


def tidy_capture(pix, src: Rect):
    """Buang tepi hitam, bulatkan sudut (Windows 11, 8 px). Mengembalikan (pixmap, src baru)."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QImage, QPainter, QPainterPath, QPixmap
    img = pix.toImage()
    l, t, r, b = black_margins(img)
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

    Satu jendela, digambar per baris 2 px dengan perataan halus: tepi corong Genie mulus,
    tidak bertangga seperti potongan jendela DWM."""

    def __init__(self):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint
                         | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.pix = None                         # QPixmap jendela (piksel fisik)
        self.job = None
        self.t = 0.0
        self.origin = (0, 0)                    # pojok kanvas, piksel fisik
        self.scale = 1.0                        # piksel fisik per piksel Qt

    def paintEvent(self, _e):
        job, pix = self.job, self.pix
        if job is None or pix is None:
            return
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QPainter
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        ox, oy, k = self.origin[0], self.origin[1], self.scale
        pw, ph = pix.width(), pix.height()

        def local(l, t, r, b):
            return QRectF((l - ox) / k, (t - oy) / k, (r - l) / k, (b - t) / k)
        if job["effect"] == "scale":
            p.drawPixmap(local(*scale_rects(job["src"], job["dst"], self.t)), pix,
                         QRectF(0, 0, pw, ph))
        else:
            rows = max(8, (job["src"][3] - job["src"][1]) // 2)
            for item in genie_strips(job["src"], job["dst"], self.t, rows):
                if item is None:
                    continue
                (l, t, r, b), (v0, v1) = item
                p.drawPixmap(local(l, t, r, b + 1), pix, QRectF(0, v0 * ph, pw, (v1 - v0) * ph))
        p.end()


class Animator(QObject):
    """Satu animasi sekaligus.

    1. Gambar DWM jendela ditaruh di posisi aslinya (satu frame) lalu diambil dari layar.
    2. Animasi digambar dari gambar itu di satu kanvas tembus pandang, tiap frame menunggu
       komposisi DWM (DwmFlush) supaya geraknya rata dengan refresh layar.
    Kanvas dan jendela pengambil dibuat sekali dan dipakai ulang."""

    def __init__(self):
        super().__init__()
        self._strip = None
        self._overlay = None
        self._timer = QTimer(self, interval=1)
        self._timer.setTimerType(Qt.PreciseTimer)
        self._timer.timeout.connect(self._frame)
        self._job = None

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

    def start(self, hwnd: int, src: Rect, dst: Rect, effect: str) -> bool:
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
        w, h = src[2] - src[0], src[3] - src[1]
        strip.thumb.place((0, 0, w, h), (0, 0, sw, sh))
        winapi.move_windows([(int(strip.winId()), src[0], src[1], w, h)])
        self._job = {"src": src, "dst": dst, "effect": effect, "ms": DURATION_MS[effect]}
        # Ambil gambarnya setelah DWM menggambar thumbnail itu di layar.
        QTimer.singleShot(0, self._capture)
        return True

    def _capture(self):
        job = self._job
        if job is None:
            return
        from PySide6.QtCore import QPoint
        from PySide6.QtGui import QGuiApplication
        winapi.dwm_flush()
        winapi.dwm_flush()
        src, dst = job["src"], job["dst"]
        k0 = (QGuiApplication.primaryScreen().devicePixelRatio() or 1.0)
        center = QPoint(round((src[0] + src[2]) / 2 / k0), round((src[1] + src[3]) / 2 / k0))
        screen = QGuiApplication.screenAt(center) or QGuiApplication.primaryScreen()
        k = screen.devicePixelRatio() or 1.0
        g = screen.geometry()                     # grabWindow(0, ...) memakai koordinat layar itu
        pix = screen.grabWindow(0, round(src[0] / k) - g.x(), round(src[1] / k) - g.y(),
                                round((src[2] - src[0]) / k), round((src[3] - src[1]) / k))
        if pix.isNull() or pix.width() < 8 or pix.height() < 8:
            log.info("gambar jendela tidak bisa diambil; animasi dilewati")
            self.stop()
            return
        pix, src = tidy_capture(pix, src)
        job["src"] = src
        ov = self._overlay
        ov.pix, ov.job, ov.t, ov.scale = pix, job, 0.0, k
        left, top = min(src[0], dst[0]), min(src[1], dst[1])
        right, bottom = max(src[2], dst[2]), max(src[3], dst[3]) + 2
        ov.origin = (left, top)
        ov.setGeometry(QRect(round(left / k), round(top / k), round((right - left) / k) + 1,
                             round((bottom - top) / k) + 1))
        ov.repaint()                              # frame 0 = jendela utuh, baru pengambil disimpan
        self._park_strip()
        job["t0"] = time.monotonic()
        self._timer.start()

    def _frame(self):
        job = self._job
        if job is None or "t0" not in job:
            return
        t = (time.monotonic() - job["t0"]) * 1000 / job["ms"]
        if t >= 1.0:
            self.stop()
            return
        self._overlay.t = t
        self._overlay.repaint()
        winapi.dwm_flush()                        # satu frame per komposisi layar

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
        ov = self._overlay
        if ov is not None and ov.job is not None:
            ov.job, ov.pix = None, None
            ov.setGeometry(QRect(OFFSCREEN, OFFSCREEN, 1, 1))
            ov.repaint()
        self._job = None

    def close(self):
        self.stop()
        for w in (self._strip, self._overlay):
            if w is not None:
                w.close()
                w.deleteLater()
        self._strip = self._overlay = None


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
            src = winapi.restored_rect(hwnd)
            if dst is None or src is None:
                return
            self.animator.start(hwnd, src, dst, effect)
        except Exception:
            log.exception("animasi minimalkan gagal")

    def close(self):
        self.animator.close()
        if self._hook:
            winapi.unhook_win_event(self._hook)
            self._hook = None
