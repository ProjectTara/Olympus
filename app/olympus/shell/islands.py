"""Taskbar pengganti: tiga pulau mengambang di bawah layar.

  kiri   : Mulai (tombol Win), Cari (Win+S)
  tengah : aplikasi tersemat + aplikasi yang sedang terbuka (titik = terbuka,
           garis = lebih dari satu jendela, terang = jendela aktif)
  kanan  : ^ (taskbar asli sementara, untuk ikon tray aplikasi lain), jaringan,
           VPN, volume, baterai, jam & tanggal

Klik status membuka Pengaturan cepat Windows (Win+A); klik jam membuka
notifikasi & kalender (Win+N); gulir di atas status mengubah volume.

Jendela ini selebar layar dan setinggi RESERVE, didaftarkan sebagai AppBar
bawah (memesan ruang). Bagian di luar pulau dibuang dengan setMask, jadi
klik di celah antar pulau tembus ke desktop.
"""
from __future__ import annotations

import itertools
import logging
from dataclasses import dataclass
from datetime import datetime

import math
import time
import weakref

from PySide6.QtCore import QFileInfo, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import (QColor, QCursor, QFontMetrics, QGuiApplication, QPainter, QPainterPath, QPen,
                           QPixmap, QRegion)
from PySide6.QtWidgets import QApplication, QFileIconProvider, QToolTip, QWidget

from .. import background
from ..notch import avoid
from ..notch.clock import format_clock
from ..notch.paint import FG, FG_DIM, font, paint_icon
from ..sysinfo import info
from . import appnames, iconloader, launching, winapi
from .sharp import pixel_size, sharp_pixmap
from .model import AppEntry, StableOrder, build_entries, click_action, is_helper, owner_by_folder
from .pins import PinStore
from ..ui import backdrop, theme
from ..ui.menustyle import StyledMenu
from ..ui.motion import ENTER_MS, HOVER_MS, REFLOW_MS, Tweens

log = logging.getLogger("olympus.shell.islands")

MARGIN = 8             # jarak pulau ke tepi bawah layar
TOP_GAP = 2            # jarak pulau ke jendela maksimal di atasnya (dulu 8: wallpaper terlihat)
GAP = 12
PAD = 9
ICON_SRC = 96          # ukuran sumber ikon (tajam sampai skala 300%)
HOTKEY_ID = 0x0B1
BG = QColor(22, 24, 36, 235)
STRIP = 2              # sisa pulau yang tersembunyi otomatis: garis 2 px di tepi bawah
HIDE_AFTER_S = 0.7     # kursor meninggalkan pulau selama ini: turun lagi
_SERIAL = itertools.count(1)


@dataclass(frozen=True)
class Metrics:
    """Ukuran taskbar (pengaturan "Ukuran taskbar")."""
    h: int          # tinggi pulau
    icon: int       # ikon aplikasi
    slot: int       # lebar slot ikon
    min_slot: int   # slot tersempit saat aplikasi banyak
    btn: int        # tombol Mulai / Cari
    font: float     # skala teks jam dan status

    @property
    def reserve(self) -> int:     # ruang yang dipesan di bawah layar
        return self.h + MARGIN + TOP_GAP

    @property
    def left_w(self) -> int:
        return PAD * 2 + self.btn * 2 + 6


SIZES = {
    "kecil": Metrics(h=44, icon=24, slot=36, min_slot=28, btn=32, font=0.85),
    "sedang": Metrics(h=54, icon=32, slot=46, min_slot=34, btn=40, font=1.0),
    "besar": Metrics(h=64, icon=40, slot=56, min_slot=42, btn=48, font=1.15),
}
_M = SIZES["sedang"]
ISLAND_H, ICON, SLOT, MIN_SLOT = _M.h, _M.icon, _M.slot, _M.min_slot   # ukuran bawaan
RESERVE, LEFT_W = _M.reserve, _M.left_w


@dataclass
class Layout:
    left: QRect
    center: QRect
    right: QRect
    slots: list[QRect]


