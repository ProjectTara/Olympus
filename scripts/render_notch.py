"""Gambar notch dalam beberapa keadaan ke PNG (Qt offscreen) untuk cek visual.

    QT_QPA_PLATFORM=offscreen python scripts/render_notch.py keluaran/
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "launcher"), str(ROOT / "app")]

from PySide6.QtCore import QBuffer, QIODevice, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from olympus.media.model import MediaState  # noqa: E402
from olympus.notch import avoid  # noqa: E402
from olympus.notch.window import NotchWindow  # noqa: E402


def demo_art() -> bytes:
    img = QImage(256, 256, QImage.Format_ARGB32)
    p = QPainter(img)
    g = QLinearGradient(0, 0, 256, 256)
    g.setColorAt(0, QColor("#ff9a5a"))
    g.setColorAt(0.55, QColor("#ff4f8b"))
    g.setColorAt(1, QColor("#7b5cff"))
    p.fillRect(0, 0, 256, 256, g)
    p.end()
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return bytes(buf.data())


def snapshot(win: NotchWindow, path: Path, scale: int = 2):
    """Notch di atas latar gelap, diperbesar supaya detail terlihat."""
    canvas = QImage(520 * scale, 140 * scale, QImage.Format_ARGB32)
    canvas.fill(QColor("#1d2030"))
    p = QPainter(canvas)
    p.scale(scale, scale)
    p.fillRect(0, 0, 520, 46, QColor("#11131d"))  # strip tab browser palsu
    p.drawPixmap(int((520 - win.width()) / 2), 0, win.grab())
    p.end()
    canvas.save(str(path))


def main(out: Path):
    from olympus.notch.window import NotchSettings
    out.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication([])
    win = NotchWindow(app.primaryScreen(), NotchSettings())
    win.start()

    def settle():
        for a in (win._anim_expand, win._anim_yield):
            a.stop()
        win._relayout()
        app.processEvents()

    shots = []

    def shot(name):
        settle()
        snapshot(win, out / f"{name}.png")
        shots.append(name)

    shot("1_jam")
    win.expand = 1.0
    shot("2_kartu_jam")
    win.expand = 0.0
    win.set_state(MediaState(title="Lagu Fokus Pagi dengan Judul yang Cukup Panjang",
                             artist="Artis Contoh", source="Spotify", playing=True,
                             position=74, duration=232, art=demo_art()))
    shot("3_kecil_media_jam")
    win.expand = 1.0
    shot("4_kartu_media")
    win.set_state(MediaState(title="Perunggu - 33x (Video Lirik)", artist="Perunggu Official",
                             source="Brave", playing=True))
    shot("5_kartu_tanpa_timeline")
    win.expand = 0.0
    win.mode = avoid.YIELD
    win.yield_ = 1.0
    shot("6_mengalah_garis")
    win.shutdown()
    print("\n".join(str(out / f"{s}.png") for s in shots))


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "notch-render"))
