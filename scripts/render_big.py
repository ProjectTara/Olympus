"""Gambar notch besar (setiap tab), Live Activity, dan strip ke PNG untuk cek visual.

    QT_QPA_PLATFORM=offscreen python scripts/render_big.py keluaran/
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "launcher"), str(ROOT / "app"), str(ROOT / "scripts")]

from PySide6.QtGui import QColor, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from render_notch import demo_art  # noqa: E402


def canvas_shot(widget, path: Path, w=760, h=330, scale=2):
    img = QImage(w * scale, h * scale, QImage.Format_ARGB32)
    img.fill(QColor("#1d2030"))
    p = QPainter(img)
    p.scale(scale, scale)
    p.fillRect(0, 0, w, 46, QColor("#11131d"))
    p.drawPixmap(int((w - widget.width()) / 2), 0, widget.grab())
    p.end()
    img.save(str(path))


def main(out: Path):
    out.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication([])
    from olympus.config import Config
    from olympus.live.detector import Activity, BLUE, GREEN, RED
    from olympus.media.backend import FakeBackend
    from olympus.media.model import MediaState
    from olympus.notch.manager import NotchManager
    from olympus_launcher.state import Layout

    tmp = Path(tempfile.mkdtemp())
    config = Config(tmp / "settings.json").load()
    fake = FakeBackend()
    m = NotchManager(fake, config, Layout(tmp).ensure(), system_monitor=False)
    m.start()
    fake.push(MediaState(title="Lagu Fokus Pagi", artist="Artis Contoh", album="Album Contoh",
                         source="Spotify", playing=True, position=74, duration=232, art=demo_art()))
    app.processEvents()
    w = next(iter(m.windows.values()))

    def finish():
        for a in (m.big._anim,) if m.big else ():
            if a.state() == a.State.Running:
                a.setCurrentTime(a.duration())
        app.processEvents()

    for f in ("Laporan Insiden.pdf", "foto-rak-server.jpg", "config-switch.txt"):
        (tmp / f).write_text("x")
    m.shelf.add([tmp / "Laporan Insiden.pdf", tmp / "foto-rak-server.jpg", tmp / "config-switch.txt",
                 tmp / "lama.xlsx"])
    m.clip.add("ipconfig /all")
    m.clip.add("Halo, tiket Anda #4821 sudah kami tangani. Mohon restart laptop lalu coba lagi.")
    m.clip.add("10.20.4.57")

    m.open_big(w, "musik")
    finish()
    shots = []
    for tab in ("musik", "rak", "timer", "clip", "sistem"):
        m.big.show_tab(tab)
        if tab == "timer":
            m.timer.set_duration(25 * 60)
            m.timer.start()
            m.big.timer_page.refresh()
        if tab == "sistem":
            m.big.system_page.snapshot = lambda: [
                ("Hostname", "PC-ITS-0421"), ("Pengguna", "yosaria"), ("Alamat IP", "10.20.4.57"),
                ("Wi-Fi", "Kantor JB"), ("VPN", "Mati"), ("CPU", "12%"),
                ("RAM", "61% · 9,8 GB / 16,0 GB"), ("Disk C:", "120,4 GB kosong dari 476,3 GB"),
                ("Menyala", "3 hari 4 jam")]
            m.big.system_page._show(m.big.system_page.snapshot())
        app.processEvents()
        canvas_shot(m.big, out / f"big_{tab}.png")
        shots.append(f"big_{tab}")
    m.big.close_big()
    finish()

    for i, act in enumerate([Activity("daya", "bolt", "Mengisi daya", "78%", GREEN),
                             Activity("internet", "wifi_off", "Internet terputus", "", RED),
                             Activity("vpn", "shield", "VPN aktif", "PANGP Virtual Ethernet", BLUE)]):
        w.show_activity(act)
        w._anim_live.setCurrentTime(w._anim_live.duration())
        app.processEvents()
        canvas_shot(w, out / f"live_{i}.png", h=90)
        shots.append(f"live_{i}")
    w.clear_activity()
    w._anim_live.setCurrentTime(w._anim_live.duration())
    app.processEvents()
    canvas_shot(w, out / "notch_timer.png", h=90)
    shots.append("notch_timer")
    m.shutdown()
    print("\n".join(str(out / f"{s}.png") for s in shots))


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "big-render"))
