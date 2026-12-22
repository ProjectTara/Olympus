"""Titik masuk aplikasi: `python -m olympus` (biasanya dijalankan oleh peluncur)."""
from __future__ import annotations

import logging
import os
import sys

from olympus_launcher import instance
from olympus_launcher.state import Layout

from . import APP_NAME, VERSION, diag
from .config import Config
from .log import setup_logging


def main() -> int:
    layout = Layout().ensure()
    setup_logging(layout.logs)
    diag.enable_crash_log(layout.logs)
    log = logging.getLogger("olympus")
    log.info("%s %s mulai (Python %s)", APP_NAME, VERSION, sys.version.split()[0])
    if not instance.claim():
        log.info("Olympus sudah berjalan; proses kedua keluar")
        return 0
    config = Config(layout.config / "settings.json").load()

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from .media.backend import default_backend
    from .notch.manager import NotchManager
    from .shell.manager import ShellManager
    from .session import SessionEndFilter, SessionWindow
    from .ui.tray import TrayApp
    from . import identity

    # Sebelum jendela pertama: Windows mengenali proses ini sebagai "Olympus", bukan Python.
    aumid_ok = identity.set_process_id()
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)
    if aumid_ok:
        identity.register(layout.state)     # nama + ikon notifikasi (registri pengguna)
    # Macet dicatat + heartbeat untuk peluncur. Mulai saat event loop berjalan (persiapan
    # jendela di bawah bukan macet). OLYMPUS_STALL_S: batas lebih ketat untuk uji beban CI.
    watchdog = diag.StallWatchdog(layout.state,
                                  stall_s=float(os.environ.get("OLYMPUS_STALL_S") or diag.STALL_S))

    notches = NotchManager(default_backend(), config, layout)
    notches.start()
    shell = ShellManager(config, layout)
    tray = TrayApp(app, layout, config, notches, shell)
    tray.watchdog = watchdog
    # Mati / mulai ulang / keluar akun: taskbar asli dikembalikan sebelum Windows menghentikan
    # Olympus (session.py). Filter disimpan di variabel supaya tidak dibersihkan GC.
    session_filter = SessionEndFilter(shell.session_ending, layout.state)
    app.installNativeEventFilter(session_filter)
    session_window = SessionWindow(session_filter)   # jalur utama: beres-beres sebelum dijawab
    # Qt juga meneruskan WM_QUERYENDSESSION sebagai commitDataRequest, lalu menutup aplikasi
    # sendiri saat WM_ENDSESSION. Dua jalur ini dipakai bersama supaya tidak bergantung satu.
    app.commitDataRequest.connect(lambda _mgr: session_filter.handle(0x0011, 0))
    QTimer.singleShot(0, watchdog.start)
    # Tema: aksen ikut Windows, animasi ikut "Efek animasi" Windows; dicek berkala.
    from .ui import menustyle, theme
    look = theme.current()
    look.changed.connect(lambda: [w.update() for w in app.topLevelWidgets()])
    look.start()
    menustyle.install()
    shell.apply_config(reason="Olympus mulai")
    smoke = bool(os.environ.get("OLYMPUS_SMOKE_TEST"))
    if not config.existed and not smoke:
        QTimer.singleShot(800, tray.show_welcome)      # perangkat baru: wizard pertama kali
    else:
        QTimer.singleShot(1500, tray.show_first_run_hint)

    if smoke:
        # Dipakai CI: pastikan UI bisa dibuat, tandai sehat, lalu keluar.
        QTimer.singleShot(500, tray.mark_healthy)
        QTimer.singleShot(1000, lambda: app.exit(0))

    rc = app.exec()
    diag.crash_note(f"keluar dengan kode {rc}")
    shell.shutdown()          # selalu kembalikan taskbar asli sebelum keluar (paling awal)
    session_filter.app_closing()
    app.removeNativeEventFilter(session_filter)
    session_window.close()
    watchdog.stop()
    notches.shutdown()
    log.info("%s %s keluar dengan kode %s", APP_NAME, VERSION, rc)
    return rc


if __name__ == "__main__":
    sys.exit(main())
