"""Thread latar yang memantau daya, VPN, dan koneksi internet.

Hasilnya diubah LiveDetector menjadi Activity dan dikirim lewat callback
(dari thread ini; UI meneruskannya ke thread GUI dengan sinyal Qt).
"""
from __future__ import annotations

import logging
import threading
from typing import Callable

from ..sysinfo import info
from .detector import Activity, LiveDetector

log = logging.getLogger("olympus.live")

POWER_VPN_EVERY_S = 2.0
INTERNET_EVERY_S = 6.0


class SystemMonitor:
    def __init__(self, on_activity: Callable[[Activity], None]):
        self.on_activity = on_activity
        self.detector = LiveDetector()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self):
        self._thread = threading.Thread(target=self._run, name="olympus-live", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def _emit(self, acts: list[Activity]):
        for a in acts:
            log.info("live activity: %s %s", a.text, a.detail)
            try:
                self.on_activity(a)
            except Exception:
                log.exception("callback live activity gagal")

    def _run(self):
        next_net = 0.0
        elapsed = 0.0
        while not self._stop.is_set():
            try:
                b = info.battery()
                if b is not None:
                    self._emit(self.detector.feed_power(*b))
                self._emit(self.detector.feed_vpn(info.vpn_interfaces(info.interface_stats())))
                if elapsed >= next_net:
                    self._emit(self.detector.feed_internet(info.internet_ok()))
                    next_net = elapsed + INTERNET_EVERY_S
            except Exception:
                log.exception("pemantauan sistem gagal")
            self._stop.wait(POWER_VPN_EVERY_S)
            elapsed += POWER_VPN_EVERY_S
