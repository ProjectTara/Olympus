"""Menu Mulai Olympus: dibuka tombol Mulai di pulau kiri, menggantikan Start Windows.

Start Windows sengaja tidak dipakai: membukanya selalu memunculkan taskbar asli
yang sedang disembunyikan. Start Windows tetap ada lewat klik kanan tombol Mulai.

Isi: kotak cari (langsung bisa mengetik), daftar aplikasi, dan tombol Pengaturan,
Kunci, Keluar akun, Mulai ulang, Matikan.
"""
from __future__ import annotations

import getpass
import json
import logging
import threading
import sys
import time
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPainterPath, QRegion
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QLineEdit, QListView, QStyle, QStyledItemDelegate,
                               QListWidget, QListWidgetItem, QPushButton,
                               QSizePolicy, QVBoxLayout, QWidget)

from .. import background
from . import apps, iconloader, winapi
from .islands import letter_icon
from .model import app_key
from .sharp import sharp_pixmap
from ..ui import backdrop, theme
from ..ui.menustyle import StyledMenu
from ..ui.motion import WindowMotion

log = logging.getLogger("olympus.shell.start")

SIZE = (600, 660)
RECENT_MAX = 6
ROW_MAX = 5            # satu baris beranda = lima kolom kotak "Semua aplikasi" di bawahnya
GRID = QSize(104, 88)  # kotak ikon; beranda dan daftar sama supaya kolomnya sejajar
ICON_PX = 36
REFRESH_AFTER_S = 600
STYLE = """
QWidget { color: #f2f2f7; font-size: 10pt; }
QLineEdit { background: rgba(255,255,255,0.08); border: 1px solid rgba(255,255,255,0.10);
            border-radius: 12px; padding: 9px 14px; font-size: 11pt; }
QLineEdit:focus { border: 1px solid @ACCENT@; }
QListWidget { background: transparent; border: none; outline: none; }
QListWidget::item { border-radius: 10px; padding: 4px; }
QListWidget::item:hover { background: rgba(255,255,255,0.08); }
QListWidget::item:selected { background: @ACCENT30@; color: #ffffff; }
QPushButton { background: rgba(255,255,255,0.07); border: none; border-radius: 10px;
              padding: 7px 12px; }
QPushButton:hover { background: rgba(255,255,255,0.14); }
QLabel[kind="dim"] { color: #9a9db5; }
QLabel[kind="bagian"] { color: #a6a9c2; font-size: 9pt; font-weight: 600; }
QPushButton#huruf { padding: 2px 0; min-width: 22px; max-width: 22px; border-radius: 6px;
                    font-size: 9pt; background: rgba(255,255,255,0.06); }
QPushButton#huruf:hover { background: @ACCENT30@; }
QWidget#konfirmasi { background: rgba(255,90,110,0.12); border: 1px solid rgba(255,90,110,0.35);
                     border-radius: 12px; }
QPushButton#bahaya { background: #e5484d; color: white; font-weight: 600; }
QPushButton#bahaya:hover { background: #f2555a; }
QScrollBar:vertical { background: transparent; width: 8px; }
QScrollBar::handle:vertical { background: rgba(255,255,255,0.18); border-radius: 4px; min-height: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
"""


def style(accent) -> str:
    """Lembar gaya panel dengan warna aksen (ikut Windows, lihat ui/theme.py)."""
    a30 = f"rgba({accent.red()},{accent.green()},{accent.blue()},0.30)"
    return STYLE.replace("@ACCENT30@", a30).replace("@ACCENT@", accent.name())


