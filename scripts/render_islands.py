"""Gambar pulau taskbar dengan data contoh ke pulau.png (Qt offscreen)."""
import sys, os
from pathlib import Path as _P; _R=_P(__file__).resolve().parents[1]; sys.path[:0]=[str(_R/'launcher'),str(_R/'app'),str(_R/'tests'/'app')]
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage, QPainter, QColor
app=QApplication([])
from test_shell_ui import FakeApi
from olympus.shell.islands import IslandsWindow
from olympus.shell.pins import PinStore
from olympus.shell.model import Pin, WinInfo
import tempfile, pathlib
t=pathlib.Path(tempfile.mkdtemp())
api=FakeApi()
pins=PinStore(t/"p.json").load(import_from=t/"x")
pins.pins=[Pin("C:\\Windows\\explorer.exe","","File Explorer"),Pin("C:\\Chrome\\chrome.exe","","Chrome")]
api.windows=[WinInfo(11,"Portal","C:\\Chrome\\chrome.exe"),WinInfo(12,"Wiki","C:\\Chrome\\chrome.exe"),WinInfo(13,"Teams","C:\\T\\ms-teams.exe"),WinInfo(14,"Notepad","C:\\W\\notepad.exe")]
api.fg=13
w=IslandsWindow(app.primaryScreen(),pins,api)
w.status={"online":True,"vpn":True,"battery":(True,78)}
w.start(); w.refresh_status = lambda: None
w.status={"online":True,"vpn":True,"battery":(True,78)}; w._relayout()
w.hover=("app",1); w.update()
img=QImage(w.width()*2, (w.height()+40)*2, QImage.Format_ARGB32); img.fill(QColor("#2a2f4a"))
p=QPainter(img); p.scale(2,2); p.drawPixmap(0,40,w.grab()); p.end()
img.save("pulau.png")
