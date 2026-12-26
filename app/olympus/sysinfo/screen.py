"""Kecerahan layar laptop dan nama Wi-Fi. Keduanya dibaca di thread latar.

- Kecerahan: WMI (WmiMonitorBrightness) lewat PowerShell; hanya layar internal laptop yang
  punya kelas ini, monitor biasa memberi None (slider disembunyikan).
- Wi-Fi: `netsh wlan show interfaces` (tanpa admin); None kalau tidak tersambung Wi-Fi.
"""
from __future__ import annotations

import logging
import re
import subprocess
import sys

log = logging.getLogger("olympus.sysinfo.screen")
NO_WINDOW = 0x08000000


def _run(args: list[str], timeout: float = 6.0) -> str | None:
    if sys.platform != "win32":
        return None
    try:
        out = subprocess.run(args, capture_output=True, timeout=timeout, creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode != 0:
        return None
    return out.stdout.decode("utf-8", "replace") if out.stdout else ""


def _ps(script: str) -> str | None:
    return _run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script])


def parse_brightness(text: str | None) -> int | None:
    if not text:
        return None
    m = re.search(r"\d+", text)
    return max(0, min(100, int(m.group()))) if m else None


def read_brightness() -> int | None:
    return parse_brightness(_ps(
        "(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness "
        "-ErrorAction Stop | Select-Object -First 1).CurrentBrightness"))


def set_brightness(value: int) -> bool:
    v = max(0, min(100, int(value)))
    return _ps("Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods "
               f"-ErrorAction Stop | Invoke-CimMethod -MethodName WmiSetBrightness "
               f"-Arguments @{{Timeout=1; Brightness={v}}} | Out-Null") is not None


def parse_wifi(text: str | None) -> str | None:
    """SSID dari `netsh wlan show interfaces` (label 'SSID' sama di semua bahasa Windows;
    'BSSID' dilewati). Hanya kalau statusnya tersambung (ada SSID)."""
    if not text:
        return None
    for line in text.splitlines():
        m = re.match(r"\s*SSID\s*:\s*(.+?)\s*$", line)
        if m:
            return m.group(1) or None
    return None


def read_wifi() -> str | None:
    return parse_wifi(_run(["netsh", "wlan", "show", "interfaces"]))
