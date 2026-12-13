"""Timer hitung mundur dan stopwatch. Murni Python: waktu dari time.monotonic()."""
from __future__ import annotations

import math
import time

COUNTDOWN, STOPWATCH = "mundur", "stopwatch"


def format_clock_duration(seconds: float) -> str:
    """'4:59', '25:00', '1:02:03'. Hitung mundur dibulatkan ke atas supaya 0:00 = selesai."""
    s = max(0, int(seconds))
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


class TimerModel:
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self.mode = COUNTDOWN
        self.duration = 5 * 60.0
        self._accum = 0.0
        self._started: float | None = None
        self._finished_reported = False

    # ------------------------------------------------------------ status
    @property
    def running(self) -> bool:
        return self._started is not None

    def elapsed(self) -> float:
        extra = self._clock() - self._started if self._started is not None else 0.0
        return self._accum + extra

    def remaining(self) -> float:
        return max(0.0, self.duration - self.elapsed())

    def display(self) -> str:
        if self.mode == STOPWATCH:
            return format_clock_duration(self.elapsed())
        return format_clock_duration(math.ceil(self.remaining()))

    @property
    def active(self) -> bool:
        """Sedang jalan, atau dijeda di tengah jalan (perlu ditampilkan di notch)."""
        return self.running or self._accum > 0

    # ------------------------------------------------------------ aksi
    def set_mode(self, mode: str):
        if mode not in (COUNTDOWN, STOPWATCH):
            raise ValueError(mode)
        self.reset()
        self.mode = mode

    def set_duration(self, seconds: float):
        self.reset()
        self.duration = max(1.0, float(seconds))

    def add(self, seconds: float):
        """Tambah waktu ke hitung mundur yang sedang berjalan atau belum mulai."""
        self.duration = max(1.0, self.duration + seconds)
        self._finished_reported = False

    def start(self):
        if self._started is None:
            if self.mode == COUNTDOWN and self.remaining() <= 0:
                self.reset()
            self._started = self._clock()

    def pause(self):
        if self._started is not None:
            self._accum += self._clock() - self._started
            self._started = None

    def toggle(self):
        self.pause() if self.running else self.start()

    def reset(self):
        self._accum = 0.0
        self._started = None
        self._finished_reported = False

    def poll_finished(self) -> bool:
        """True sekali saja, tepat saat hitung mundur mencapai nol."""
        if self.mode != COUNTDOWN or not self.running or self.remaining() > 0:
            return False
        self.pause()
        self._accum = self.duration
        if self._finished_reported:
            return False
        self._finished_reported = True
        return True