def compute_layout(width: int, n_apps: int, right_w: int, m: Metrics = _M,
                   align: str = "tengah") -> Layout:
    """Posisi tiga pulau (koordinat jendela). Slot ikon menyempit kalau aplikasi banyak.
    align "tengah": ketiga pulau di tengah; "kiri": Mulai + aplikasi di kiri, status di kanan."""
    y = m.reserve - MARGIN - m.h
    avail = width - 2 * MARGIN - m.left_w - right_w - 2 * GAP - 2 * PAD
    slot = m.slot if n_apps * m.slot <= avail else max(m.min_slot, avail // max(1, n_apps))
    center_w = PAD * 2 + max(1, n_apps) * slot
    total = m.left_w + GAP + center_w + GAP + right_w
    x0 = MARGIN if align == "kiri" else max(MARGIN, (width - total) // 2)
    left = QRect(x0, y, m.left_w, m.h)
    center = QRect(left.right() + 1 + GAP, y, center_w, m.h)
    rx = center.right() + 1 + GAP
    if align == "kiri":
        rx = max(rx, width - MARGIN - right_w)
    right = QRect(rx, y, right_w, m.h)
    slots = [QRect(center.x() + PAD + i * slot, y, slot, m.h) for i in range(n_apps)]
    return Layout(left, center, right, slots)


def letter_icon(name: str) -> QPixmap:
    """Ikon cadangan: huruf pertama nama aplikasi di kotak berwarna."""
    palette = ["#4f6bff", "#22b38a", "#f0b429", "#ff4f8b", "#7a5cff", "#1a9fd6", "#ff8a5c"]
    color = QColor(palette[sum(map(ord, name or "?")) % len(palette)])
    s = ICON_SRC
    pm = QPixmap(s, s)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    p.drawRoundedRect(QRectF(0, 0, s, s), s * 0.24, s * 0.24)
    p.setPen(QColor("#ffffff"))
    p.setFont(font(33, bold=True))
    p.drawText(QRectF(0, 0, s, s), Qt.AlignCenter, (name or "?")[:1].upper())
    p.end()
    return pm


def read_status() -> dict:
    """Dipanggil di thread latar."""
    return {"online": info.primary_ip() is not None,
            "vpn": bool(info.vpn_interfaces(info.interface_stats())),
            "battery": info.battery()}


def resolve_lnk(path: str) -> str:
    if path.lower().endswith(".lnk"):
        return QFileInfo(path).symLinkTarget()
    return ""


POLL_FALLBACK_MS = 1500   # cadangan (mis. jendela diminimalkan tanpa pesan shell)
POLL_NO_HOOK_MS = 600
# HSHELL_WINDOWCREATED, DESTROYED, ACTIVATED, GETMINRECT (minimal/pulih), REDRAW (judul),
# WINDOWREPLACED, MONITORCHANGED, RUDEAPPACTIVATED, FLASH
SHELL_REFRESH_CODES = {1, 2, 4, 5, 6, 13, 16, 0x8004, 0x8006}
ATTENTION = "#ffa028"          # oranye "minta perhatian" (tetap, tidak ikut aksen)


class IslandsWindow(QWidget):
    emergency = Signal()           # Ctrl+Alt+Shift+T
    explorer_restarted = Signal()  # pesan TaskbarCreated: Explorer dimulai ulang
    peek_requested = Signal()   # tombol ^ diklik; status dipegang ShellManager
    start_requested = Signal(QPoint, object)   # titik jangkar (global), layar
    settings_requested = Signal(QPoint)        # klik kanan pulau kanan: menu Taskbar Olympus
    control_requested = Signal(QPoint, object, dict)   # klik Wi-Fi/volume/baterai: Pusat Kontrol
    icon_change_requested = Signal(str, str)   # kunci aplikasi, nama: Ganti ikon…
    icon_reset_requested = Signal(str)         # kunci aplikasi: Kembalikan ikon asli
    message = Signal(str)                      # pesan untuk pengguna (mis. pin gagal dibuka)

    def __init__(self, screen, pins: PinStore, api=winapi, state_dir=None, hotkey: bool = True,
                 custom=None, size: str = "sedang", align: str = "tengah", autohide: bool = False,
                 seconds: bool = False, glass: bool = False):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.setWindowTitle("Olympus Taskbar")
        self.screen_ = screen
        self.pins = pins
        self.api = api
        self.state_dir = state_dir
        self.hotkey = hotkey              # pintasan darurat hanya bisa didaftarkan sekali
        self.glass = glass                # kaca buram diminta (Pengaturan > Tampilan)
        self._glass_on = False            # dan benar-benar diterima Windows
        self.entries: list[AppEntry] = []
        self.fg = 0
        self.layout_: Layout | None = None
        self.hover: tuple[str, int] | None = None
        self.peeking = False
        self.status = {"online": True, "vpn": False, "battery": None}
        self._icons: dict[str, QPixmap] = {}       # ikon sumber (besar) per aplikasi
        self._sharp: dict[tuple, QPixmap] = {}      # ikon jadi per (aplikasi, piksel)
        self.custom = custom                        # ikon pilihan pengguna (CustomIcons)
        self.m = SIZES.get(size, _M)
        self.align = align
        self.autohide = autohide
        self.seconds = seconds
        self.hold = lambda: False                   # manager: jangan turun (Menu Mulai terbuka, dst.)
        self._hidden_k = 0.0                        # 0 tampil penuh, 1 tersembunyi (garis 2 px)
        self._inside_at = time.monotonic()
        self._anim = QVariantAnimation(self, duration=160)
        self._anim.valueChanged.connect(self._set_hidden_k)
        # Gerak halus: hover ikon, ikon baru tumbuh, pulau bergeser saat isinya berubah.
        self.tw = Tweens(self._tween_frame, self)
        self._known: set[str] = set()                # aplikasi yang sudah pernah tampil
        # Seret untuk mengurutkan pin: tekan di ikon tersemat lalu geser lebih dari DRAG_PX.
        self._press: tuple[QPoint, int] | None = None
        self._drag: dict | None = None               # {"i": indeks, "target": slot, "x": kursor}
        self._ah_timer = QTimer(self, interval=120)
        self._ah_timer.timeout.connect(self._autohide_tick)
        self._provider = QFileIconProvider()
        self._loader = iconloader.shared()
        self._loader.ready.connect(self._icon_ready)
        self._waiting: set[str] = set()
        self._sig = None
        self._status_key = f"status-pulau-{next(_SERIAL)}"   # unik (id() bisa dipakai ulang)
        self.appbar = None
        self.preview = None
        self._taskbar_created = winapi.register_window_message("TaskbarCreated") if winapi.IS_WINDOWS else -1
        # Aplikasi minta perhatian (HSHELL_FLASH): ikonnya berdenyut sampai jendelanya dibuka.
        self._shell_msg = 0
        self.flashing: set[int] = set()
        self._unmatched_flash: set[int] = set()
        self._order = StableOrder()                # ikon/jendela tidak melompat saat fokus pindah
        IslandsWindow._all.add(self)                # untuk animasi minimalkan antar-monitor
        self.minimize_effect = "scale"             # "bawaan": Explorer yang menjawab GETMINRECT
        self.restorer = None                       # hwnd -> True kalau animasi buka kembali jalan
        self._seq = next(IslandsWindow._counter)    # kedipan tanpa ikon, sudah dicatat di log
        self._pulse = QTimer(self, interval=33)
        self._pulse.timeout.connect(self._pulse_tick)

        # Daftar jendela dibaca ulang saat Windows memberi tahu (pesan shell: jendela dibuat,
        # ditutup, aktif, judul berubah). Pembacaan berkala hanya cadangan; lebih rapat kalau
        # pesan shell tidak tersedia.
        self._poll = QTimer(self, interval=POLL_FALLBACK_MS)
        self._poll.timeout.connect(self.refresh)
        self._soon = QTimer(self, singleShot=True, interval=60)
        self._soon.timeout.connect(self.refresh)
        self._status_timer = QTimer(self, interval=5000)
        self._status_timer.timeout.connect(self.refresh_status)
        self._clock = QTimer(self, interval=1000 if seconds else 15_000)
        self._clock.timeout.connect(self.update)
        self._hover_timer = QTimer(self, singleShot=True, interval=450)
        self._hover_timer.timeout.connect(self._open_preview)
        # Pratinjau ditutup kalau kursor tidak lagi di ikon berjendela atau di pratinjau itu.
        self._preview_leave = QTimer(self, singleShot=True, interval=300)
        self._preview_leave.timeout.connect(self._preview_leave_check)
        screen.geometryChanged.connect(lambda _g: self._place())

    # ------------------------------------------------------------ siklus hidup
    def start(self):
        self._place()
        self.refresh_status()
        self.refresh(force=True)
        self.show()
        if winapi.IS_WINDOWS:
            from .appbar import AppBar
            hwnd = int(self.winId())
            self.appbar = AppBar(hwnd, winapi.ABE_BOTTOM,
                                 lambda: round(self.m.reserve * self.screen_.devicePixelRatio()),
                                 lambda: avoid.monitor_rect(hwnd), self.state_dir,
                                 on_fullscreen=self._on_fullscreen)
            if not self.autohide:
                self.appbar.register()
            self._shell_msg = winapi.register_shell_hook(hwnd)
            if not self._shell_msg:
                log.warning("pesan shell tidak bisa didaftarkan; daftar jendela dibaca tiap %d ms",
                            POLL_NO_HOOK_MS)
                self._poll.setInterval(POLL_NO_HOOK_MS)
            if self.hotkey and not self.api.register_hotkey(hwnd, HOTKEY_ID, winapi.MOD_CONTROL | winapi.MOD_ALT
                                            | winapi.MOD_SHIFT, winapi.KEY_T):
                log.warning("pintasan darurat Ctrl+Alt+Shift+T gagal didaftarkan")
        self._apply_glass()
        for t in (self._poll, self._status_timer, self._clock):
            t.start()
        if self.autohide:
            self._ah_timer.start()

    def shutdown(self):
        for t in (self._poll, self._status_timer, self._clock, self._hover_timer, self._ah_timer,
                  self._preview_leave, self._pulse):
            t.stop()
        if self._shell_msg:
            winapi.unregister_shell_hook(int(self.winId()))
            self._shell_msg = 0
        self._anim.stop()
        self._close_preview()
        if self.appbar is not None:
            self.appbar.remove()
            self.appbar = None
        if winapi.IS_WINDOWS and self.hotkey:
            self.api.unregister_hotkey(int(self.winId()), HOTKEY_ID)
        self.hide()

    def _place(self):
        geo = self.screen_.geometry()
        res = self.m.reserve
        drop = round(self._hidden_k * (res - STRIP)) if self.autohide else 0
        self.setGeometry(geo.x(), geo.y() + geo.height() - res + drop, geo.width(), res)
        if self.appbar is not None and not self.autohide:
            self.appbar.place()
        self._relayout()

    # ------------------------------------------------------------ tampilan (pengaturan)
    def _apply_glass(self):
        want = self.glass and winapi.IS_WINDOWS and self.isVisible()
        if want or self._glass_on:
            self._glass_on = backdrop.set_acrylic(int(self.winId()), want) and want
        self._apply_mask()
        self.update()

    def set_look(self, size: str, align: str, autohide: bool, seconds: bool, glass: bool = False):
        """Ukuran, posisi ikon, sembunyi otomatis, jam detik, kaca buram; berlaku langsung."""
        if glass != self.glass:
            self.glass = glass
            self._apply_glass()
        m = SIZES.get(size, _M)
        if m != self.m:
            self.m = m
            self._sharp.clear()
        self.align = align
        if seconds != self.seconds:
            self.seconds = seconds
            self._clock.setInterval(1000 if seconds else 15_000)
        if autohide != self.autohide:
            self.autohide = autohide
            self._anim.stop()
            self._hidden_k = 0.0
            self._inside_at = time.monotonic()
            if autohide:
                if self.appbar is not None:
                    self.appbar.remove()          # tidak memesan ruang: jendela memakai layar penuh
                self._ah_timer.start()
            else:
                self._ah_timer.stop()
                if self.appbar is not None:
                    self.appbar.register()
        self._place()

    @property
    def hidden(self) -> bool:
        return self.autohide and self._hidden_k >= 0.999

    def _set_hidden_k(self, k):
        self._hidden_k = float(k)
        self._place()

    def _slide(self, hide: bool):
        target = 1.0 if hide else 0.0
        if self._anim.state() == QVariantAnimation.Running and self._anim.endValue() == target:
            return
        if self._hidden_k == target:
            return
        self._anim.stop()
        self._anim.setStartValue(self._hidden_k)
        self._anim.setEndValue(target)
        self._anim.start()

    def _cursor_inside(self, pos: QPoint) -> bool:
        if self.layout_ is None:
            return False
        local = self.mapFromGlobal(pos)
        return any(r.adjusted(-6, -6, 6, 6).contains(local)
                   for r in (self.layout_.left, self.layout_.center, self.layout_.right))

    def _autohide_tick(self, now: float | None = None, pos: QPoint | None = None):
        """Sembunyi otomatis: muncul saat kursor di tepi bawah monitor ini, turun lagi
        HIDE_AFTER_S setelah kursor pergi (kecuali menu, pratinjau, atau Menu Mulai terbuka)."""
        if not self.autohide:
            return
        now = time.monotonic() if now is None else now
        pos = QCursor.pos() if pos is None else pos
        geo = self.screen_.geometry()
        at_edge = geo.left() <= pos.x() <= geo.right() and geo.bottom() - 1 <= pos.y() <= geo.bottom() + 1
        busy = (self._cursor_inside(pos) or self.hold() or self.preview is not None
                or QApplication.activePopupWidget() is not None)
        if busy or (at_edge and self._hidden_k > 0):
            self._inside_at = now
        if at_edge and self._hidden_k > 0:
            self._slide(False)
        elif not busy and now - self._inside_at > HIDE_AFTER_S:
            self._slide(True)

    def _on_fullscreen(self, on: bool):
        self.setVisible(not on)

    # ------------------------------------------------------------ data
    def refresh(self, force: bool = False):
        if self._drag is not None and not force:
            return                                   # sedang menyeret: urutan jangan berubah
        try:
            windows = self.api.list_windows()
            fg = self.api.foreground()
        except Exception:
            log.exception("membaca jendela gagal")
            return
        try:
            self.pins.sync_windows_pins()
        except OSError:
            pass
        real = self.api is winapi and winapi.IS_WINDOWS
        names = appnames.names() if real else {}
        owners = dict(getattr(self.api, "helper_owners", None) or {})
        if real:
            # Pin lama ke exe pembantu saat aplikasinya tertutup: cari induk lewat folder.
            for pin in self.pins.pins:
                exe = pin.target or pin.path
                if is_helper(exe) and exe.lower() not in owners:
                    owner = owner_by_folder(exe, appnames.app_paths())
                    if owner:
                        owners[exe.lower()] = owner
        if owners:
            self.pins.retarget_helpers(owners, names)
        entries = self._order.apply(build_entries(self.pins.pins, windows, names))
        sig = (tuple((e.key, e.name, tuple((w.hwnd, w.title, w.minimized) for w in e.windows))
                     for e in entries), fg)
        if winapi.IS_WINDOWS and self.isVisible() == avoid.foreground_fullscreen(int(self.winId())):
            self.setVisible(not self.isVisible())
        if sig == self._sig and not force:
            return
        self._sig = sig
        self.entries, self.fg = entries, fg
        if self.flashing:
            alive = {w.hwnd for w in windows}
            gone = {h for h in self.flashing if h not in alive or h == fg}
            if gone:
                self.flashing -= gone
                self._update_pulse()
        self._relayout()

    def refresh_status(self):
        # IP/VPN/baterai dibaca di thread latar (socket dan psutil bisa lambat saat jaringan
        # berganti). Tidak ditumpuk: pembacaan berikutnya menunggu yang sebelumnya selesai.
        background.run(read_status, done=self._status_ready, key=self._status_key,
                       what="status pulau")

    def _status_ready(self, status):
        if status != self.status:
            self.status = status
            self._relayout()

    def icon_for(self, entry: AppEntry) -> QPixmap:
        """Ikon tajam: diambil besar (ICON_SRC px) dari shell Windows di thread latar lalu
        diperkecil halus, supaya tidak pecah di layar 125%/150% dan pulau tidak pernah
        menunggu shell. Ikon dari exe tujuan, atau dari .lnk lewat shell (tanpa panah)."""
        if entry.key in self._icons:
            return self._icons[entry.key]
        custom = self.custom.image(entry.key) if self.custom is not None else None
        if custom is not None:
            pm = QPixmap.fromImage(custom)
            self._icons[entry.key] = pm
            return pm
        path = (entry.pin.target if entry.pin else "") or entry.exe or (entry.pin.path if entry.pin else "")
        img = self._loader.get(path) if path else None
        if img is ...:
            self._loader.request(path)
            self._waiting.add(path)
            return letter_icon(entry.name)           # sementara; tidak disimpan
        if img is not None:
            pm = QPixmap.fromImage(img)
        elif path and not path.startswith(("\\\\", "shell:")) and not path.lower().endswith(".lnk"):
            pm = self._provider.icon(QFileInfo(path)).pixmap(QSize(ICON_SRC, ICON_SRC))
        else:
            pm = QPixmap()
        if pm.isNull():
            pm = letter_icon(entry.name)
        self._icons[entry.key] = pm
        return pm

    def sharp_icon(self, entry: AppEntry, logical: float) -> QPixmap:
        """Ikon jadi, diperkecil sekali tepat ke ukuran piksel layar (lihat sharp.py)."""
        dpr = self.devicePixelRatioF()
        key = (entry.key, pixel_size(logical, dpr))
        pm = self._sharp.get(key)
        if pm is None:
            src = self.icon_for(entry)
            pm = sharp_pixmap(src, logical, dpr)
            if entry.key in self._icons:              # ikon huruf sementara tidak disimpan
                self._sharp[key] = pm
        return pm

    def forget_icon(self, key: str | None = None):
        """Ikon pilihan berubah: muat ulang (semua, atau satu aplikasi)."""
        if key is None:
            self._icons.clear()
            self._sharp.clear()
        else:
            self._icons.pop(key, None)
            for k in [k for k in self._sharp if k[0] == key]:
                del self._sharp[k]
        self.update()

    def _icon_ready(self, path: str):
        if path in self._waiting:
            self._waiting.discard(path)
            self.update()

    # ------------------------------------------------------------ geometri
    def _clock_width(self) -> int:
        fm = QFontMetrics(font(10 * self.m.font, bold=True))
        return fm.horizontalAdvance("00.00.00" if self.seconds else "00.00") + 8

    def _right_width(self) -> int:
        fm2 = QFontMetrics(font(9 * self.m.font))
        batt = fm2.horizontalAdvance("100%") + 6 if self.status.get("battery") else 0
        icons = 22 * (3 if self.status.get("vpn") else 2)
        return PAD * 2 + 26 + 8 + icons + batt + 10 + self._clock_width()

    def _relayout(self):
        old = self.layout_
        self.layout_ = compute_layout(self.width(), len(self.entries), self._right_width(), self.m,
                                      self.align)
        keys = {e.key for e in self.entries}
        if self._known:
            for k in keys - self._known:            # aplikasi baru: tumbuh dari kecil
                self.tw.jump("a:" + k, 0.0)
        self._known |= keys
        self.tw.forget({n for n in self.tw._v if not n.startswith(("a:", "x:", "h:", "d:"))
                        or n[2:] in keys})
        # Selama pulau bergeser, mask mencakup posisi lama dan baru (supaya tidak terpotong).
        self._apply_mask(old if old is not None and theme.animations_enabled() else None)
        self.update()

    def _apply_mask(self, also: Layout | None = None):
        if self.layout_ is None:
            return
        if self.autohide and self._hidden_k >= 0.999:
            region = QRegion(QRect(0, 0, self.width(), STRIP))   # garis pemicu di tepi bawah
        else:
            region = QRegion()
            for lay in (self.layout_, also):
                if lay is None:
                    continue
                for r in (lay.left, lay.center, lay.right):
                    if self._glass_on:
                        # kaca buram mengikuti mask: bersudut bulat seperti pulaunya
                        path = QPainterPath()
                        path.addRoundedRect(QRectF(r), 18, 18)
                        region = region.united(QRegion(path.toFillPolygon().toPolygon()))
                    else:
                        region = region.united(QRegion(r, QRegion.Rectangle))
        self.setMask(region)

    def _tween_frame(self):
        self.update()
        if not self.tw.moving():
            self._apply_mask()

    def _status_rects(self):
        r = self.layout_.right
        caret = QRect(r.x() + PAD, r.y(), 26, r.height())
        status = QRect(caret.right() + 8, r.y(), r.width() - PAD * 2 - 26 - 8 - 0, r.height())
        clock_w = self._clock_width()
        clock = QRect(r.right() - PAD - clock_w + 1, r.y(), clock_w, r.height())
        status.setRight(clock.left() - 10)
        return caret, status, clock

    def hit(self, pos: QPoint) -> tuple[str, int] | None:
        if self.layout_ is None:
            return None
        lay = self.layout_
        if lay.left.contains(pos):
            return ("start", 0) if pos.x() < lay.left.x() + PAD + self.m.btn + 3 else ("search", 0)
        for i, slot in enumerate(lay.slots):
            if slot.contains(pos):
                return ("app", i)
        if lay.right.contains(pos):
            caret, status, clock = self._status_rects()
            if caret.contains(pos):
                return ("caret", 0)
            if clock.contains(pos):
                return ("clock", 0)
            return ("status", 0)
        return None

    # ------------------------------------------------------------ seret untuk urutkan
    DRAG_PX = 6

    def pinned_count(self) -> int:
        return sum(1 for e in self.entries if e.pin is not None)

    def display_order(self) -> list[int]:
        """Urutan tampil: indeks entri per slot. Saat menyeret, ikon pindah ke slot tujuan."""
        order = list(range(len(self.entries)))
        if self._drag is not None:
            order.remove(self._drag["i"])
            order.insert(self._drag["target"], self._drag["i"])
        return order

    def _drag_target(self, x: float) -> int:
        n = self.pinned_count()
        slots = self.layout_.slots[:n]
        return min(range(len(slots)), key=lambda k: abs(slots[k].center().x() - x)) if slots else 0

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            h = self.hit(e.position().toPoint())
            if h and h[0] == "app" and self.entries[h[1]].pin is not None and self.pinned_count() > 1:
                self._press = (e.position().toPoint(), h[1])

    def _drag_move(self, e) -> bool:
        """True kalau gerakan ini milik seret (jangan proses hover/pratinjau)."""
        if self._press is None or not (e.buttons() & Qt.LeftButton):
            return False
        pos = e.position().toPoint()
        if self._drag is None:
            if (pos - self._press[0]).manhattanLength() < self.DRAG_PX:
                return False
            self._drag = {"i": self._press[1], "target": self._press[1], "x": float(pos.x())}
            self._hover_timer.stop()
            self._close_preview()
            QToolTip.hideText()
            self.hover = None
        self._drag["x"] = float(pos.x())
        self._drag["target"] = self._drag_target(pos.x())
        self.update()
        return True

    def _drag_end(self) -> bool:
        self._press = None
        d, self._drag = self._drag, None
        if d is None:
            return False
        if d["target"] != d["i"]:
            key = self.entries[d["i"]].key
            self.pins.move(key, d["target"])
            log.info("pin %s dipindah ke posisi %d", self.entries[d["i"]].name, d["target"] + 1)
            self.refresh(force=True)
        self.update()
        return True

    # ------------------------------------------------------------ mouse
    def mouseMoveEvent(self, e):
        if self._drag_move(e):
            return
        h = self.hit(e.position().toPoint())
        if h != self.hover:
            self.hover = h
            self._hover_timer.stop()
            if h and h[0] == "app":
                entry = self.entries[h[1]]
                if self.preview is not None:
                    # Pratinjau sudah terbuka: langsung pindah ke ikon ini, atau tutup kalau
                    # aplikasinya tidak punya jendela (tidak menempel di ikon sebelumnya).
                    if entry.windows:
                        if self.preview.entry.key != entry.key:
                            self._open_preview(h[1])
                        self.preview.keep()
                    else:
                        self._close_preview()
                else:
                    self._hover_timer.start()
                if not entry.running:
                    QToolTip.showText(e.globalPosition().toPoint(), entry.name, self)
            else:
                if self.preview is not None:
                    self._preview_leave.start()
                if h and h[0] in self.TOOLTIPS:
                    QToolTip.showText(e.globalPosition().toPoint(), self.TOOLTIPS[h[0]], self)
                else:
                    QToolTip.hideText()
            self.update()

    def leaveEvent(self, e):
        self.hover = None
        self._hover_timer.stop()
        if self.preview is not None:
            self._preview_leave.start()             # beri waktu kursor naik ke pratinjau
        self.update()

    def _preview_leave_check(self):
        if self.preview is None:
            return
        if self.preview.geometry().contains(QCursor.pos()):
            return                                  # di pratinjau: pratinjau yang mengurus
        if self.hover and self.hover[0] == "app" and self.entries[self.hover[1]].key == self.preview.entry.key:
            return
        self._close_preview()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self._drag_end():
            return                                   # selesai menyeret: bukan klik
        h = self.hit(e.position().toPoint())
        if h is None:
            return
        kind, i = h
        if e.button() == Qt.RightButton:
            if kind == "app":
                self._context_menu(self.entries[i], e.globalPosition().toPoint())
            elif kind in ("start", "search"):
                m = StyledMenu(self)
                m.addAction("Menu Start Windows", lambda: self.api.press(winapi.VK_LWIN))
                m.addAction("Cari di Windows (Win+S)", lambda: self.api.press(winapi.VK_LWIN, winapi.KEY_S))
                m.popup(e.globalPosition().toPoint())
            elif kind in ("caret", "status", "clock"):
                self.settings_requested.emit(e.globalPosition().toPoint())
            return
        if e.button() == Qt.MiddleButton and kind == "app":
            self._launch(self.entries[i])
            return
        if e.button() != Qt.LeftButton:
            return
        if kind in ("start", "search"):
            # Menu Mulai Olympus. Start Windows selalu memunculkan taskbar asli.
            self.start_requested.emit(self.start_anchor(), self.screen_)
        elif kind == "status":
            self.control_requested.emit(self.control_anchor(), self.screen_, dict(self.status))
        elif kind == "clock":
            self.api.press(winapi.VK_LWIN, winapi.KEY_N)
        elif kind == "caret":
            self.peek_requested.emit()
        elif kind == "app":
            self.app_clicked(i)

    def set_peek_visual(self, on: bool):
        """Tampilan tombol ^ (aktif/tidak). Sama di semua monitor."""
        if on != self.peeking:
            self.peeking = on
            self.update()

    def caret_native(self) -> tuple[int, int, int]:
        """(x tengah, y atas pulau, hwnd) tombol ^ dalam piksel fisik, untuk memindahkan
        jendela milik Explorer (yang memakai koordinat fisik, bukan koordinat Qt)."""
        caret, _status, _clock = self._status_rects()
        hwnd = int(self.winId())
        left, top, _r, _b = self.api.window_rect(hwnd)
        dpr = self.devicePixelRatioF()
        return (round(left + caret.center().x() * dpr), round(top + caret.top() * dpr), hwnd)

    def caret_point(self) -> QPoint:
        caret, _status, _clock = self._status_rects()
        return self.mapToGlobal(caret.center())

    def control_anchor(self) -> QPoint:
        """Pojok kanan atas pulau kanan (global), untuk Pusat Kontrol."""
        p = self.mapToGlobal(self.layout_.right.topRight())
        if self.autohide:
            p.setY(p.y() - round(self._hidden_k * (self.m.reserve - STRIP)))
        return p

    def start_anchor(self) -> QPoint:
        """Titik jangkar Menu Mulai, dihitung dari posisi pulau saat TAMPIL (juga saat pulau
        sedang tersembunyi otomatis dan baru akan naik)."""
        p = self.mapToGlobal(self.layout_.left.topLeft())
        if self.autohide:
            p.setY(p.y() - round(self._hidden_k * (self.m.reserve - STRIP)))
        return p

    def reveal(self):
        """Naikkan pulau yang tersembunyi otomatis (mis. Menu Mulai dibuka lewat tombol Win)."""
        if self.autohide:
            self._inside_at = time.monotonic()
            self._slide(False)

    def is_primary(self) -> bool:
        return self.screen_ is QGuiApplication.primaryScreen()

    TOOLTIPS = {"start": "Mulai (klik kanan: Start Windows)", "search": "Cari aplikasi",
                "caret": "Ikon tray aplikasi lain (taskbar Windows sementara, di monitor utama)",
                "status": "Pusat Kontrol · gulir: volume",
                "clock": "Notifikasi & kalender (Win+N)"}

    def wheelEvent(self, e):
        h = self.hit(e.position().toPoint())
        if h and h[0] in ("status", "clock"):
            vk = winapi.VK_VOLUME_UP if e.angleDelta().y() > 0 else winapi.VK_VOLUME_DOWN
            self.api.press(vk)

    def app_clicked(self, i: int):
        entry = self.entries[i]
        action, hwnd = click_action(entry, self.fg)
        if action == "launch":
            self._launch(entry)
        elif action == "activate":
            self.restore_or_activate(hwnd)
        elif action == "minimize":
            self.api.minimize(hwnd)
        elif action == "choose":
            self._open_preview(i)
        QTimer.singleShot(150, lambda: self.refresh(force=True))

    def restore_or_activate(self, hwnd: int):
        """Jendela yang diminimalkan dibuka dengan animasi dibalik kalau bisa (minimize.py);
        selain itu langsung dibawa ke depan."""
        if self.restorer is not None and self.restorer(hwnd):
            return
        self.api.activate(hwnd)

    def _launch(self, entry: AppEntry):
        path = (entry.pin.path if entry.pin else "") or entry.exe
        if not path:
            return
        # os.startfile bisa tertahan (pintasan ke drive jaringan): di thread latar. Exe aplikasi
        # Store dibuka lewat shell:AppsFolder (lihat launching.py); gagal = pesan ke pengguna.
        name = entry.name
        background.run(launching.open_app, path, self.api.launch, what=f"buka {path}",
                       done=lambda used: self._launched(path, used),
                       failed=lambda e: self.message.emit(launching.failure_text(name, e)))

    def _launched(self, path: str, used: str):
        """Pin aplikasi Store disimpan dalam bentuk shell:AppsFolder: update tidak memutusnya."""
        if used != path and self.pins.replace_path(path, used):
            log.info("pin %s diperbarui ke %s", path, used)
            self.refresh(force=True)

    def _context_menu(self, entry: AppEntry, pos: QPoint):
        m = StyledMenu(self)
        title = m.addAction(entry.name)
        title.setEnabled(False)
        m.addSeparator()
        if entry.exe or entry.pin:
            m.addAction("Buka jendela baru", lambda: self._launch(entry))
        if entry.pin is not None:
            m.addAction("Lepas sematan", lambda: (self.pins.unpin(entry.key), self.refresh(force=True)))
        elif entry.exe:
            m.addAction("Sematkan", lambda: (self.pins.pin(entry.exe, entry.name), self.refresh(force=True)))
        if not entry.key.startswith("hwnd:"):
            m.addSeparator()
            m.addAction("Ganti ikon…", lambda: self.icon_change_requested.emit(entry.key, entry.name))
            reset = m.addAction("Kembalikan ikon asli", lambda: self.icon_reset_requested.emit(entry.key))
            reset.setEnabled(self.custom is not None and self.custom.has(entry.key))
        if entry.windows:
            m.addSeparator()
            label = "Tutup jendela" if len(entry.windows) == 1 else f"Tutup {len(entry.windows)} jendela"
            m.addAction(label, lambda: self.close_windows([w.hwnd for w in entry.windows], entry.name))
        m.popup(pos)

    # ------------------------------------------------------------ pratinjau
    def _open_preview(self, index: int | None = None):
        if index is None:
            if not self.hover or self.hover[0] != "app":
                return
            index = self.hover[1]
        if index >= len(self.entries) or not self.entries[index].windows:
            return
        from .preview import PreviewPopup
        self._close_preview()
        slot = self.layout_.slots[index]
        anchor = self.mapToGlobal(QPoint(slot.center().x(), slot.top()))
        self.preview = PreviewPopup(self.entries[index], self.api, anchor, self.screen_)
        self.preview.activate = self.restore_or_activate
        self.preview.closed.connect(self._preview_closed)
        name = self.entries[index].name
        self.preview.close_requested.connect(lambda h, t, n=name: self.close_windows([h], n))
        self.preview.motion.show_at(self.preview.pos())

    CLOSE_CHECK_MS = 1500

    def close_windows(self, hwnds: list[int], name: str):
        """Minta jendela menutup, lalu periksa: jendela aplikasi administrator tidak bisa
        ditutup proses biasa (Windows membuang pesannya tanpa galat), jadi beri tahu pengguna."""
        for h in hwnds:
            self.api.close_window(h)
        QTimer.singleShot(self.CLOSE_CHECK_MS, lambda: self._check_closed(hwnds, name))

    def _check_closed(self, hwnds: list[int], name: str):
        alive = [h for h in hwnds if getattr(self.api, "window_open", lambda _h: False)(h)]
        if not alive:
            return
        elevated = getattr(self.api, "is_elevated", lambda _h: False)(alive[0])
        if elevated is not False:
            text = (f"{name} berjalan sebagai administrator, jadi Windows tidak mengizinkan Olympus "
                    "menutupnya. Tutup dari jendelanya sendiri.")
        else:
            text = (f"{name} tidak menutup. Mungkin aplikasinya sedang menunggu jawaban "
                    "(simpan perubahan?) atau memilih tetap berjalan.")
        log.info("jendela %s tidak tertutup (administrator: %s)", name, elevated)
        self.message.emit(text)

    def _close_preview(self):
        if self.preview is not None:
            self.preview.close_popup()

    def _preview_closed(self):
        self.preview = None

    # ------------------------------------------------------------ native
    def nativeEvent(self, event_type, message):
        if winapi.IS_WINDOWS:
            if self.appbar is not None and self.appbar.handle_native(message):
                return True, 0
            msg = winapi.wt.MSG.from_address(int(message))
            if msg.message == winapi.WM_HOTKEY and msg.wParam == HOTKEY_ID:
                log.warning("pintasan darurat: taskbar asli dikembalikan")
                self.emergency.emit()
                return True, 0
            if msg.message == self._taskbar_created:
                self.explorer_restarted.emit()
            elif self._shell_msg and msg.message == self._shell_msg:
                if int(msg.wParam) == winapi.HSHELL_GETMINRECT and msg.lParam:
                    info = winapi.SHELLHOOKINFO.from_address(int(msg.lParam))
                    rect = self.min_rect(int(info.hwnd or 0))
                    if rect is not None:
                        from . import minimize          # posisi sebenarnya, sebelum dipindah
                        minimize.note_rect(int(info.hwnd or 0))
                    if rect is not None:
                        info.rc = winapi.wt.RECT(*rect)
                        return True, 1
                    return False, 0
                self.shell_event(int(msg.wParam), int(msg.lParam or 0))
        return False, 0

    # ------------------------------------------------------------ animasi minimalkan
    _all: "weakref.WeakSet[IslandsWindow]" = weakref.WeakSet()
    _counter = itertools.count()

    def _slot_of(self, hwnd: int) -> int:
        """Indeks ikon di pulau tengah untuk jendela ini (-1 kalau tidak ada)."""
        for i, e in enumerate(self.entries):
            if any(w.hwnd == hwnd for w in e.windows):
                return i
        target, _how = self._attention_target(hwnd) if hwnd else (0, "")
        return next((i for i, e in enumerate(self.entries)
                     if target and any(w.hwnd == target for w in e.windows)), -1)

    def _phys_rect(self, local: QRect) -> tuple[int, int, int, int]:
        """Kotak lokal pulau ke piksel fisik layar (yang dipakai Windows)."""
        l, t, _r, _b = winapi.window_rect(int(self.winId()))
        dpr = self.devicePixelRatioF()
        return (round(l + local.x() * dpr), round(t + local.y() * dpr),
                round(l + (local.x() + local.width()) * dpr),
                round(t + (local.y() + local.height()) * dpr))

    def _owns_monitor_of(self, hwnd: int) -> bool:
        ml, _mt, mr, _mb = winapi.monitor_rect(hwnd)
        l, _t, r, _b = winapi.window_rect(int(self.winId()))
        return mr > ml and ml <= (l + r) // 2 < mr

    def min_rect(self, hwnd: int) -> tuple[int, int, int, int] | None:
        """Tujuan animasi minimalkan/pulihkan: ikon aplikasinya di taskbar Olympus.

        Pulau di monitor jendela itu yang menjawab; kalau monitor itu tanpa pulau (pilihan
        "Utama saja"), pulau pertama yang menjawab. None = biarkan Windows/Explorer."""
        if self.minimize_effect == "bawaan":
            return None                               # animasi Windows ke tombol taskbar asli
        if not self.isVisible() or self.layout_ is None or not hwnd:
            return None
        live = [w for w in IslandsWindow._all if w.isVisible() and w.layout_ is not None]
        mine = self._owns_monitor_of(hwnd)
        if not mine:
            if any(w._owns_monitor_of(hwnd) for w in live):
                return None
            if live and min(live, key=lambda w: w._seq) is not self:
                return None                           # hanya satu pulau yang menjawab
        # Dijawab dari daftar yang ada (tanpa membaca ulang): Windows menunggu jawaban ini
        # sebelum animasi. Jendela yang belum terdaftar: tengah pulau ikon.
        i = self._slot_of(hwnd)
        lay = self.layout_
        local = lay.slots[i] if 0 <= i < len(lay.slots) else lay.center
        return self._phys_rect(local)

    # ------------------------------------------------------------ minta perhatian
    def shell_event(self, code: int, hwnd: int):
        if code in SHELL_REFRESH_CODES and not self._soon.isActive():
            self._soon.start()                       # beberapa pesan beruntun: satu pembacaan
        if code == winapi.HSHELL_FLASH and hwnd:
            target, how = self._attention_target(hwnd)
            if target and target != self.fg and target not in self.flashing:
                self.flashing.add(target)
                self._update_pulse()
                log.info("minta perhatian: %s%s", self._entry_name(target), how)
            elif not target and hwnd not in self._unmatched_flash:
                if len(self._unmatched_flash) > 200:
                    self._unmatched_flash.clear()
                self._unmatched_flash.add(hwnd)       # dicatat sekali: kedipan berulang
                log.info("minta perhatian: jendela tanpa ikon di taskbar")
        elif code in (winapi.HSHELL_WINDOWACTIVATED, winapi.HSHELL_RUDEAPPACTIVATED):
            self.attended(hwnd)

    def _entry_name(self, hwnd: int) -> str:
        return next((e.name for e in self.entries if any(w.hwnd == hwnd for w in e.windows)), "?")

    def _attention_target(self, hwnd: int) -> tuple[int, str]:
        """Jendela di taskbar yang mewakili jendela yang berkedip.

        Banyak aplikasi (Electron: Claude, Discord, Teams) berkedip lewat jendela pemilik yang
        tersembunyi, bukan jendela yang tampil di taskbar. Dicari berurutan: jendela itu sendiri,
        pemilik teratasnya, lalu jendela pertama dari aplikasi (exe) yang sama."""
        shown = {w.hwnd for e in self.entries for w in e.windows}
        if hwnd in shown:
            return hwnd, ""
        owner = getattr(self.api, "root_owner", lambda h: h)(hwnd)
        if owner in shown:
            return owner, " (lewat jendela pemilik)"
        exe = (getattr(self.api, "window_exe", lambda h: "")(hwnd) or "").lower()
        entry = next((e for e in self.entries if e.windows and exe
                      and any((w.exe or "").lower() == exe for w in e.windows)), None)
        if entry is None:
            return 0, ""
        return entry.windows[0].hwnd, " (lewat jendela lain aplikasi yang sama)"

    def attended(self, hwnd: int):
        """Jendela dibuka: kedipan semua jendela aplikasi itu selesai."""
        entry = next((e for e in self.entries if any(w.hwnd == hwnd for w in e.windows)), None)
        done = {w.hwnd for w in entry.windows} if entry is not None else {hwnd}
        if self.flashing & done:
            self.flashing -= done
            self._update_pulse()

    def wants_attention(self, entry: AppEntry) -> bool:
        return any(w.hwnd in self.flashing for w in entry.windows)

    def _update_pulse(self):
        if self.flashing and theme.animations_enabled():
            if not self._pulse.isActive():
                self._pulse.start()
        else:
            self._pulse.stop()
        self.update()

    def _pulse_tick(self):
        if not self.flashing:
            self._pulse.stop()
        self.update()

    # ------------------------------------------------------------ gambar
    def paintEvent(self, _e):
        if self.layout_ is None:
            return
        p = QPainter(self)
        if self.hidden:
            # Tersembunyi: hanya garis pemicu. Alfa 1 (hampir tak terlihat) supaya Windows
            # tetap mengirim gerakan mouse ke jendela berlapis ini.
            p.fillRect(QRect(0, 0, self.width(), STRIP), QColor(0, 0, 0, 1))
            p.end()
            return
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        lay = self.layout_
        shown = [self._shown_rect(name, r) for name, r in
                 (("L", lay.left), ("C", lay.center), ("R", lay.right))]
        for r in shown:
            path = QPainterPath()
            path.addRoundedRect(r, 18, 18)
            p.fillPath(path, backdrop.GLASS_BG if self._glass_on else BG)
            p.setPen(QColor(255, 255, 255, 26))
            p.drawPath(path)
        p.save()
        p.translate(shown[0].x() - lay.left.x(), 0)
        self._paint_left(p, lay.left)
        p.restore()
        order = self.display_order()
        for pos, i in enumerate(order):
            if self._drag is None or i != self._drag["i"]:
                self._paint_app(p, i, lay.slots[pos])
        if self._drag is not None:                       # ikon yang diseret di atas yang lain
            self._paint_app(p, self._drag["i"], lay.slots[self._drag["target"]], lifted=True)
        p.save()
        p.translate(shown[2].x() - lay.right.x(), 0)
        self._paint_right(p)
        p.restore()
        p.end()

    def _shown_rect(self, name: str, r: QRect) -> QRectF:
        """Posisi pulau yang sedang tampil (bergeser halus menuju tata letak baru)."""
        x = self.tw.to(name + "x", float(r.x()), REFLOW_MS)
        w = self.tw.to(name + "w", float(r.width()), REFLOW_MS)
        return QRectF(x, r.y(), w, r.height())

    def _hover_bg(self, p, rect: QRectF, kind: str, idx: int = 0):
        if self.hover == (kind, idx):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 26))
            p.drawRoundedRect(rect, 12, 12)

    def _paint_left(self, p: QPainter, r: QRect):
        b = self.m.btn
        k = b / 40
        top = r.y() + (r.height() - b) / 2
        start = QRectF(r.x() + PAD, top, b, b)
        search = QRectF(start.right() + 6, top, b, b)
        self._hover_bg(p, start, "start")
        self._hover_bg(p, search, "search")
        # Mulai: cincin bergradasi
        c = start.center()
        p.setPen(Qt.NoPen)
        p.setBrush(theme.accent())
        p.drawEllipse(c, 11 * k, 11 * k)
        p.setBrush(QColor(22, 24, 36))
        p.drawEllipse(c, 6.5 * k, 6.5 * k)
        p.setBrush(FG)
        p.drawEllipse(c, 2.8 * k, 2.8 * k)
        # Cari: kaca pembesar
        pen = p.pen()
        p.setPen(QPen(FG, 2.2 * k, Qt.SolidLine, Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        sc = search.center()
        p.drawEllipse(sc + QPointF(-2, -2) * k, 7 * k, 7 * k)
        p.drawLine(sc + QPointF(3, 3) * k, sc + QPointF(8, 8) * k)
        p.setPen(pen)

    def _paint_app(self, p: QPainter, i: int, slot: QRect, lifted: bool = False):
        entry = self.entries[i]
        key = entry.key
        base = min(self.m.icon, slot.width() - 8)
        if lifted:                                                       # ikut kursor langsung
            self.tw.jump("x:" + key, self._drag["x"] - slot.width() / 2)
        sx = self.tw.to("x:" + key, float(slot.x()), REFLOW_MS)          # geser halus
        appear = self.tw.to("a:" + key, 1.0, ENTER_MS)                   # aplikasi baru tumbuh
        hov = self.tw.to("h:" + key, 1.0 if lifted or self.hover == ("app", i) else 0.0, HOVER_MS)
        cx = sx + slot.width() / 2
        active = any(w.hwnd == self.fg for w in entry.windows)
        attention = self.wants_attention(entry)
        p.save()
        p.setOpacity(appear)
        if attention:
            # berdenyut oranye (1,1 detik per denyut); tanpa animasi: nyala tetap
            ph = (0.5 - 0.5 * math.cos(time.monotonic() * 2 * math.pi / 1.1)) if self._pulse.isActive() else 0.7
            glow = QColor(ATTENTION)
            glow.setAlpha(round(40 + 70 * ph))
            p.setPen(Qt.NoPen)
            p.setBrush(glow)
            p.drawRoundedRect(QRectF(sx, slot.y(), slot.width(), slot.height()).adjusted(3, 5, -3, -5), 10, 10)
        if active:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 22))
            p.drawRoundedRect(QRectF(sx, slot.y(), slot.width(), slot.height()).adjusted(3, 5, -3, -5), 10, 10)
        scale = (0.6 + 0.4 * appear) * (1 + 0.12 * hov)
        size = base * scale
        rect = QRectF(cx - size / 2, slot.y() + (self.m.h - base) / 2 - 3 + (base - size), size, size)
        if lifted:                                       # terangkat: sedikit naik, berbayang
            rect.translate(0, -3)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 70))
            p.drawRoundedRect(rect.adjusted(-1, 3, 1, 5), size * 0.24, size * 0.24)
        if abs(scale - 1) < 1e-3:
            pm = self.sharp_icon(entry, base)
            p.drawPixmap(QPointF(round(rect.x()), round(rect.y())), pm)  # tepat piksel: tajam
        else:
            # sedang bergerak: ikon tajam ukuran hover, diperkecil halus oleh painter
            pm = self.sharp_icon(entry, round(base * 1.12))
            p.drawPixmap(rect, pm, QRectF(pm.rect()))
        if entry.windows:
            n = len(entry.windows)
            want = 16 if active or attention else (12 if n > 1 else 5)
            w = self.tw.to("d:" + key, float(want), HOVER_MS)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(ATTENTION) if attention else (theme.accent() if active else QColor("#9ea3c8")))
            p.drawRoundedRect(QRectF(cx - w / 2, slot.bottom() - 7, w, 4), 2, 2)
        p.restore()

    def _paint_right(self, p: QPainter):
        caret, status, clock = self._status_rects()
        self._hover_bg(p, QRectF(caret).adjusted(0, 9, 0, -9), "caret")
        self._hover_bg(p, QRectF(status).adjusted(-4, 9, 4, -9), "status")
        self._hover_bg(p, QRectF(clock).adjusted(-4, 9, 4, -9), "clock")
        p.setPen(FG if not self.peeking else QColor("#8fd0ff"))
        p.setFont(font(11 * self.m.font, bold=True))
        p.drawText(QRectF(caret), Qt.AlignCenter, "⌄" if self.peeking else "⌃")
        x = status.x()
        cy = status.center().y()
        st = self.status
        paint_icon(p, "wifi" if st.get("online") else "wifi_off", QRectF(x, cy - 8, 16, 16),
                   FG if st.get("online") else QColor("#ff6b6b"))
        x += 22
        if st.get("vpn"):
            paint_icon(p, "shield", QRectF(x, cy - 8, 16, 16), QColor("#7fb2ff"))
            x += 22
        self._paint_speaker(p, QRectF(x, cy - 8, 16, 16))
        x += 22
        b = st.get("battery")
        if b:
            p.setPen(QColor("#5fe39a") if b[0] else FG)
            p.setFont(font(9 * self.m.font))
            p.drawText(QRectF(x, status.y(), 60, status.height()), Qt.AlignLeft | Qt.AlignVCenter,
                       f"{b[1]}%")
        now = datetime.now()
        p.setPen(FG)
        h, f = clock.height(), self.m.font
        p.setFont(font(10 * f, bold=True))
        p.drawText(QRectF(clock.x() - 4, clock.y() + h * 0.33 - 10 * f, clock.width() + 8, 20 * f),
                   Qt.AlignCenter, format_clock(now, self.seconds))
        p.setPen(FG_DIM)
        p.setFont(font(7.5 * f))
        p.drawText(QRectF(clock.x() - 6, clock.y() + h * 0.65 - 8 * f, clock.width() + 12, 16 * f),
                   Qt.AlignCenter, f"{now.day}/{now.month}")

    def _paint_speaker(self, p: QPainter, r: QRectF):
        p.save()
        p.setPen(QPen(FG, 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        x, y, w, h = r.x(), r.y(), r.width(), r.height()
        path = QPainterPath()
        path.moveTo(x + w * 0.1, y + h * 0.38)
        path.lineTo(x + w * 0.32, y + h * 0.38)
        path.lineTo(x + w * 0.58, y + h * 0.15)
        path.lineTo(x + w * 0.58, y + h * 0.85)
        path.lineTo(x + w * 0.32, y + h * 0.62)
        path.lineTo(x + w * 0.1, y + h * 0.62)
        path.closeSubpath()
        p.drawPath(path)
        p.drawArc(QRectF(x + w * 0.5, y + h * 0.28, w * 0.36, h * 0.44), -60 * 16, 120 * 16)
        p.restore()
