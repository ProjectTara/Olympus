"""Titik masuk aplikasi: `python -m olympus` (biasanya dijalankan oleh peluncur)."""
from __future__ import annotations

import logging
import os
import sys

from olympus_launcher import instance
from olympus_launcher.state import Layout

from . import APP_NAME, VERSION
from .config import Config
from .log import setup_logging


def main() -> int:
    layout = Layout().ensure()
    setup_logging(layout.logs)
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
    from .ui.tray import TrayApp

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)

    notches = NotchManager(default_backend(), config, layout)
    notches.start()
    shell = ShellManager(config, layout)
    tray = TrayApp(app, layout, config, notches, shell)
    shell.apply_config()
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
    shell.shutdown()          # selalu kembalikan taskbar asli sebelum keluar
    notches.shutdown()
    log.info("%s %s keluar dengan kode %s", APP_NAME, VERSION, rc)
    return rc


if __name__ == "__main__":
    sys.exit(main())
