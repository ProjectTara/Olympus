"""Antarmuka backend media dan backend palsu untuk tes/non-Windows."""
from __future__ import annotations

import sys
from typing import Callable, Protocol

from .model import MediaState

StateCallback = Callable[["MediaState | None"], None]

COMMANDS = ("play_pause", "next", "previous")


class MediaBackend(Protocol):
    def start(self, on_state: StateCallback) -> None: ...
    def stop(self) -> None: ...
    def command(self, name: str) -> None: ...


class FakeBackend:
    """Backend yang dikendalikan tes. Perintah dicatat di `commands`."""

    def __init__(self):
        self.on_state: StateCallback | None = None
        self.commands: list[str] = []
        self.state: MediaState | None = None

    def start(self, on_state: StateCallback) -> None:
        self.on_state = on_state
        on_state(self.state)

    def stop(self) -> None:
        self.on_state = None

    def command(self, name: str) -> None:
        if name not in COMMANDS:
            raise ValueError(name)
        self.commands.append(name)

    def push(self, state: MediaState | None):
        self.state = state
        if self.on_state:
            self.on_state(state)


class NullBackend:
    """Dipakai kalau SMTC tidak tersedia (Linux, atau winrt gagal dimuat)."""

    def start(self, on_state: StateCallback) -> None:
        on_state(None)

    def stop(self) -> None:
        pass

    def command(self, name: str) -> None:
        pass


def default_backend() -> MediaBackend:
    if sys.platform != "win32":
        return NullBackend()
    try:
        from .smtc import SmtcBackend
    except Exception:  # winrt tidak terpasang atau rusak: aplikasi tetap jalan
        import logging
        logging.getLogger("olympus.media").exception("SMTC tidak tersedia")
        return NullBackend()
    return SmtcBackend()