class AppCatalog(QObject):
    """Daftar aplikasi bersama. Pintasan dibaca langsung; aplikasi Store di thread latar."""
    changed = Signal()

    def __init__(self, shortcut_dirs=None, store_loader=apps.store_apps):
        super().__init__()
        self.shortcut_dirs = shortcut_dirs
        self.store_loader = store_loader
        self.items: list[apps.AppItem] = []
        self._store: list[apps.AppItem] = []
        self._loaded_at = 0.0
        self._loading = False
        self.refresh()

    def refresh(self):
        dirs = self.shortcut_dirs if self.shortcut_dirs is not None else apps.start_menu_dirs()
        self.items = apps.merge(apps.scan_shortcuts(dirs), self._store)
        self._loaded_at = time.monotonic()
        self.changed.emit()
        if not self._loading:
            self._loading = True
            threading.Thread(target=self._load_store, daemon=True).start()

    def refresh_if_old(self):
        # Dipanggil saat panel dibuka: baca ulang di thread latar, panel memakai daftar lama dulu.
        if time.monotonic() - self._loaded_at > REFRESH_AFTER_S and not self._loading:
            self._loaded_at = time.monotonic()
            self._loading = True
            threading.Thread(target=self._load_store, daemon=True).start()

    def _load_store(self):
        try:
            store = self.store_loader()
        except Exception:
            log.exception("aplikasi Store gagal dibaca")
            store = []
        self._store = store
        self._loading = False
        # kembali ke thread GUI lewat sinyal (koneksi antar-thread otomatis queued)
        self._merged_signal_emit()

    def _merged_signal_emit(self):
        dirs = self.shortcut_dirs if self.shortcut_dirs is not None else apps.start_menu_dirs()
        self.items = apps.merge(apps.scan_shortcuts(dirs), self._store)
        self.changed.emit()


FG_TEXT = QColor("#f2f2f7")


def initial(name: str) -> str:
    c = name.strip()[:1].upper()
    return c if c.isalpha() else "#"


def match_span(name: str, query: str) -> tuple[int, int]:
    """Bagian nama yang cocok dengan kueri (untuk ditebalkan); (-1, 0) kalau tidak ada."""
    q = query.strip().casefold()
    if not q:
        return -1, 0
    i = name.casefold().find(q)
    return (i, len(q)) if i >= 0 else (-1, 0)


class RecentApps:
    """Aplikasi yang terakhir dibuka dari Menu Mulai (state/terakhir.json, paling baru dulu)."""

    def __init__(self, path: Path | None):
        self.path = path
        self.items: list[apps.AppItem] = []
        if path is not None and path.exists():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                self.items = [apps.AppItem(r["name"], r["launch"], r.get("icon", "")) for r in raw][:RECENT_MAX]
            except (OSError, ValueError, KeyError, TypeError):
                self.items = []

    def add(self, item: apps.AppItem):
        self.items = [item] + [i for i in self.items if i.key != item.key]
        self.items = self.items[:RECENT_MAX]
        if self.path is None:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps([{"name": i.name, "launch": i.launch, "icon": i.icon}
                                       for i in self.items], ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.path)
        except OSError:
            log.warning("riwayat Menu Mulai tidak bisa disimpan")


