"""Diagnosa ikon pecah/berbintik di Menu Mulai Olympus.

Jalankan dengan Python bawaan Olympus (PowerShell):
    & "$env:LOCALAPPDATA\\Olympus\\runtimes\\base\\python.exe" diag_ikon.py ChatGPT

Hasil: folder "olympus-diag" di Desktop berisi gambar mentah dari Windows dalam beberapa
tafsiran, plus statistik di layar. Tidak mengubah apa pun di Olympus.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

HOME = Path(os.environ["LOCALAPPDATA"]) / "Olympus"
CUR = (HOME / "state" / "current").read_text().strip()
sys.path[:0] = [str(HOME / "versions" / CUR / "app"), str(HOME / "versions" / CUR / "launcher")]

from PySide6.QtGui import QGuiApplication, QImage  # noqa: E402

app = QGuiApplication([])
from olympus.shell import apps, shellicon  # noqa: E402

name = (sys.argv[1] if len(sys.argv) > 1 else "ChatGPT").casefold()
out = Path(os.environ["USERPROFILE"]) / "Desktop" / "olympus-diag"
out.mkdir(parents=True, exist_ok=True)
print(f"Olympus {CUR}; hasil di {out}")

items = [i for i in apps.scan_shortcuts(apps.start_menu_dirs()) + apps.store_apps()
         if name in i.name.casefold()]
if not items:
    print("tidak ada aplikasi dengan nama itu")
captured = {}
orig = shellicon.hbitmap_bytes_to_image


def capture(data, w, h):
    captured["raw"] = (bytes(data), w, h)
    return orig(data, w, h)


shellicon.hbitmap_bytes_to_image = capture
for n, it in enumerate(items):
    src = it.launch if it.launch.startswith("shell:") else it.icon
    captured.clear()
    final = shellicon.icon_image(src, 96)
    tag = f"{n}-{''.join(c for c in it.name if c.isalnum())[:20]}"
    print(f"\n[{tag}] {it.name}\n  sumber: {src}")
    if "raw" not in captured:
        print("  Windows tidak memberi gambar")
        continue
    data, w, h = captured["raw"]
    px = [(data[i], data[i + 1], data[i + 2], data[i + 3]) for i in range(0, len(data), 4)]
    a0 = sum(1 for p in px if p[3] == 0)
    a0_colored = sum(1 for p in px if p[3] == 0 and max(p[:3]) > 0)
    over = sum(1 for p in px if max(p[:3]) > p[3])
    partial = sum(1 for p in px if 0 < p[3] < 255)
    print(f"  {w}x{h}, alfa=0: {a0} (berwarna {a0_colored}), alfa sebagian: {partial}, "
          f"warna>alfa: {over}, format dipilih: {final.format() if final else None}")
    for fmt, label in ((QImage.Format_ARGB32, "lurus"), (QImage.Format_ARGB32_Premultiplied, "premul"),
                       (QImage.Format_RGB32, "tanpa-alfa")):
        QImage(data, w, h, w * 4, fmt).copy().save(str(out / f"{tag}-{label}.png"))
    if final is not None:
        final.save(str(out / f"{tag}-hasil.png"))
print("\nSelesai. Kirim screenshot teks di atas dan isi folder olympus-diag.")
