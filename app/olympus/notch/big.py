"""Notch besar bertab: Musik, Rak, Timer, Clip, Sistem.

Dibuka dengan klik notch, klik kartu, atau menyeret file ke notch (langsung ke tab Rak).
Ditutup dengan Esc, tombol tutup, atau saat kursor meninggalkan notch ±1,2 detik.
Hanya satu notch besar yang terbuka, di monitor tempat notch diklik.
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import (QEasingCurve, QFileInfo, QMimeData, QObject, QRectF, QSize, Qt, QTimer,
                            QUrl, QVariantAnimation, Signal)
from PySide6.QtGui import QColor, QCursor, QFont, QFontMetrics, QGuiApplication, QPainter
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QFileIconProvider,
                               QGraphicsOpacityEffect, QGridLayout,
                               QHBoxLayout, QLabel, QListView, QListWidget, QListWidgetItem,
                               QPushButton, QStackedWidget, QVBoxLayout, QWidget)

from ..media.model import MediaState, format_time
from ..sysinfo import info
from .. import background
from ..tools.clip import ClipModel
from ..tools.shelf import ShelfModel, is_network
from ..tools.timer import COUNTDOWN, STOPWATCH, TimerModel
from .clock import format_clock, format_date
from .geometry import BIG, COMPACT, ISLAND_TOP

CONTENT_FROM = 0.9      # isi notch besar mulai tampil saat jendela sudah 90% terbuka
from .paint import FG, FG_DIM, font, notch_path, paint_art, paint_button, paint_karaoke

log = logging.getLogger("olympus.notch.big")

TABS = [("musik", "Musik"), ("rak", "Rak"), ("timer", "Timer"), ("clip", "Clip"), ("sistem", "Sistem")]
CLOSE_AFTER_LEAVE_MS = 1200
ANIM_MS = 240

# Catatan: jangan ubah font-weight di :checked. Ukuran tombol dihitung dengan font
# normal, jadi teks tebal terpotong (terlihat di Windows: "Hitung mundu").
STYLE = """
QWidget { color: #f2f2f7; font-size: 10pt; }
QLabel[kind="dim"] { color: #9a9db5; }
QLabel[kind="time"] { color: #9a9db5; font-size: 8.5pt; }
QLabel[kind="big"] { font-size: 34pt; font-weight: 600; }
QPushButton { background: rgba(255,255,255,0.07); border: none; border-radius: 10px;
              padding: 7px 14px; color: #f2f2f7; }
QPushButton:hover { background: rgba(255,255,255,0.13); }
QPushButton:pressed { background: rgba(255,255,255,0.20); }
QPushButton:disabled { color: #5f6278; }
QPushButton[kind="tab"] { color: #a9abbf; padding: 6px 14px; }
QPushButton[kind="tab"]:checked { background: #f2f2f7; color: #0d0e14; }
QPushButton[kind="primary"] { background: #f2f2f7; color: #0d0e14; }
QPushButton[kind="primary"]:hover { background: #ffffff; }
QPushButton[kind="card"] { text-align: left; padding: 4px 10px; }
QPushButton[kind="close"] { padding: 4px 10px; font-size: 12pt; }
QListWidget { background: transparent; border: none; outline: none; }
QListWidget::item { border-radius: 8px; padding: 6px; }
QListWidget::item:hover { background: rgba(255,255,255,0.07); }
QListWidget::item:selected { background: rgba(255,255,255,0.14); color: #f2f2f7; }
QScrollBar:vertical { background: transparent; width: 8px; }
QScrollBar::handle:vertical { background: rgba(255,255,255,0.18); border-radius: 4px; min-height: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
"""


def _label(text: str = "", kind: str = "") -> QLabel:
    lab = QLabel(text)
    if kind:
        lab.setProperty("kind", kind)
    return lab


def _button(text: str, kind: str = "", slot=None) -> QPushButton:
    b = QPushButton(text)
    b.setCursor(Qt.PointingHandCursor)
    b.setFocusPolicy(Qt.NoFocus)
    if kind:
        b.setProperty("kind", kind)
    if slot:
        b.clicked.connect(slot)
    return b


class TwoLine(QPushButton):
    """Kartu dua baris: label kecil redup di atas, nilai di bawah (dipotong rapi, lengkap di
    tooltip). text() tetap "label\nnilai"."""

    def __init__(self):
        super().__init__()
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setProperty("kind", "card")
        self.label, self.value = "", ""

    def set_lines(self, label: str, value: str):
        self.label, self.value = label, value
        self.setText(f"{label}\n{value}")
        self.setToolTip(value)
        self.update()

    def paintEvent(self, _e):
        from PySide6.QtWidgets import QStyle, QStyleOptionButton
        p = QPainter(self)
        opt = QStyleOptionButton()
        self.initStyleOption(opt)
        opt.text = ""
        self.style().drawControl(QStyle.CE_PushButtonBevel, opt, p, self)
        w = self.width() - 20
        small = QFont(self.font())
        small.setPointSizeF(8.5)
        big = QFont(self.font())
        big.setPointSizeF(10)
        big.setWeight(QFont.DemiBold)
        h2 = self.height() / 2
        p.setFont(small)
        p.setPen(FG_DIM)
        p.drawText(QRectF(10, h2 - 18, w, 16), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetrics(small).elidedText(self.label, Qt.ElideRight, w))
        p.setFont(big)
        p.setPen(FG)
        p.drawText(QRectF(10, h2 - 1, w, 19), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetrics(big).elidedText(self.value, Qt.ElideRight, w))


# =================================================================== Musik
class MusicPage(QWidget):
    def __init__(self, send_command):
        super().__init__()
        self.send_command = send_command
        self.state: MediaState | None = None
        self.art = None
        self.lyrics = None                            # media.lyrics.Lyrics (dari NotchManager)
        self._pressed = None
        self._tick = QTimer(self, interval=500)       # progres lagu; hanya saat tampil
        self._tick.timeout.connect(self.update)

    def _lyrics_on(self) -> bool:
        st = self.state
        return self.lyrics is not None and st is not None and st.position is not None

    def _tick_rate(self):
        # karaoke butuh gambar ulang rapat; tanpa lirik cukup progres tiap 0,5 detik
        fast = self._lyrics_on() and self.state.playing
        self._tick.setInterval(60 if fast else 500)

    def set_lyrics(self, lyrics):
        self.lyrics = lyrics
        self._tick_rate()
        self.update()

    def showEvent(self, e):
        self._tick_rate()
        self._tick.start()
        super().showEvent(e)

    def hideEvent(self, e):
        self._tick.stop()
        super().hideEvent(e)

    def set_state(self, state, art):
        self.state, self.art = state, art
        self._tick_rate()
        self.update()

    def _buttons(self):
        cx = 176 + 4
        y = self.height() - 64
        return {"previous": QRectF(cx, y + 6, 44, 44), "play_pause": QRectF(cx + 54, y, 56, 56),
                "next": QRectF(cx + 120, y + 6, 44, 44)}

    def _enabled(self, name):
        s = self.state
        return bool(s) and {"previous": s.can_prev, "next": s.can_next,
                            "play_pause": s.can_play_pause}[name]

    def mousePressEvent(self, e):
        self._pressed = next((n for n, r in self._buttons().items() if r.contains(e.position())), None)
        self.update()

    def mouseReleaseEvent(self, e):
        name = next((n for n, r in self._buttons().items() if r.contains(e.position())), None)
        if name and name == self._pressed and self._enabled(name):
            self.send_command(name)
        self._pressed = None
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        st = self.state
        if st is None:
            p.setPen(FG_DIM)
            p.setFont(font(11))
            p.drawText(self.rect(), Qt.AlignCenter,
                       "Tidak ada media yang diputar.\nPutar lagu atau video, kontrolnya muncul di sini.")
            return
        paint_art(p, QRectF(0, 6, 160, 160), 18, self.art)
        x = 180
        w = self.width() - x
        p.setPen(FG)
        p.setFont(font(15, bold=True))
        fm = QFontMetrics(p.font())
        p.drawText(QRectF(x, 6, w, 30), Qt.AlignLeft | Qt.AlignVCenter,
                   fm.elidedText(st.title or "Tanpa judul", Qt.ElideRight, int(w)))
        p.setPen(FG_DIM)
        p.setFont(font(10.5))
        fm = QFontMetrics(p.font())
        sub = " · ".join(v for v in (st.artist, st.album, st.source) if v)
        p.drawText(QRectF(x, 38, w, 22), Qt.AlignLeft | Qt.AlignVCenter,
                   fm.elidedText(sub, Qt.ElideRight, int(w)))
        prog = st.progress_at()
        bar = QRectF(x, 78, w, 5)
        p.setFont(font(9))
        if prog is not None:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 40))
            p.drawRoundedRect(bar, 2.5, 2.5)
            p.setBrush(FG)
            p.drawRoundedRect(QRectF(bar.x(), bar.y(), bar.width() * prog, bar.height()), 2.5, 2.5)
            p.setPen(FG_DIM)
            p.drawText(QRectF(x, 88, 80, 16), Qt.AlignLeft, format_time(st.position_at()))
            p.drawText(QRectF(x + w - 80, 88, 80, 16), Qt.AlignRight, format_time(st.duration))
        else:
            p.setPen(FG_DIM)
            p.drawText(QRectF(x, 74, w, 16), Qt.AlignLeft, "Sedang diputar" if st.playing else "Dijeda")
        if self._lyrics_on():
            self._paint_lyrics(p, x, w, st)
        for name, r in self._buttons().items():
            paint_button(p, name, r, st.playing, self._enabled(name), self._pressed == name)

    def _paint_lyrics(self, p: QPainter, x: float, w: float, st):
        """Tiga baris di ruang antara progres dan tombol: sebelumnya, sekarang, berikutnya."""
        i, text, frac = self.lyrics.line_at(st.position_at())
        prev_t, next_t = self.lyrics.text(i - 1), self.lyrics.text(i + 1)
        if i < 0:
            next_t = self.lyrics.text(0)
        small = font(9.5)
        fm = QFontMetrics(small)
        p.setFont(small)
        p.setPen(FG_DIM)
        p.drawText(QRectF(x, 113, w, 16), Qt.AlignLeft | Qt.AlignVCenter,
                   fm.elidedText(prev_t, Qt.ElideRight, int(w)))
        paint_karaoke(p, QRectF(x, 131, w, 24), text or "♪", frac if text else 0.0,
                      font(12.5, bold=True), Qt.AlignLeft)
        p.setFont(small)
        p.setPen(FG_DIM)
        p.drawText(QRectF(x, 157, w, 16), Qt.AlignLeft | Qt.AlignVCenter,
                   fm.elidedText(next_t, Qt.ElideRight, int(w)))


# =================================================================== Rak
class _ShelfList(QListWidget):
    """Daftar file: bisa diseret KELUAR (ke Explorer, email, chat) dan diberi file dari luar."""
    dropped = Signal(list)

    def __init__(self):
        super().__init__()
        self.setViewMode(QListView.IconMode)
        self.setIconSize(QSize(40, 40))
        self.setGridSize(QSize(124, 88))
        self.setTextElideMode(Qt.ElideMiddle)
        self.setResizeMode(QListView.Adjust)
        self.setMovement(QListView.Static)
        self.setWordWrap(True)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDrop)
        self.setDefaultDropAction(Qt.CopyAction)

    def mimeData(self, items):
        data = QMimeData()
        data.setUrls([QUrl.fromLocalFile(i.data(Qt.UserRole)) for i in items])
        return data

    def supportedDropActions(self):
        return Qt.CopyAction | Qt.MoveAction | Qt.LinkAction

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() and e.source() is not self:
            e.acceptProposedAction()
        else:
            e.ignore()

    dragMoveEvent = dragEnterEvent

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.dropped.emit(paths)
            e.acceptProposedAction()


class ShelfPage(QWidget):
    def __init__(self, shelf: ShelfModel):
        super().__init__()
        self.shelf = shelf
        self.icons = QFileIconProvider()
        self.list = _ShelfList()
        self.list.dropped.connect(self.shelf.add)
        self.list.itemDoubleClicked.connect(self._open)
        self.empty = _label("Seret file ke sini atau ke notch.\nFile tetap di tempat aslinya; "
                            "rak hanya menyimpan pintasannya.", "dim")
        self.empty.setAlignment(Qt.AlignCenter)
        self.btn_folder = _button("Buka folder", slot=self._open_folder)
        self.btn_remove = _button("Hapus dari rak", slot=self._remove)
        self.btn_clear = _button("Kosongkan rak", slot=self.shelf.clear)
        row = QHBoxLayout()
        row.addWidget(_label("Seret file keluar untuk menyalin.", "dim"))
        row.addStretch()
        for b in (self.btn_folder, self.btn_remove, self.btn_clear):
            row.addWidget(b)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(self.list, 1)
        box.addWidget(self.empty, 1)
        box.addLayout(row)
        self.setAcceptDrops(True)
        shelf.on_change(self.refresh)
        self.list.itemSelectionChanged.connect(self._buttons)
        self.refresh()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.shelf.add([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])

    def refresh(self):
        self.list.clear()
        for path in self.shelf.items:
            p = Path(path)
            if is_network(path):         # bisa tertahan lama kalau jaringan putus
                missing, icon = False, self.icons.icon(QFileIconProvider.File)
            else:
                missing, icon = self.shelf.missing(path), self.icons.icon(QFileInfo(path))
            item = QListWidgetItem(icon, (p.name or path) + ("\n(hilang)" if missing else ""))
            item.setData(Qt.UserRole, path)
            item.setToolTip(path)
            if missing:
                item.setForeground(QColor("#6b6e85"))
            self.list.addItem(item)
        has = bool(self.shelf.items)
        self.list.setVisible(has)
        self.empty.setVisible(not has)
        self._buttons()

    def _buttons(self):
        sel = bool(self.list.selectedItems())
        self.btn_folder.setEnabled(sel)
        self.btn_remove.setEnabled(sel)
        self.btn_clear.setEnabled(bool(self.shelf.items))

    def _selected(self):
        return [i.data(Qt.UserRole) for i in self.list.selectedItems()]

    def _open(self, item):
        background.open_path(item.data(Qt.UserRole))

    def _open_folder(self):
        for path in self._selected()[:1]:
            background.open_path(str(Path(path).parent))

    def _remove(self):
        for path in self._selected():
            self.shelf.remove(path)


# =================================================================== Timer
class TimerPage(QWidget):
    PRESETS = (1, 5, 10, 15, 25, 45, 60)

    def __init__(self, timer: TimerModel):
        super().__init__()
        self.timer = timer
        self.display = _label("", "big")
        self.display.setAlignment(Qt.AlignCenter)
        self.mode_group = QButtonGroup(self)
        self.btn_countdown = _button("Hitung mundur", "tab", lambda: self._mode(COUNTDOWN))
        self.btn_stopwatch = _button("Stopwatch", "tab", lambda: self._mode(STOPWATCH))
        for b in (self.btn_countdown, self.btn_stopwatch):
            b.setCheckable(True)
            self.mode_group.addButton(b)
        self.btn_start = _button("Mulai", "primary", self._toggle)
        self.btn_reset = _button("Ulang", slot=self._reset)
        self.btn_plus = _button("+1 menit", slot=lambda: self._add(60))

        top = QHBoxLayout()                           # semua baris rata tengah, seperti angkanya
        top.addStretch()
        top.addWidget(self.btn_countdown)
        top.addWidget(self.btn_stopwatch)
        top.addStretch()
        self.presets = QHBoxLayout()
        self.presets.addStretch()
        self.preset_buttons = []
        for m in self.PRESETS:
            b = _button(f"{m} mnt", slot=lambda _=False, m=m: self._preset(m))
            self.presets.addWidget(b)
            self.preset_buttons.append(b)
        self.presets.addStretch()
        ctl = QHBoxLayout()
        ctl.addStretch()
        for b in (self.btn_plus, self.btn_reset, self.btn_start):
            ctl.addWidget(b)
        ctl.addStretch()
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.addLayout(top)
        box.addWidget(self.display, 1)
        box.addLayout(self.presets)
        box.addLayout(ctl)
        self._tick = QTimer(self, interval=200)       # angka timer; hanya saat tampil
        self._tick.timeout.connect(self.refresh)
        self.refresh()

    def showEvent(self, e):
        self.refresh()
        self._tick.start()
        super().showEvent(e)

    def hideEvent(self, e):
        self._tick.stop()
        super().hideEvent(e)

    def _mode(self, mode):
        if mode != self.timer.mode:
            self.timer.set_mode(mode)
        self.refresh()

    def _preset(self, minutes):
        self.timer.set_duration(minutes * 60)
        self.timer.start()
        self.refresh()

    def _add(self, seconds):
        self.timer.add(seconds)
        self.refresh()

    def _toggle(self):
        self.timer.toggle()
        self.refresh()

    def _reset(self):
        self.timer.reset()
        self.refresh()

    def refresh(self):
        t = self.timer
        self.display.setText(t.display())
        countdown = t.mode == COUNTDOWN
        self.btn_countdown.setChecked(countdown)
        self.btn_stopwatch.setChecked(not countdown)
        for b in self.preset_buttons:
            b.setVisible(countdown)
        self.btn_plus.setVisible(countdown)
        self.btn_start.setText("Jeda" if t.running else ("Lanjut" if t.active else "Mulai"))
        self.btn_reset.setEnabled(t.active)


# =================================================================== Clip
class ClipPage(QWidget):
    def __init__(self, clip: ClipModel, copy_text):
        super().__init__()
        self.clip = clip
        self.copy_text = copy_text
        self.list = QListWidget()
        self.list.itemClicked.connect(self._copy)
        self.status = _label("Klik item untuk menyalinnya lagi. Riwayat hanya di memori, "
                             "tidak disimpan ke disk.", "dim")
        self.empty = _label("Belum ada teks yang disalin.\n"
                            "Teks yang Anda salin setelah Olympus berjalan muncul di sini.", "dim")
        self.empty.setAlignment(Qt.AlignCenter)
        row = QHBoxLayout()
        row.addWidget(self.status, 1)
        row.addWidget(_button("Hapus semua", slot=self._clear))
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(self.list, 1)
        box.addWidget(self.empty, 1)
        box.addLayout(row)
        self.refresh()

    def refresh(self):
        self.clip.expire()
        self.list.clear()
        now = time.time()
        for item in self.clip.items:
            mins = int((now - item.at) // 60)
            ago = "baru saja" if mins < 1 else (f"{mins} mnt lalu" if mins < 60 else f"{mins // 60} jam lalu")
            w = QListWidgetItem(f"{item.preview(90)}\n{ago}")
            w.setToolTip(item.text[:2000])
            w.setForeground(QColor(0, 0, 0, 0))         # teks digambar oleh baris di bawah
            self.list.addItem(w)
            # Isi putih, waktu kecil redup di bawahnya (dulu sama gaya, sulit dipindai).
            # Tinggi dihitung dari ukuran huruf lembar gaya (sizeHint dibuat sebelum gaya
            # terpasang, terlalu pendek: huruf berekor seperti "g" terpotong).
            f1, f2 = QFont(self.font()), QFont(self.font())
            f1.setPointSizeF(10)
            f2.setPointSizeF(8.5)
            h1, h2 = QFontMetrics(f1).height() + 6, QFontMetrics(f2).height() + 2
            row = QWidget()
            row.setAttribute(Qt.WA_TransparentForMouseEvents)
            v = QVBoxLayout(row)
            v.setContentsMargins(10, 4, 10, 4)
            v.setSpacing(0)
            top, low = _label(item.preview(90)), _label(ago, "time")
            top.setFixedHeight(h1)
            low.setFixedHeight(h2)
            v.addWidget(top)
            v.addWidget(low)
            w.setSizeHint(QSize(0, h1 + h2 + 8))
            self.list.setItemWidget(w, row)
        has = bool(self.clip.items)
        self.list.setVisible(has)
        self.empty.setVisible(not has)

    def _copy(self, w):
        idx = self.list.row(w)
        if 0 <= idx < len(self.clip.items):
            self.copy_text(self.clip.items[idx].text)
            self.status.setText("Disalin ke clipboard.")
            QTimer.singleShot(2000, lambda: self.status.setText(
                "Klik item untuk menyalinnya lagi. Riwayat hanya di memori, tidak disimpan ke disk."))

    def _clear(self):
        self.clip.clear()
        self.refresh()


# =================================================================== Sistem
class _InfoBridge(QObject):
    ready = Signal(list)


class SystemPage(QWidget):
    COLUMNS = 4

    def __init__(self, copy_text, snapshot=info.snapshot):
        super().__init__()
        self.copy_text = copy_text
        self.snapshot = snapshot
        self.grid = QGridLayout()
        self.grid.setSpacing(8)
        self.cards: list[QPushButton] = []
        self.status = _label("Klik nilai untuk menyalin.", "dim")
        self.btn_all = _button("Salin semua (untuk tiket)", slot=self._copy_all)
        row = QHBoxLayout()
        row.addWidget(self.status, 1)
        row.addWidget(self.btn_all)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.addLayout(self.grid)
        box.addStretch()
        box.addLayout(row)
        self.rows: list[tuple[str, str]] = []
        self._bridge = _InfoBridge()
        self._bridge.ready.connect(self._show)
        self._busy = False
        self._timer = QTimer(self, interval=3000)
        self._timer.timeout.connect(self.refresh)

    def showEvent(self, e):
        self.refresh()
        self._timer.start()

    def hideEvent(self, e):
        self._timer.stop()

    def refresh(self):
        if self._busy:
            return
        self._busy = True

        def work():
            try:
                rows = self.snapshot()
            except Exception:
                log.exception("info sistem gagal")
                rows = []
            self._bridge.ready.emit(rows)
        threading.Thread(target=work, daemon=True).start()

    def _show(self, rows):
        self._busy = False
        self.rows = rows
        while len(self.cards) < len(rows):
            b = TwoLine()
            fm = QFontMetrics(b.font())
            b.setMinimumHeight(fm.lineSpacing() * 2 + 14)   # dua baris: label + nilai
            idx = len(self.cards)
            b.clicked.connect(lambda _=False, i=idx: self._copy(i))
            self.grid.addWidget(b, idx // self.COLUMNS, idx % self.COLUMNS)
            self.cards.append(b)
        for i, b in enumerate(self.cards):
            if i < len(rows):
                label, value = rows[i]
                b.set_lines(label, value)
                b.setVisible(True)
            else:
                b.setVisible(False)

    def _copy(self, i):
        if i < len(self.rows):
            self.copy_text(self.rows[i][1])
            self.status.setText(f"{self.rows[i][0]} disalin.")

    def _copy_all(self):
        text = "\n".join(f"{k}: {v}" for k, v in self.rows)
        if text:
            self.copy_text(text)
            self.status.setText("Semua info disalin.")


# =================================================================== jendela
class BigNotch(QWidget):
    closed = Signal()

    def __init__(self, send_command, timer: TimerModel, shelf: ShelfModel, clip: ClipModel):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle("Olympus")
        self.setStyleSheet(STYLE)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAcceptDrops(True)
        self.screen_ = None
        self.progress = 0.0
        self.current_tab = "musik"

        self.music = MusicPage(send_command)
        self.shelf_page = ShelfPage(shelf)
        self.timer_page = TimerPage(timer)
        self.clip_page = ClipPage(clip, self.copy_text)
        self.system_page = SystemPage(self.copy_text)
        self.pages = {"musik": self.music, "rak": self.shelf_page, "timer": self.timer_page,
                      "clip": self.clip_page, "sistem": self.system_page}

        self.stack = QStackedWidget()
        self.tab_group = QButtonGroup(self)
        self.tab_buttons = {}
        tabs = QHBoxLayout()
        tabs.setSpacing(6)
        for key, label in TABS:
            b = _button(label, "tab", lambda _=False, k=key: self.show_tab(k))
            b.setCheckable(True)
            self.tab_group.addButton(b)
            self.tab_buttons[key] = b
            tabs.addWidget(b)
            self.stack.addWidget(self.pages[key])
        tabs.addStretch()
        self.clock = _label("", "dim")
        tabs.addWidget(self.clock)
        tabs.addWidget(_button("✕", "close", self.close_big))

        self.content = QWidget(self)
        # Isi memudar masuk di akhir animasi buka (dan keluar di awal animasi tutup). Sebelumnya
        # isi tampil penuh sejak 60%: jendela masih lebih kecil, jadi isinya terpotong.
        self._fade = QGraphicsOpacityEffect(self.content)
        self._fade.setEnabled(False)
        self.content.setGraphicsEffect(self._fade)
        box = QVBoxLayout(self.content)
        box.setContentsMargins(24, 14, 24, 18)
        box.setSpacing(12)
        box.addLayout(tabs)
        box.addWidget(self.stack, 1)

        self._anim = QVariantAnimation(self)
        self._anim.setDuration(ANIM_MS)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._apply_progress)
        self._anim.finished.connect(self._anim_done)
        self._closing = False
        self.island = 0.0          # 1 = bentuk Dynamic Island (diatur NotchManager)
        self._leave = QTimer(self, singleShot=True, interval=CLOSE_AFTER_LEAVE_MS)
        self._leave.timeout.connect(self._maybe_close)
        self._clock_timer = QTimer(self, interval=1000)
        self._clock_timer.timeout.connect(self._update_clock)

    # ------------------------------------------------------------ buka/tutup
    def open_on(self, screen, tab: str = ""):
        self.screen_ = screen
        self.show_tab(tab or self.current_tab)
        self._closing = False
        self._update_clock()
        self._clock_timer.start()
        if not self.isVisible():
            self.progress = 0.0
            self._apply_progress(0.0)
            self.show()
        self.raise_()
        self.activateWindow()
        self.setFocus()
        self._animate(1.0)

    def close_big(self):
        if not self.isVisible() or self._closing:
            return
        self._closing = True
        self._leave.stop()
        self._animate(0.0)

    def _animate(self, target):
        self._anim.stop()
        self._anim.setStartValue(self.progress)
        self._anim.setEndValue(target)
        self._anim.start()

    def _anim_done(self):
        if self._closing:
            self.hide()
            self._clock_timer.stop()
            self._closing = False
            self.closed.emit()

    def _apply_progress(self, v):
        self.progress = float(v)
        w = round(COMPACT[0] + (BIG[0] - COMPACT[0]) * self.progress)
        h = round(COMPACT[1] + (BIG[1] - COMPACT[1]) * self.progress)
        geo = (self.screen_ or QGuiApplication.primaryScreen()).geometry()
        top = round(ISLAND_TOP * self.island)
        self.setGeometry(geo.x() + (geo.width() - w) // 2, geo.y() + top, w, h)
        self.content.setGeometry(0, 0, BIG[0], BIG[1])
        self.content.move((w - BIG[0]) // 2, 0)
        alpha = min(1.0, max(0.0, (self.progress - CONTENT_FROM) / (1 - CONTENT_FROM)))
        self.content.setVisible(alpha > 0.0)
        self._fade.setEnabled(alpha < 1.0)            # penuh: tanpa efek (digambar langsung)
        self._fade.setOpacity(alpha)
        self.update()

    def _maybe_close(self):
        if QGuiApplication.mouseButtons() != Qt.NoButton or self.geometry().contains(QCursor.pos()):
            return
        self.close_big()

    # ------------------------------------------------------------ isi
    def show_tab(self, key: str):
        if key not in self.pages:
            key = "musik"
        self.current_tab = key
        self.tab_buttons[key].setChecked(True)
        self.stack.setCurrentWidget(self.pages[key])
        if key == "clip":
            self.clip_page.refresh()

    def set_media(self, state, art):
        self.music.set_state(state, art)

    def copy_text(self, text: str):
        QGuiApplication.clipboard().setText(text)

    def _update_clock(self):
        now = datetime.now()
        self.clock.setText(f"{format_date(now, year=False)} · {format_clock(now)}")

    # ------------------------------------------------------------ event
    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.close_big()
        else:
            super().keyPressEvent(e)

    def enterEvent(self, e):
        self._leave.stop()

    def leaveEvent(self, e):
        if self.isVisible() and not self._closing:
            self._leave.start()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            self._leave.stop()
            self.show_tab("rak")
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.shelf_page.dropEvent(e)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = min(17 + (34 - 17) * self.progress, self.height() / 2)
        p.fillPath(notch_path(float(self.width()), float(self.height()), r, r * self.island),
                   QColor(0, 0, 0))
