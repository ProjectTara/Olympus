"""Lirik tersinkron (LRC) dari LRCLIB untuk lagu yang sedang diputar.

Yang dikirim ke lrclib.net hanya judul, artis, album, dan durasi lagu. Lirik TIDAK disimpan
ke disk: hanya lirik lagu yang sedang diputar yang ada di memori, dan diganti saat lagu
berganti. Tidak ketemu, tidak tersinkron, atau offline: tidak ada lirik (notch seperti biasa).

Bagian ini murni Python (tanpa Qt) supaya mudah dites; jaringan lewat `fetch`.
"""
from __future__ import annotations

import bisect
import json
import logging
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

log = logging.getLogger("olympus.media.lyrics")

API = "https://lrclib.net/api"
TIMEOUT_S = 6.0
MAX_BYTES = 2 * 1024 * 1024    # jawaban lebih besar dari ini dianggap rusak
DURATION_SLACK_S = 3.0        # hasil pencarian: durasi boleh beda sekian detik
LINE_MAX_S = 6.0              # baris terakhir / jeda panjang: karaoke penuh setelah sekian detik

_TAG = re.compile(r"\[(\d{1,3}):(\d{1,2})(?:[.:](\d{1,3}))?\]")


@dataclass(frozen=True)
class Lyrics:
    times: tuple[float, ...]      # detik mulai tiap baris, urut
    lines: tuple[str, ...]

    def __len__(self) -> int:
        return len(self.lines)

    def index_at(self, pos: float | None) -> int:
        """Baris yang sedang dinyanyikan (-1 = belum mulai)."""
        if pos is None:
            return -1
        return bisect.bisect_right(self.times, pos + 0.05) - 1

    def line_at(self, pos: float | None) -> tuple[int, str, float]:
        """(indeks, teks, 0..1 bagian baris yang sudah dinyanyikan). Baris kosong = jeda."""
        i = self.index_at(pos)
        if i < 0:
            return -1, "", 0.0
        start = self.times[i]
        end = self.times[i + 1] if i + 1 < len(self.times) else start + LINE_MAX_S
        end = min(end, start + LINE_MAX_S)
        frac = (pos - start) / (end - start) if end > start else 1.0
        return i, self.lines[i], min(1.0, max(0.0, frac))

    def text(self, i: int) -> str:
        return self.lines[i] if 0 <= i < len(self.lines) else ""


def parse_lrc(text: str) -> Lyrics | None:
    """LRC ('[01:02.34]baris') ke Lyrics. Tanpa baris bertanda waktu: None."""
    rows: list[tuple[float, str]] = []
    for raw in (text or "").splitlines():
        tags = list(_TAG.finditer(raw))
        if not tags or tags[0].start() != 0:
            continue
        line = raw[tags[-1].end():].strip()
        for m in tags:
            frac = m.group(3) or "0"
            t = int(m.group(1)) * 60 + int(m.group(2)) + int(frac) / (10 ** len(frac))
            rows.append((t, line))
    if not rows:
        return None
    rows.sort(key=lambda r: r[0])
    if not any(line for _t, line in rows):
        return None
    return Lyrics(tuple(t for t, _l in rows), tuple(line for _t, line in rows))


def _context():
    """Sertifikat dari penyimpanan Windows (PC kantor dengan proxy SSL), cadangan bawaan."""
    try:
        import truststore
        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except Exception:
        return ssl.create_default_context()


def _get(path: str, params: dict, user_agent: str, opener=None):
    url = f"{API}/{path}?" + urllib.parse.urlencode({k: v for k, v in params.items() if v})
    req = urllib.request.Request(url, headers={"User-Agent": user_agent, "Accept": "application/json"})
    if opener is not None:
        return opener(req)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S, context=_context()) as r:
            data = r.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise ValueError("jawaban lrclib terlalu besar")
            return json.loads(data.decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def fetch(title: str, artist: str, album: str = "", duration: float | None = None,
          user_agent: str = "Olympus", opener=None) -> Lyrics | None:
    """Cari lirik tersinkron. Galat jaringan dilempar; tidak ketemu = None.

    `opener(request) -> dict/list/None` menggantikan jaringan (tes)."""
    title, artist = (title or "").strip(), (artist or "").strip()
    if not title or not artist:
        return None
    if duration:
        got = _get("get", {"track_name": title, "artist_name": artist, "album_name": album,
                           "duration": round(duration)}, user_agent, opener)
        found = parse_lrc((got or {}).get("syncedLyrics") or "") if isinstance(got, dict) else None
        if found is not None:
            return found
    results = _get("search", {"track_name": title, "artist_name": artist}, user_agent, opener)
    for item in results if isinstance(results, list) else []:
        if not isinstance(item, dict) or not item.get("syncedLyrics"):
            continue
        d = item.get("duration")
        if duration and isinstance(d, (int, float)) and abs(d - duration) > DURATION_SLACK_S:
            continue
        found = parse_lrc(item["syncedLyrics"])
        if found is not None:
            return found
    return None
