"""Informasi sistem untuk tab Sistem dan Live Activity. Tanpa admin.

Fungsi `parse_*`, `format_*`, dan `vpn_interfaces` murni (dites di semua OS).
Fungsi lain memanggil psutil/socket/netsh dan selalu aman kalau gagal.
"""
from __future__ import annotations

import getpass
import logging
import socket
import subprocess
import sys
import time

log = logging.getLogger("olympus.sysinfo")

_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0

# Potongan nama adaptor (huruf kecil) yang dianggap VPN.
VPN_HINTS = ("vpn", "tap-", "tap0", "tun", "wireguard", "wg", "ppp", "anyconnect", "globalprotect",
             "pangp", "fortinet", "forticlient", "openvpn", "zscaler", "nordlynx", "tailscale",
             "zerotier", "juniper", "pulse", "checkpoint", "sonicwall", "cisco")
NOT_VPN = ("loopback", "vethernet", "virtualbox", "vmware", "bluetooth", "teredo", "isatap")

INTERNET_TARGETS = (("1.1.1.1", 443), ("8.8.8.8", 53), ("www.msftconnecttest.com", 80))


def vpn_interfaces(stats: dict[str, bool]) -> list[str]:
    """Nama adaptor VPN yang aktif dari {nama: isup}."""
    found = []
    for name, up in stats.items():
        low = name.lower()
        if not up or any(x in low for x in NOT_VPN):
            continue
        if any(h in low for h in VPN_HINTS):
            found.append(name)
    return sorted(found)


def parse_netsh_ssid(text: str) -> str | None:
    """SSID dari keluaran `netsh wlan show interfaces` (baris 'SSID', bukan 'BSSID')."""
    for line in text.splitlines():
        key, sep, value = line.partition(":")
        if sep and key.strip() == "SSID":
            value = value.strip()
            return value or None
    return None


def format_bytes(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}".replace(".", ",")
        n /= 1024
    return ""


def format_uptime(seconds: float) -> str:
    s = int(max(0, seconds))
    d, rem = divmod(s, 86400)
    h, rem = divmod(rem, 3600)
    m = rem // 60
    if d:
        return f"{d} hari {h} jam"
    if h:
        return f"{h} jam {m} menit"
    return f"{m} menit"


def primary_ip() -> str | None:
    """IP lokal yang dipakai ke internet (tidak mengirim paket: UDP connect saja)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            ip = s.getsockname()[0]
            return None if ip.startswith("0.") else ip
    except OSError:
        return None


def wifi_ssid() -> str | None:
    if sys.platform != "win32":
        return None
    try:
        from .. import syspaths
        from .screen import _decode
        raw = subprocess.run([syspaths.system32("netsh.exe"), "wlan", "show", "interfaces"],
                             capture_output=True, timeout=3, creationflags=_NO_WINDOW).stdout
        out = _decode(raw or b"")
    except (OSError, subprocess.TimeoutExpired):
        return None
    return parse_netsh_ssid(out)


def interface_stats() -> dict[str, bool]:
    """{nama adaptor: aktif?}. Di Windows lewat ctypes (melepas GIL), bukan psutil: lihat netif.py."""
    try:
        if sys.platform == "win32":
            from . import netif
            return netif.interface_stats()
        import psutil
        return {name: st.isup for name, st in psutil.net_if_stats().items()}
    except Exception:
        log.exception("status adaptor jaringan gagal dibaca")
        return {}


def battery() -> tuple[bool, int] | None:
    """(dicolok, persen) atau None kalau tidak ada baterai."""
    try:
        import psutil
        b = psutil.sensors_battery()
    except Exception:
        return None
    if b is None:
        return None
    return bool(b.power_plugged), int(round(b.percent))


def internet_ok(targets=INTERNET_TARGETS, timeout: float = 1.5) -> bool:
    """True kalau salah satu tujuan bisa dihubungi lewat TCP."""
    for host, port in targets:
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return True
        except OSError:
            continue
    return False


def snapshot() -> list[tuple[str, str]]:
    """Daftar (label, nilai) untuk tab Sistem. Nilai '—' kalau tidak tersedia."""
    rows: list[tuple[str, str]] = []
    rows.append(("Hostname", socket.gethostname()))
    try:
        rows.append(("Pengguna", getpass.getuser()))
    except Exception:
        rows.append(("Pengguna", "—"))
    rows.append(("Alamat IP", primary_ip() or "—"))
    ssid = wifi_ssid()
    rows.append(("Wi-Fi", ssid or "—"))
    vpn = vpn_interfaces(interface_stats())
    rows.append(("VPN", ", ".join(vpn) if vpn else "Mati"))
    try:
        import psutil
        rows.append(("CPU", f"{psutil.cpu_percent(interval=None):.0f}%"))
        vm = psutil.virtual_memory()
        rows.append(("RAM", f"{vm.percent:.0f}% · {format_bytes(vm.used)} / {format_bytes(vm.total)}"))
        disk_root = "C:\\" if sys.platform == "win32" else "/"
        du = psutil.disk_usage(disk_root)
        # Singkat supaya muat di kartu notch besar: "120,4 / 256,0 GB".
        free, total = format_bytes(du.free), format_bytes(du.total)
        if free.split()[-1] == total.split()[-1]:
            free = free.rsplit(" ", 1)[0]
        rows.append((f"Disk {disk_root.rstrip(chr(92))} kosong", f"{free} / {total}"))
        rows.append(("Menyala", format_uptime(time.time() - psutil.boot_time())))
    except Exception:
        log.exception("psutil gagal")
    b = battery()
    if b:
        rows.append(("Baterai", f"{b[1]}%" + (" · mengisi" if b[0] else "")))
    return rows
