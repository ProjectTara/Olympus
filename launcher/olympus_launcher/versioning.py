"""Aturan nama tag rilis.

Hanya tag berbentuk `vMAJOR.MINOR.PATCH` (angka saja, tanpa nol di depan)
yang dianggap rilis. Branch, tag pra-rilis, dan nama lain diabaikan.

Folder versi yang TERPASANG boleh juga bernama `vMAJOR.MINOR.PATCH-pratinjau.N`
(build pratinjau dari main, dipasang manual). Urutannya: v1.0.2 < v1.1.0-pratinjau.5
< v1.1.0-pratinjau.6 < v1.1.0. Jadi rilis resmi v1.1.0 menggantikan pratinjaunya,
sedangkan rilis lama (v1.0.2) tidak dianggap update untuk pratinjau v1.1.0.
"""
from __future__ import annotations

import re
from functools import total_ordering

_TAG_RE = re.compile(r"^v(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})$")
_INSTALLED_RE = re.compile(r"^v(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})"
                           r"(?:-pratinjau\.([1-9][0-9]{0,8}))?$")


@total_ordering
class Version:
    __slots__ = ("major", "minor", "patch", "pre")

    def __init__(self, major: int, minor: int, patch: int, pre: int | None = None):
        self.major, self.minor, self.patch = major, minor, patch
        self.pre = pre   # nomor build pratinjau, None untuk rilis

    @classmethod
    def parse_tag(cls, tag: str) -> "Version | None":
        """Kembalikan Version untuk nama tag yang sah, atau None."""
        m = _TAG_RE.fullmatch(tag)
        if not m:
            return None
        return cls(int(m.group(1)), int(m.group(2)), int(m.group(3)))

    @classmethod
    def parse_installed(cls, name: str) -> "Version | None":
        """Nama folder versi terpasang: tag rilis atau build pratinjau."""
        m = _INSTALLED_RE.fullmatch(name or "")
        if not m:
            return None
        pre = int(m.group(4)) if m.group(4) else None
        return cls(int(m.group(1)), int(m.group(2)), int(m.group(3)), pre)

    @property
    def tag(self) -> str:
        base = f"v{self.major}.{self.minor}.{self.patch}"
        return base if self.pre is None else f"{base}-pratinjau.{self.pre}"

    @property
    def is_preview(self) -> bool:
        return self.pre is not None

    def _key(self):
        # Pratinjau sebelum rilis dengan nomor yang sama.
        return (self.major, self.minor, self.patch,
                0 if self.pre is not None else 1, self.pre or 0)

    def __eq__(self, other):
        return isinstance(other, Version) and self._key() == other._key()

    def __lt__(self, other):
        return self._key() < other._key()

    def __hash__(self):
        return hash(self._key())

    def __repr__(self):
        return f"Version({self.tag})"