class HighlightDelegate(QStyledItemDelegate):
    """Baris hasil cari: ikon + nama, bagian yang cocok ditebalkan dengan warna aksen."""

    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel

    def sizeHint(self, option, index):
        return QSize(option.rect.width(), 48)

    def paint(self, p, option, index):
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(option.rect).adjusted(2, 2, -2, -2)
        if option.state & QStyle.State_Selected:
            p.setPen(Qt.NoPen)
            p.setBrush(theme.accent_alpha(80))
            p.drawRoundedRect(r, 10, 10)
        elif option.state & QStyle.State_MouseOver:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 20))
            p.drawRoundedRect(r, 10, 10)
        icon = index.data(Qt.DecorationRole)
        if isinstance(icon, QIcon):
            icon.paint(p, QRect(int(r.x()) + 8, int(r.center().y()) - ICON_PX // 2, ICON_PX, ICON_PX))
        name = index.data(Qt.DisplayRole) or ""
        start, n = match_span(name, self.panel.search.text())
        x = r.x() + 8 + ICON_PX + 12
        f = QFont(option.font)
        fb = QFont(f)
        fb.setBold(True)
        # Di baris terpilih latarnya sudah aksen: huruf yang cocok putih tebal bergaris bawah
        # (aksen di atas aksen hampir tak terbaca).
        selected = bool(option.state & QStyle.State_Selected)
        hit = QColor("#ffffff") if selected else theme.accent()
        if selected:
            fb.setUnderline(True)
        parts = [(name, f, FG_TEXT)] if start < 0 else [
            (name[:start], f, FG_TEXT), (name[start:start + n], fb, hit), (name[start + n:], f, FG_TEXT)]
        for text, font, color in parts:
            if not text:
                continue
            p.setFont(font)
            p.setPen(color)
            fm = QFontMetrics(font)
            p.drawText(QRectF(x, r.y(), r.right() - x, r.height()), Qt.AlignVCenter | Qt.AlignLeft, text)
            x += fm.horizontalAdvance(text)
        p.restore()


class StartPanel(QWidget):
    def __init__(self, catalog: AppCatalog, api=winapi, launcher=None, loader=None, custom=None,
                 pins=None, recent_path: Path | None = None):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle("Olympus Mulai")
        self.setStyleSheet(style(theme.accent()))
        self.motion = WindowMotion(self, dy=14)
        self.glass, self._glass_on = False, False
        theme.current().changed.connect(self.apply_theme)
        self.catalog = catalog
        self.api = api
        # Membuka aplikasi lewat shell bisa tertahan (path jaringan): selalu di thread latar.
        self.launcher = launcher or (lambda it: background.run(apps.launch, it, what=f"buka {it.name}"))
        self._icons: dict[str, QIcon] = {}
        self.custom = custom                 # ikon pilihan pengguna (CustomIcons)
        self.pins = pins                     # pin taskbar (bagian "Disematkan")
        self.recent = RecentApps(recent_path)
        self._letters: dict[str, QIcon] = {}
        self._rows: dict[str, QListWidgetItem] = {}
        self._pending: dict[str, list[apps.AppItem]] = {}   # sumber ikon -> item yang menunggu
        self.loader = loader or iconloader.shared()
        self.loader.ready.connect(self._icon_ready)
        self._opened_at = 0.0
        self._hidden_at = 0.0

        self.search = QLineEdit()
        self.search.setPlaceholderText("Cari aplikasi…")
        self.search.textChanged.connect(self.refresh_list)
        self.search.returnPressed.connect(self.launch_selected)
        self.list = QListWidget()
        self.list.setViewMode(QListView.IconMode)
        self.list.setIconSize(QSize(ICON_PX, ICON_PX))
        self.list.setGridSize(GRID)
        self.list.setResizeMode(QListView.Adjust)
        self.list.setMovement(QListView.Static)
        self.list.setWordWrap(True)
        self.list.setTextElideMode(Qt.ElideRight)
        self.list.itemClicked.connect(lambda it: self.launch_item(it))
        # Keyboard di daftar: Enter membuka ikon yang disorot; huruf kembali ke kotak cari.
        self.list.installEventFilter(self)
        self.count = QLabel("")
        self.count.setProperty("kind", "dim")
        self.count.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.list.setMinimumSize(1, 1)
        self._hl = HighlightDelegate(self)
        self._grid_delegate = self.list.itemDelegate()

        # Beranda (kotak cari kosong): Disematkan, Terakhir dibuka, lompat ke huruf.
        self.home = QWidget()
        hb = QVBoxLayout(self.home)
        hb.setContentsMargins(0, 0, 0, 0)
        hb.setSpacing(4)
        self.pinned_label, self.pinned_list = self._row_list("Disematkan")
        self.recent_label, self.recent_list = self._row_list("Terakhir dibuka")
        for w in (self.pinned_label, self.pinned_list, self.recent_label, self.recent_list):
            hb.addWidget(w)
        self.az_box = QWidget()
        self.az = QHBoxLayout(self.az_box)
        self.az.setContentsMargins(0, 4, 0, 0)
        self.az.setSpacing(3)
        hb.addWidget(self.az_box)

        bottom = QHBoxLayout()
        user = QLabel()
        user.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)   # nama panjang tidak melebarkan panel
        name = getpass.getuser()
        user.setText(user.fontMetrics().elidedText(name, Qt.ElideRight, 180))
        user.setToolTip(name)
        bottom.addWidget(user, 1)
        self.power_menu = StyledMenu(self)
        self.power_menu.addAction("Keluar akun", self._sign_out)
        self.power_menu.addAction("Mulai ulang", self._restart)
        self.power_menu.addAction("Matikan", self._shutdown)
        for label, slot in (("Pengaturan", self._settings), ("Kunci", self._lock), ("Daya ▾", None)):
            b = QPushButton(label)
            b.setCursor(Qt.PointingHandCursor)
            b.setFocusPolicy(Qt.NoFocus)
            if slot is None:
                b.setMenu(self.power_menu)
                b.setStyleSheet("QPushButton::menu-indicator { width: 0; }")
            else:
                b.clicked.connect(slot)
            bottom.addWidget(b)

        # Konfirmasi Daya di dalam panel (bukan dialog terpisah yang bisa tertutup jendela
        # lain atau hilang bersama panel). Tombol bawaan = Batal.
        self.confirm_bar = QWidget()
        self.confirm_bar.setObjectName("konfirmasi")
        cb = QHBoxLayout(self.confirm_bar)
        cb.setContentsMargins(12, 8, 8, 8)
        self.confirm_text = QLabel("")
        self.confirm_text.setWordWrap(True)
        self.confirm_no = QPushButton("Batal")
        self.confirm_yes = QPushButton("")
        self.confirm_yes.setObjectName("bahaya")
        for b in (self.confirm_no, self.confirm_yes):
            b.setCursor(Qt.PointingHandCursor)
        self.confirm_no.clicked.connect(self.cancel_confirm)
        self.confirm_yes.clicked.connect(self._run_confirmed)
        cb.addWidget(self.confirm_text, 1)
        cb.addWidget(self.confirm_no)
        cb.addWidget(self.confirm_yes)
        self.confirm_bar.hide()
        self._pending_action = None

        box = QVBoxLayout(self)
        box.setContentsMargins(18, 18, 18, 14)
        box.setSpacing(10)
        box.addWidget(self.search)
        box.addWidget(self.home)
        box.addWidget(self.count)
        box.addWidget(self.list, 1)
        box.addWidget(self.confirm_bar)
        box.addLayout(bottom)
        self.setFixedSize(*SIZE)
        catalog.changed.connect(self.refresh_list)

    # ------------------------------------------------------------ buka/tutup
    def open_at(self, anchor: QPoint, screen):
        """Buka di atas titik `anchor` (tepi atas pulau kiri), tetap di dalam layar."""
        self.catalog.refresh_if_old()
        geo = screen.availableGeometry()
        w, h = min(SIZE[0], geo.width() - 16), min(SIZE[1], geo.height() - 16)
        self.setFixedSize(w, h)
        x = max(geo.x() + 8, min(anchor.x(), geo.right() - w - 8))
        y = max(geo.y() + 8, min(anchor.y() - h - 8, geo.bottom() - h - 8))
        self.search.clear()
        self.refresh_list()
        self.motion.show_at(QPoint(x, y))       # naik + memudar (ikut setelan animasi)
        self.raise_()
        self.activateWindow()
        self.search.setFocus()
        self._opened_at = time.monotonic()
        QTimer.singleShot(60, self._ensure_focus)

    def _ensure_focus(self):
        """Windows bisa menolak memberi fokus ke proses yang tidak sedang di depan (mis.
        dibuka lewat tombol Win). Tanpa fokus, ketikan tidak masuk ke kotak cari."""
        if self.isVisible() and not self.isActiveWindow() and self.api is not None \
                and hasattr(self.api, "activate"):
            self._opened_at = time.monotonic()
            self.api.activate(int(self.winId()))
            self.search.setFocus()

    def toggle_at(self, anchor: QPoint, screen):
        # klik tombol Mulai saat panel terbuka: panel sudah tertutup karena kehilangan
        # fokus sepersekian detik sebelumnya; jangan langsung dibuka lagi.
        if self.isVisible() and not self.motion.closing:
            self.dismiss()
        elif time.monotonic() - self._hidden_at > 0.25:
            self.open_at(anchor, screen)

    def set_glass(self, on: bool):
        """Kaca buram (Pengaturan > Tampilan); dipasang saat panel tampil."""
        self.glass = bool(on)
        if self.isVisible():
            self._apply_glass()

    def _apply_glass(self):
        want = self.glass and sys.platform == "win32"
        if want or self._glass_on:
            self._glass_on = backdrop.set_acrylic(int(self.winId()), want) and want
        if self._glass_on:
            path = QPainterPath()
            path.addRoundedRect(QRectF(self.rect()), 18, 18)
            self.setMask(QRegion(path.toFillPolygon().toPolygon()))
        else:
            self.clearMask()
        self.update()

    def showEvent(self, e):
        super().showEvent(e)
        if self.glass != self._glass_on:
            self._apply_glass()

    def dismiss(self):
        """Tutup panel dengan animasi (turun + memudar, lebih cepat dari membuka)."""
        self.motion.hide()

    def apply_theme(self):
        self.setStyleSheet(style(theme.accent()))
        self.update()

    def changeEvent(self, e):
        # klik di luar panel: tutup (kecuali sesaat setelah dibuka)
        if e.type() == e.Type.ActivationChange and not self.isActiveWindow() and self.isVisible() \
                and not self.motion.closing:
            if time.monotonic() - self._opened_at > 0.3:
                self.dismiss()
                self._hidden_at = time.monotonic()
        super().changeEvent(e)

    def eventFilter(self, obj, e):
        if obj is self.list and e.type() == QEvent.KeyPress:
            if e.key() in (Qt.Key_Return, Qt.Key_Enter):
                item = self.list.currentItem()
                if item is not None:
                    self.launch_item(item)
                return True
            text = e.text()
            if text and text.isprintable() and not (e.modifiers() & (Qt.ControlModifier | Qt.AltModifier)):
                self.search.setFocus()
                self.search.insert(text)                 # lanjut mengetik tanpa klik kotak cari
                return True
            if e.key() == Qt.Key_Backspace:
                self.search.setFocus()
                self.search.backspace()
                return True
        return super().eventFilter(obj, e)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape and self.confirm_bar.isVisible():
            self.cancel_confirm()
        elif e.key() == Qt.Key_Escape:
            self.dismiss()
        elif e.key() in (Qt.Key_Down, Qt.Key_Right, Qt.Key_Up, Qt.Key_Left) and self.list.count():
            self.list.setFocus()
            self.list.keyPressEvent(e)
        else:
            super().keyPressEvent(e)

    # ------------------------------------------------------------ daftar
    @staticmethod
    def icon_source(item: apps.AppItem) -> str:
        return item.launch if item.launch.startswith("shell:") else item.icon

    def icon_for(self, item: apps.AppItem) -> QIcon:
        """Ikon jadi dari cache; kalau belum ada, minta ke pemuat latar dan tampilkan huruf
        dulu. Panel tidak pernah menunggu shell Windows."""
        if item.key in self._icons:
            return self._icons[item.key]
        if self.custom is not None:
            mine = self.custom.image_for_app(app_key(item.launch), item.name)
            if mine is not None:
                icon = self._sharp(mine)
                self._icons[item.key] = icon
                return icon
        src = self.icon_source(item)
        img = self.loader.get(src) if src else None
        if img is ...:
            self.loader.request(src)
            self._pending.setdefault(src, []).append(item)
            return self._letter(item)
        icon = self._sharp(img) if img is not None else self._letter(item)
        self._icons[item.key] = icon
        return icon

    def _sharp(self, img) -> QIcon:
        """Diperkecil sekali tepat ke ukuran ikon daftar (tidak pecah, lihat sharp.py)."""
        return QIcon(sharp_pixmap(img, ICON_PX, self.devicePixelRatioF()))

    def forget_icons(self):
        """Ikon pilihan berubah: bangun ulang ikon daftar."""
        self._icons.clear()
        if self.isVisible():
            self.refresh_list()

    def _icon_ready(self, src: str):
        for item in self._pending.pop(src, []):
            icon = self.icon_for(item)
            row = self._rows.get(item.key)
            if row is not None:
                row.setIcon(icon)
            for lst in (self.pinned_list, self.recent_list):
                for i in range(lst.count()):
                    w = lst.item(i)
                    if w.data(Qt.UserRole).key == item.key:
                        w.setIcon(icon)

    def _letter(self, item: apps.AppItem) -> QIcon:
        key = "huruf:" + item.name[:1].upper()
        if key not in self._letters:
            self._letters[key] = QIcon(letter_icon(item.name))
        return self._letters[key]

    def refresh_list(self, *_):
        """Daftar langsung tampil; ikon yang belum ada dimuat bertahap (tidak membekukan panel
        saat pertama dibuka dengan ratusan aplikasi)."""
        results = apps.search(self.catalog.items, self.search.text(), limit=0 if not self.search.text() else 60)
        searching = bool(self.search.text().strip())
        if searching:                                    # hasil cari: baris, cocokan ditebalkan
            self.list.setViewMode(QListView.ListMode)
            self.list.setGridSize(QSize())
            self.list.setItemDelegate(self._hl)
        else:
            self.list.setViewMode(QListView.IconMode)
            self.list.setGridSize(GRID)
            self.list.setItemDelegate(self._grid_delegate)
        self.home.setVisible(not searching)
        self.list.clear()
        self._rows = {}
        self._pending = {}
        for it in results:
            w = QListWidgetItem(self.icon_for(it), it.name)
            w.setData(Qt.UserRole, it)
            w.setToolTip(it.name)
            self.list.addItem(w)
            self._rows[it.key] = w
        if not searching:                            # setelah daftar: ikon tertunda tetap dicatat
            self._fill_row(self.pinned_label, self.pinned_list, self.pinned_items())
            self._fill_row(self.recent_label, self.recent_list, self.recent_items())
            self._fill_az()
        q = self.search.text().strip()
        # Sorotan hanya saat mencari (Enter membuka hasil teratas); daftar penuh tanpa sorotan.
        self.list.setCurrentRow(0 if q and self.list.count() else -1)
        # Beranda: judul bagian sama gayanya dengan "DISEMATKAN"/"TERAKHIR DIBUKA".
        kind = "dim" if q else "bagian"
        if self.count.property("kind") != kind:
            self.count.setProperty("kind", kind)
            self.count.style().unpolish(self.count)
            self.count.style().polish(self.count)
        self.count.setText(f"{len(results)} hasil untuk “{q}”" if q
                           else f"SEMUA APLIKASI · {len(results)}")

    def launch_item(self, w: QListWidgetItem | None):
        if w is None:
            return
        item = w.data(Qt.UserRole)
        try:
            self.launcher(item)
        except OSError:
            log.exception("gagal membuka %s", item.name)
        else:
            self.recent.add(item)
        self.dismiss()

    def recent_items(self) -> list:
        """Terakhir dibuka, tanpa aplikasi yang sudah dihapus (dicocokkan dengan daftar aplikasi;
        selama daftar belum terbaca, riwayat ditampilkan apa adanya)."""
        known = {i.key: i for i in self.catalog.items}
        if not known:
            return list(self.recent.items)
        return [known[i.key] for i in self.recent.items if i.key in known]

    # ------------------------------------------------------------ beranda
    def _row_list(self, title: str):
        label = QLabel(title.upper())
        label.setProperty("kind", "bagian")
        lst = QListWidget()
        lst.setViewMode(QListView.IconMode)
        lst.setIconSize(QSize(ICON_PX, ICON_PX))
        lst.setGridSize(GRID)
        lst.setFlow(QListView.LeftToRight)
        lst.setWrapping(False)
        lst.setMovement(QListView.Static)
        lst.setWordWrap(True)
        lst.setFixedHeight(GRID.height() + 4)
        lst.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        lst.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        lst.setFocusPolicy(Qt.NoFocus)
        lst.itemClicked.connect(self.launch_item)
        return label, lst

    def pinned_items(self) -> list[apps.AppItem]:
        """Pin taskbar sebagai item Menu Mulai: item katalog yang sama kalau ada (nama dan ikon
        yang sama dengan daftar), selain itu dari pin-nya sendiri."""
        if self.pins is None:
            return []
        by_key = {app_key(i.launch): i for i in self.catalog.items}
        out = []
        for pin in self.pins.pins[:ROW_MAX]:
            it = by_key.get(pin.key)
            if it is None:
                target = pin.target or pin.path
                name = pin.name or Path(target).stem
                it = apps.AppItem(name, pin.path, target)
            out.append(it)
        return out

    def _fill_row(self, label: QLabel, lst: QListWidget, items: list[apps.AppItem]):
        lst.clear()
        for it in items[:ROW_MAX]:
            w = QListWidgetItem(self.icon_for(it), it.name)
            w.setData(Qt.UserRole, it)
            w.setToolTip(it.name)
            lst.addItem(w)
        label.setVisible(bool(items))
        lst.setVisible(bool(items))

    def _fill_az(self):
        while self.az.count():
            w = self.az.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        letters = sorted({initial(i.name) for i in self.catalog.items}, key=lambda c: (c == "#", c))
        for ch in letters:
            b = QPushButton(ch)
            b.setObjectName("huruf")
            b.setCursor(Qt.PointingHandCursor)
            b.setFocusPolicy(Qt.NoFocus)
            b.clicked.connect(lambda _=False, c=ch: self.jump_to(c))
            self.az.addWidget(b)
        self.az.addStretch(1)
        self.az_box.setVisible(bool(letters))

    def jump_to(self, letter: str):
        """Gulir daftar ke aplikasi pertama berawalan huruf itu."""
        for row in range(self.list.count()):
            w = self.list.item(row)
            if initial(w.text()) == letter:
                self.list.scrollToItem(w, QListWidget.PositionAtTop)
                self.list.setCurrentItem(w)
                return

    def launch_selected(self):
        if not self.search.text().strip() and self.list.currentItem() is None:
            return                       # Enter di kotak kosong: jangan buka aplikasi acak
        self.launch_item(self.list.currentItem() or (self.list.item(0) if self.list.count() else None))

    # ------------------------------------------------------------ daya
    def ask_inline(self, text: str, yes: str, action):
        """Tampilkan konfirmasi di bawah daftar. `action()` mengembalikan None (berhasil)
        atau pesan galat yang ditampilkan di panel."""
        self._pending_action = action
        self.confirm_text.setText(text)
        self.confirm_text.setStyleSheet("")
        self.confirm_yes.setText(yes)
        self.confirm_yes.show()
        self.confirm_no.setText("Batal")
        self.confirm_bar.show()
        self.confirm_no.setFocus()

    def cancel_confirm(self):
        self._pending_action = None
        self.confirm_bar.hide()
        self.search.setFocus()

    def _run_confirmed(self):
        action, self._pending_action = self._pending_action, None
        if action is None:
            return
        # shutdown.exe bisa menunggu sampai 15 detik: jalankan di thread latar, panel tetap hidup.
        self.confirm_text.setText("Mengirim perintah ke Windows…")
        self.confirm_text.setStyleSheet("")
        self.confirm_yes.hide()
        background.run(action, done=self._power_done, what="aksi daya",
                       failed=lambda e: self._power_done(str(e) or type(e).__name__))

    def _power_done(self, err):
        if err:
            log.warning("aksi daya ditolak: %s", err)
            self.confirm_text.setText(f"Windows menolak perintah ini: {err}")
            self.confirm_text.setStyleSheet("color: #ff9aa5;")
            self.confirm_yes.hide()
            self.confirm_no.setText("Tutup")
            return
        log.info("aksi daya diterima Windows")
        self.confirm_bar.hide()
        self.dismiss()

    def _settings(self):
        self.launcher(apps.AppItem("Pengaturan", "ms-settings:"))
        self.dismiss()

    def _lock(self):
        self.dismiss()
        self.api.lock_workstation()

    def _sign_out(self):
        self.ask_inline("Keluar dari akun Windows? Simpan pekerjaan Anda dulu.", "Ya, keluar akun",
                        self.api.sign_out)

    def _restart(self):
        self.ask_inline("Mulai ulang komputer sekarang? Simpan pekerjaan Anda dulu.", "Ya, mulai ulang",
                        lambda: self.api.power("restart"))

    def _shutdown(self):
        self.ask_inline("Matikan komputer sekarang? Simpan pekerjaan Anda dulu.", "Ya, matikan",
                        lambda: self.api.power("shutdown"))

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 18, 18)
        p.fillPath(path, backdrop.GLASS_BG if self._glass_on else theme.BG_POPUP)
        p.setPen(QColor(255, 255, 255, 30))
        p.drawPath(path)
