"""Model data media yang sedang diputar. Murni Python, tanpa Qt dan tanpa winrt."""
from __future__ import annotations

import time
from dataclasses import dataclass, field

# Bagian AUMID (huruf kecil) -> nama yang ditampilkan.
_KNOWN_SOURCES = [
    ("spotify", "Spotify"),
    ("msedge", "Edge"),
    ("chrome", "Chrome"),
    ("brave", "Brave"),
    ("opera", "Opera"),
    ("vivaldi", "Vivaldi"),
    ("firefox", "Firefox"),
    ("308046b0af4a39cb", "Firefox"),
    ("zunemusic", "Media Player"),
    ("zunevideo", "Film & TV"),
    ("vlc", "VLC"),
    ("foobar2000", "foobar2000"),
    ("itunes", "iTunes"),
    ("applemusic", "Apple Music"),
    ("youtubemusic", "YouTube Music"),
]


def source_name(aumid: str) -> str:
    """Nama aplikasi yang rapi dari AppUserModelID SMTC (mis. 'Spotify.exe' -> 'Spotify')."""
    if not aumid:
        return ""
    low = aumid.lower()
    for key, name in _KNOWN_SOURCES:
        if key in low:
            return name
    base = aumid.replace("\\", "/").split("/")[-1].split("!")[0]
    if base.lower().endswith(".exe"):
        base = base[:-4]
    return base[:24]


def format_time(seconds: float | None) -> str:
    """Detik ke 'm:ss' atau 'j:mm:ss'. Nilai kosong atau negatif jadi '--:--'."""
    if seconds is None or seconds < 0:
        return "--:--"
    s = int(seconds)
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


@dataclass(frozen=True)
class MediaState:
    title: str
    artist: str = ""
    album: str = ""
    source: str = ""                 # nama aplikasi untuk ditampilkan
    playing: bool = False
    position: float | None = None    # detik, saat `sampled_at`
    duration: float | None = None    # detik
    sampled_at: float = field(default_factory=time.monotonic)
    can_prev: bool = True
    can_next: bool = True
    can_play_pause: bool = True
    art: bytes | None = field(default=None, repr=False)

    @property
    def track_key(self) -> tuple[str, str, str]:
        return (self.title, self.artist, self.album)

    def position_at(self, now: float | None = None) -> float | None:
        """Posisi saat ini. Saat diputar, posisi dihitung maju dari waktu sampel."""
        if self.position is None:
            return None
        pos = self.position
        if self.playing:
            pos += max(0.0, (time.monotonic() if now is None else now) - self.sampled_at)
        if self.duration:
            pos = min(pos, self.duration)
        return max(0.0, pos)

    def progress_at(self, now: float | None = None) -> float | None:
        """Kemajuan 0..1, atau None kalau durasi tidak diketahui."""
        pos = self.position_at(now)
        if pos is None or not self.duration or self.duration <= 0:
            return None
        return min(1.0, pos / self.duration)
