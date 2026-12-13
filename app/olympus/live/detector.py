"""Mengubah perubahan status sistem menjadi Live Activity. Murni Python.

Data pertama hanya menjadi patokan (tidak memunculkan aktivitas), supaya
saat Olympus baru jalan notch tidak langsung ramai.
"""
from __future__ import annotations

from dataclasses import dataclass

GREEN, RED, AMBER, BLUE, ORANGE = "#5fe39a", "#ff6b6b", "#ffc85a", "#7fb2ff", "#ff8a5c"

LOW_LEVELS = (20, 10)       # peringatan baterai, sekali per level
INTERNET_CONFIRM = 2        # hasil sama berturut-turut sebelum status internet dianggap berubah


@dataclass(frozen=True)
class Activity:
    kind: str           # "daya", "baterai", "internet", "vpn", "timer"
    icon: str           # "bolt", "battery", "wifi", "wifi_off", "shield", "timer"
    text: str
    detail: str = ""
    color: str = GREEN
    seconds: float = 3.5


class LiveDetector:
    def __init__(self):
        self._plugged: bool | None = None
        self._warned: set[int] = set()
        self._internet: bool | None = None
        self._pending_net: tuple[bool, int] | None = None
        self._vpn: frozenset[str] | None = None

    # ------------------------------------------------------------ daya
    def feed_power(self, plugged: bool, percent: int) -> list[Activity]:
        out = []
        if self._plugged is not None and plugged != self._plugged:
            if plugged:
                out.append(Activity("daya", "bolt", "Mengisi daya", f"{percent}%", GREEN))
            else:
                out.append(Activity("daya", "battery", "Charger dicabut", f"{percent}%", AMBER))
        if plugged:
            self._warned.clear()
        elif self._plugged is not None:
            for level in LOW_LEVELS:
                if percent <= level and level not in self._warned:
                    self._warned.add(level)
                    out.append(Activity("baterai", "battery", "Baterai lemah", f"{percent}%",
                                        RED, seconds=6))
                    break
        else:
            self._warned.update(l for l in LOW_LEVELS if percent <= l)  # patokan awal
        self._plugged = plugged
        return out

    # ------------------------------------------------------------ internet
    def feed_internet(self, ok: bool) -> list[Activity]:
        if self._internet is None:
            self._internet = ok
            return []
        if ok == self._internet:
            self._pending_net = None
            return []
        count = (self._pending_net[1] + 1) if self._pending_net and self._pending_net[0] == ok else 1
        self._pending_net = (ok, count)
        if count < INTERNET_CONFIRM:
            return []
        self._internet = ok
        self._pending_net = None
        if ok:
            return [Activity("internet", "wifi", "Tersambung kembali", "", GREEN)]
        return [Activity("internet", "wifi_off", "Internet terputus", "", RED, seconds=5)]

    # ------------------------------------------------------------ VPN
    def feed_vpn(self, names: list[str]) -> list[Activity]:
        now = frozenset(names)
        prev, self._vpn = self._vpn, now
        if prev is None or now == prev:
            return []
        if now and not prev:
            return [Activity("vpn", "shield", "VPN aktif", ", ".join(sorted(now)), BLUE)]
        if prev and not now:
            return [Activity("vpn", "shield", "VPN mati", "", AMBER)]
        return [Activity("vpn", "shield", "VPN berganti", ", ".join(sorted(now)), BLUE)]


def timer_done() -> Activity:
    return Activity("timer", "timer", "Timer selesai", "", ORANGE, seconds=8)
