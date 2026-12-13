"""Titik masuk aplikasi: `python -m olympus` (biasanya dijalankan oleh peluncur)."""
from __future__ import annotations

import logging
import os
import sys

from olympus_launcher.state import Layout

from . import APP_NAME, VERSION
from .config import Config
from .log import setup_logging


def main() -> int:
    layout = Layout().ensure()
    setup_logging(layout.logs)
    log = logging.getLogger("olympus")
    log.info("%s %s mulai (Python %s)", APP_NAME, VERSION, sys.version.split()[0])
    config = Config(layout.config / "settings.json").load()

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from .media.backend import default_backend
    from .notch.window import NotchWindow
    from .ui.tray import TrayApp

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)

    notch = NotchWindow(default_backend(), behavior=config["perilaku_notch"])
    notch.enabled = config["notch_aktif"]
    notch.start()
    tray = TrayApp(app, layout, config, notch)  # noqa: F841 (harus tetap hidup)

    if os.environ.get("OLYMPUS_SMOKE_TEST"):
        # Dipakai CI: pastikan UI bisa dibuat, tandai sehat, lalu keluar.
        QTimer.singleShot(500, tray.mark_healthy)
        QTimer.singleShot(1000, lambda: app.exit(0))

    rc = app.exec()
    notch.shutdown()
    log.info("%s %s keluar dengan kode %s", APP_NAME, VERSION, rc)
    return rc


if __name__ == "__main__":
    sys.exit(main())
