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

import logging
from dataclasses import dataclass
from datetime import datetime

from PySide6.QtCore import QFileInfo, QPoint, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFontMetrics, QGuiApplication, QPainter, QPainterPath, QPen, QPixmap, QRegion
from PySide6.QtWidgets import QFileIconProvider, QMenu, QToolTip, QWidget

from .. import background
from ..notch import avoid
from ..notch.clock import format_clock
from ..notch.paint import FG, FG_DIM, font, paint_icon
from ..sysinfo import info
from . import iconloader, winapi
from .model import AppEntry, build_entries, click_action
from .pins import PinStore

log = logging.getLogger("olympus.shell.islands")

ISLAND_H = 54
MARGIN = 8
RESERVE = ISLAND_H + 2 * MARGIN    # ruang yang dipesan di bawah layar
GAP = 12
PAD = 9
ICON = 32
ICON_SRC = 96          # ukuran sumber ikon (tajam sampai skala 300%)
SLOT = 46
MIN_SLOT = 34
LEFT_W = PAD * 2 + 40 + 6 + 40
HOTKEY_ID = 0x0B1
BG = QColor(22, 24, 36, 235)


@dataclass
class Layout:
    left: QRect
    center: QRect
    right: QRect
    slots: list[QRect]


def compute_layout(width: int, n_apps: int, right_w: int) -> Layout:
    """Posisi tiga pulau (koordinat jendela). Slot ikon menyempit kalau aplikasi banyak."""
    y = RESERVE - MARGIN - ISLAND_H
    avail = width - 2 * MARGIN - LEFT_W - right_w - 2 * GAP - 2 * PAD
    slot = SLOT if n_apps * SLOT <= avail else max(MIN_SLOT, avail // max(1, n_apps))
    center_w = PAD * 2 + max(1, n_apps) * slot
    total = LEFT_W + GAP + center_w + GAP + right_w
    x0 = max(MARGIN, (width - total) // 2)
    left = QRect(x0, y, LEFT_W, ISLAND_H)
    center = QRect(left.right() + 1 + GAP, y, center_w, ISLAND_H)
    right = QRect(center.right() + 1 + GAP, y, right_w, ISLAND_H)
    slots = [QRect(center.x() + PAD + i * slot, y, slot, ISLAND_H) for i in range(n_apps)]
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


class IslandsWindow(QWidget):
    emergency = Signal()           # Ctrl+Alt+Shift+T
    explorer_restarted = Signal()  # pesan TaskbarCreated: Explorer dimulai ulang
    peek_requested = Signal()   # tombol ^ diklik; status dipegang ShellManager
    start_requested = Signal(QPoint, object)   # titik jangkar (global), layar

    def __init__(self, screen, pins: PinStore, api=winapi, state_dir=None, hotkey: bool = True):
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
        self.entries: list[AppEntry] = []
        self.fg = 0
        self.layout_: Layout | None = None
        self.hover: tuple[str, int] | None = None
        self.peeking = False
        self.status = {"online": True, "vpn": False, "battery": None}
        self._icons: dict[str, QPixmap] = {}
        self._provider = QFileIconProvider()
        self._loader = iconloader.shared()
        self._loader.ready.connect(self._icon_ready)
        self._waiting: set[str] = set()
        self._sig = None
        self.appbar = None
        self.preview = None
        self._taskbar_created = winapi.register_window_message("TaskbarCreated") if winapi.IS_WINDOWS else -1

        self._poll = QTimer(self, interval=600)
        self._poll.timeout.connect(self.refresh)
        self._status_timer = QTimer(self, interval=5000)
        self._status_timer.timeout.connect(self.refresh_status)
        self._clock = QTimer(self, interval=15_000)
        self._clock.timeout.connect(self.update)
        self._hover_timer = QTimer(self, singleShot=True, interval=450)
        self._hover_timer.timeout.connect(self._open_preview)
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
                                 lambda: round(RESERVE * self.screen_.devicePixelRatio()),
                                 lambda: avoid.monitor_rect(hwnd), self.state_dir,
                                 on_fullscreen=self._on_fullscreen)
            self.appbar.register()
            if self.hotkey and not self.api.register_hotkey(hwnd, HOTKEY_ID, winapi.MOD_CONTROL | winapi.MOD_ALT
                                            | winapi.MOD_SHIFT, winapi.KEY_T):
                log.warning("pintasan darurat Ctrl+Alt+Shift+T gagal didaftarkan")
        for t in (self._poll, self._status_timer, self._clock):
            t.start()

    def shutdown(self):
        for t in (self._poll, self._status_timer, self._clock, self._hover_timer):
            t.stop()
        self._close_preview()
        if self.appbar is not None:
            self.appbar.remove()
            self.appbar = None
        if winapi.IS_WINDOWS and self.hotkey:
            self.api.unregister_hotkey(int(self.winId()), HOTKEY_ID)
        self.hide()

    def _place(self):
        geo = self.screen_.geometry()
        self.setGeometry(geo.x(), geo.y() + geo.height() - RESERVE, geo.width(), RESERVE)
        if self.appbar is not None:
            self.appbar.place()
        self._relayout()

    def _on_fullscreen(self, on: bool):
        self.setVisible(not on)

    # ------------------------------------------------------------ data
    def refresh(self, force: bool = False):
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
        entries = build_entries(self.pins.pins, windows)
        sig = (tuple((e.key, tuple((w.hwnd, w.title, w.minimized) for w in e.windows)) for e in entries), fg)
        if winapi.IS_WINDOWS and self.isVisible() == avoid.foreground_fullscreen(int(self.winId())):
            self.setVisible(not self.isVisible())
        if sig == self._sig and not force:
            return
        self._sig = sig
        self.entries, self.fg = entries, fg
        self._relayout()

    def refresh_status(self):
        # IP/VPN/baterai dibaca di thread latar (socket dan psutil bisa lambat saat jaringan
        # berganti). Tidak ditumpuk: pembacaan berikutnya menunggu yang sebelumnya selesai.
        background.run(read_status, done=self._status_ready, key=f"status-pulau-{id(self)}",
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
        path = (entry.pin.target if entry.pin else "") or entry.exe or (entry.pin.path if entry.pin else "")
        img = self._loader.get(path) if path else None
        if img is ...:
            self._loader.request(path)
            self._waiting.add(path)
            return letter_icon(entry.name)           # sementara; tidak disimpan
        if img is not None:
            pm = QPixmap.fromImage(img)
        elif path and not path.startswith("\\\\") and not path.lower().endswith(".lnk"):
            pm = self._provider.icon(QFileInfo(path)).pixmap(QSize(ICON_SRC, ICON_SRC))
        else:
            pm = QPixmap()
        if pm.isNull():
            pm = letter_icon(entry.name)
        self._icons[entry.key] = pm
        return pm

    def _icon_ready(self, path: str):
        if path in self._waiting:
            self._waiting.discard(path)
            self.update()

    # ------------------------------------------------------------ geometri
    def _right_width(self) -> int:
        fm = QFontMetrics(font(10, bold=True))
        clock = fm.horizontalAdvance("00.00") + 8
        fm2 = QFontMetrics(font(9))
        batt = fm2.horizontalAdvance("100%") + 6 if self.status.get("battery") else 0
        icons = 22 * (3 if self.status.get("vpn") else 2)
        return PAD * 2 + 26 + 8 + icons + batt + 10 + clock

    def _relayout(self):
        self.layout_ = compute_layout(self.width(), len(self.entries), self._right_width())
        region = QRegion()
        for r in (self.layout_.left, self.layout_.center, self.layout_.right):
            region = region.united(QRegion(r, QRegion.Rectangle))
        self.setMask(region)
        self.update()

    def _status_rects(self):
        r = self.layout_.right
        caret = QRect(r.x() + PAD, r.y(), 26, r.height())
        status = QRect(caret.right() + 8, r.y(), r.width() - PAD * 2 - 26 - 8 - 0, r.height())
        fm = QFontMetrics(font(10, bold=True))
        clock_w = fm.horizontalAdvance("00.00") + 8
        clock = QRect(r.right() - PAD - clock_w + 1, r.y(), clock_w, r.height())
        status.setRight(clock.left() - 10)
        return caret, status, clock

    def hit(self, pos: QPoint) -> tuple[str, int] | None:
        if self.layout_ is None:
            return None
        lay = self.layout_
        if lay.left.contains(pos):
            return ("start", 0) if pos.x() < lay.left.x() + PAD + 43 else ("search", 0)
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

    # ------------------------------------------------------------ mouse
    def mouseMoveEvent(self, e):
        h = self.hit(e.position().toPoint())
        if h != self.hover:
            self.hover = h
            self._hover_timer.stop()
            if h and h[0] == "app":
                self._hover_timer.start()
                entry = self.entries[h[1]]
                if not entry.running:
                    QToolTip.showText(e.globalPosition().toPoint(), entry.name, self)
            elif h and h[0] in self.TOOLTIPS:
                QToolTip.showText(e.globalPosition().toPoint(), self.TOOLTIPS[h[0]], self)
            else:
                QToolTip.hideText()
            self.update()

    def leaveEvent(self, e):
        self.hover = None
        self._hover_timer.stop()
        self.update()

    def mouseReleaseEvent(self, e):
        h = self.hit(e.position().toPoint())
        if h is None:
            return
        kind, i = h
        if e.button() == Qt.RightButton:
            if kind == "app":
                self._context_menu(self.entries[i], e.globalPosition().toPoint())
            elif kind in ("start", "search"):
                m = QMenu(self)
                m.addAction("Menu Start Windows", lambda: self.api.press(winapi.VK_LWIN))
                m.addAction("Cari di Windows (Win+S)", lambda: self.api.press(winapi.VK_LWIN, winapi.KEY_S))
                m.popup(e.globalPosition().toPoint())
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
            self.api.press(winapi.VK_LWIN, winapi.KEY_A)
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

    def start_anchor(self) -> QPoint:
        return self.mapToGlobal(self.layout_.left.topLeft())

    def is_primary(self) -> bool:
        return self.screen_ is QGuiApplication.primaryScreen()

    TOOLTIPS = {"start": "Mulai (klik kanan: Start Windows)", "search": "Cari aplikasi",
                "caret": "Ikon tray aplikasi lain (taskbar Windows sementara, di monitor utama)",
                "status": "Pengaturan cepat (Win+A) · gulir: volume",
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
            self.api.activate(hwnd)
        elif action == "minimize":
            self.api.minimize(hwnd)
        elif action == "choose":
            self._open_preview(i)
        QTimer.singleShot(150, lambda: self.refresh(force=True))

    def _launch(self, entry: AppEntry):
        path = (entry.pin.path if entry.pin else "") or entry.exe
        if path:
            # os.startfile bisa tertahan (pintasan ke drive jaringan): di thread latar.
            background.run(self.api.launch, path, what=f"buka {path}")

    def _context_menu(self, entry: AppEntry, pos: QPoint):
        m = QMenu(self)
        title = m.addAction(entry.name)
        title.setEnabled(False)
        m.addSeparator()
        if entry.exe or entry.pin:
            m.addAction("Buka jendela baru", lambda: self._launch(entry))
        if entry.pin is not None:
            m.addAction("Lepas sematan", lambda: (self.pins.unpin(entry.key), self.refresh(force=True)))
        elif entry.exe:
            m.addAction("Sematkan", lambda: (self.pins.pin(entry.exe, entry.name), self.refresh(force=True)))
        if entry.windows:
            m.addSeparator()
            label = "Tutup jendela" if len(entry.windows) == 1 else f"Tutup {len(entry.windows)} jendela"
            m.addAction(label, lambda: [self.api.close_window(w.hwnd) for w in entry.windows])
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
        self.preview.closed.connect(self._preview_closed)
        self.preview.show()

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
        return False, 0

    # ------------------------------------------------------------ gambar
    def paintEvent(self, _e):
        if self.layout_ is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        lay = self.layout_
        for r in (lay.left, lay.center, lay.right):
            path = QPainterPath()
            path.addRoundedRect(QRectF(r), 18, 18)
            p.fillPath(path, BG)
            p.setPen(QColor(255, 255, 255, 26))
            p.drawPath(path)
        self._paint_left(p, lay.left)
        for i, slot in enumerate(lay.slots):
            self._paint_app(p, i, slot)
        self._paint_right(p)
        p.end()

    def _hover_bg(self, p, rect: QRectF, kind: str, idx: int = 0):
        if self.hover == (kind, idx):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 26))
            p.drawRoundedRect(rect, 12, 12)

    def _paint_left(self, p: QPainter, r: QRect):
        start = QRectF(r.x() + PAD, r.y() + 7, 40, 40)
        search = QRectF(start.right() + 6, r.y() + 7, 40, 40)
        self._hover_bg(p, start, "start")
        self._hover_bg(p, search, "search")
        # Mulai: cincin bergradasi
        c = start.center()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#6f7dff"))
        p.drawEllipse(c, 11, 11)
        p.setBrush(QColor(22, 24, 36))
        p.drawEllipse(c, 6.5, 6.5)
        p.setBrush(FG)
        p.drawEllipse(c, 2.8, 2.8)
        # Cari: kaca pembesar
        pen = p.pen()
        p.setPen(QPen(FG, 2.2, Qt.SolidLine, Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        sc = search.center()
        p.drawEllipse(sc + QPoint(-2, -2), 7, 7)
        p.drawLine(sc + QPoint(3, 3), sc + QPoint(8, 8))
        p.setPen(pen)

    def _paint_app(self, p: QPainter, i: int, slot: QRect):
        entry = self.entries[i]
        size = min(ICON, slot.width() - 8)
        hovered = self.hover == ("app", i)
        if hovered:
            size = round(size * 1.12)
        rect = QRectF(slot.center().x() - size / 2, slot.y() + (ISLAND_H - size) / 2 - 3, size, size)
        active = any(w.hwnd == self.fg for w in entry.windows)
        if active:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 22))
            p.drawRoundedRect(QRectF(slot).adjusted(3, 5, -3, -5), 10, 10)
        p.drawPixmap(rect.toRect(), self.icon_for(entry))
        if entry.windows:
            n = len(entry.windows)
            w = 14 if n > 1 else 5
            p.setPen(Qt.NoPen)
            p.setBrush(FG if active else QColor("#9ea3c8"))
            p.drawRoundedRect(QRectF(slot.center().x() - w / 2, slot.bottom() - 7, w, 4), 2, 2)

    def _paint_right(self, p: QPainter):
        caret, status, clock = self._status_rects()
        self._hover_bg(p, QRectF(caret).adjusted(0, 9, 0, -9), "caret")
        self._hover_bg(p, QRectF(status).adjusted(-4, 9, 4, -9), "status")
        self._hover_bg(p, QRectF(clock).adjusted(-4, 9, 4, -9), "clock")
        p.setPen(FG if not self.peeking else QColor("#8fd0ff"))
        p.setFont(font(11, bold=True))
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
            p.setFont(font(9))
            p.drawText(QRectF(x, status.y(), 60, status.height()), Qt.AlignLeft | Qt.AlignVCenter,
                       f"{b[1]}%")
        now = datetime.now()
        p.setPen(FG)
        p.setFont(font(10, bold=True))
        p.drawText(QRectF(clock.x(), clock.y() + 8, clock.width(), 20), Qt.AlignCenter, format_clock(now))
        p.setPen(FG_DIM)
        p.setFont(font(7.5))
        p.drawText(QRectF(clock.x() - 6, clock.y() + 27, clock.width() + 12, 16), Qt.AlignCenter,
                   f"{now.day}/{now.month}")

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
