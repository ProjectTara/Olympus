"""Menu klik kanan dan menu tray yang gelap dan membulat, serasi dengan pulau taskbar.

Semua menu Olympus memakai StyledMenu: gaya gelap dari lembar gaya, dan di Windows 11
sudutnya dibulatkan oleh DWM (DWMWA_WINDOW_CORNER_PREFERENCE). Windows 10 tetap bersudut siku. Sorotan memakai warna
aksen; saat aksen berubah, semua menu diberi gaya ulang.
"""
from __future__ import annotations

import logging
import sys

import weakref

from PySide6.QtWidgets import QMenu

from . import theme

log = logging.getLogger("olympus.ui.menu")


def menu_qss(accent) -> str:
    a = f"rgba({accent.red()},{accent.green()},{accent.blue()},0.38)"
    return f"""
QMenu {{ background: #1c1e2b; border: 1px solid rgba(255,255,255,0.10); padding: 6px;
         color: #f2f2f7; font-size: 10pt; }}
QMenu::item {{ padding: 7px 26px 7px 14px; border-radius: 7px; background: transparent; }}
QMenu::item:selected {{ background: {a}; color: #ffffff; }}
QMenu::item:disabled {{ color: #6b6e85; }}
QMenu::separator {{ height: 1px; background: rgba(255,255,255,0.10); margin: 5px 8px; }}
QMenu::indicator {{ width: 14px; height: 14px; left: 6px; }}
QMenu::right-arrow {{ width: 10px; height: 10px; right: 8px; }}
"""


def round_corners(hwnd: int) -> bool:
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes as wt
    DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND = 33, 2
    try:
        fn = ctypes.windll.dwmapi.DwmSetWindowAttribute
        fn.restype = ctypes.c_long
        fn.argtypes = [wt.HWND, wt.DWORD, ctypes.c_void_p, wt.DWORD]
        pref = ctypes.c_int(DWMWCP_ROUND)
        return fn(hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, ctypes.byref(pref), ctypes.sizeof(pref)) == 0
    except (OSError, AttributeError):
        return False               # Windows 10: atribut tidak dikenal, tetap siku


_menus: "weakref.WeakSet[StyledMenu]" = weakref.WeakSet()


class StyledMenu(QMenu):
    """QMenu bergaya Olympus. Submenu dari addMenu(judul) ikut bergaya dan membulat."""

    def __init__(self, *args):
        super().__init__(*args)
        self.setStyleSheet(menu_qss(theme.accent()))
        _menus.add(self)

    def addMenu(self, *args):
        if len(args) == 1 and isinstance(args[0], str):
            sub = StyledMenu(args[0], self)
            super().addMenu(sub)
            return sub
        return super().addMenu(*args)

    def showEvent(self, e):
        round_corners(int(self.winId()))
        super().showEvent(e)


def restyle():
    qss = menu_qss(theme.accent())
    for m in list(_menus):
        try:
            m.setStyleSheet(qss)
        except RuntimeError:                 # objek C++ sudah dihapus (induknya ditutup)
            _menus.discard(m)


_connected = False


# Berlaku untuk seluruh aplikasi: tooltip dan scrollbar bawaan Qt terang, tidak cocok dengan
# tema gelap Olympus. Hanya dua jenis widget ini yang disentuh.
GLOBAL_QSS = """
QToolTip { background: #1c1e2b; color: #f2f2f7; border: 1px solid rgba(255,255,255,0.12);
           border-radius: 6px; padding: 3px 8px; font-size: 9pt; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: rgba(255,255,255,0.18); border-radius: 3px;
                              min-height: 30px; }
QScrollBar::handle:vertical:hover { background: rgba(255,255,255,0.30); }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: rgba(255,255,255,0.18); border-radius: 3px;
                                min-width: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
"""


def install_global(app=None):
    from PySide6.QtWidgets import QApplication
    app = app or QApplication.instance()
    if app is not None and GLOBAL_QSS not in (app.styleSheet() or ""):
        app.setStyleSheet((app.styleSheet() or "") + GLOBAL_QSS)


def install():
    """Gaya ulang semua menu saat warna aksen berubah (dipanggil sekali saat mulai)."""
    global _connected
    install_global()
    if not _connected:
        theme.current().changed.connect(restyle)
        _connected = True
