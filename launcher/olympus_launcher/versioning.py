"""Aturan nama tag rilis.

Hanya tag berbentuk `vMAJOR.MINOR.PATCH` (angka saja, tanpa nol di depan)
yang dianggap rilis. Branch, tag pra-rilis, dan nama lain diabaikan.
"""
from __future__ import annotations

import re
from functools import total_ordering

_TAG_RE = re.compile(r"^v(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})$")


@total_ordering
class Version:
    __slots__ = ("major", "minor", "patch")

    def __init__(self, major: int, minor: int, patch: int):
        self.major, self.minor, self.patch = major, minor, patch

    @classmethod
    def parse_tag(cls, tag: str) -> "Version | None":
        """Kembalikan Version untuk nama tag yang sah, atau None."""
        m = _TAG_RE.fullmatch(tag)
        if not m:
            return None
        return cls(int(m.group(1)), int(m.group(2)), int(m.group(3)))

    @property
    def tag(self) -> str:
        return f"v{self.major}.{self.minor}.{self.patch}"

    def _key(self):
        return (self.major, self.minor, self.patch)

    def __eq__(self, other):
        return isinstance(other, Version) and self._key() == other._key()

    def __lt__(self, other):
        return self._key() < other._key()

    def __hash__(self):
        return hash(self._key())

    def __repr__(self):
        return f"Version({self.tag})"
