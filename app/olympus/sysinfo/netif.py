"""Status adaptor jaringan lewat GetIfTable2 (iphlpapi) dengan ctypes.

Pengganti psutil.net_if_stats(). psutil memanggil API jaringan Windows sambil MEMEGANG
GIL Python. Di laptop dengan banyak adaptor (VPN, Hyper-V) panggilan itu bisa makan
beberapa detik, dan selama itu thread GUI ikut berhenti walaupun psutil dipanggil dari
thread latar (log 17 Des 2026: macet 4,6 detik, thread GUI di EnumWindows menunggu GIL,
thread live di net_if_stats). ctypes melepas GIL selama panggilan Windows berjalan.
"""
from __future__ import annotations

import ctypes
import sys

IF_OPER_STATUS_UP = 1
FILTER_INTERFACE = 0x02     # bit InterfaceAndOperStatusFlags: lapisan filter (WFP, QoS, ...)


class MIB_IF_ROW2(ctypes.Structure):
    _fields_ = [
        ("InterfaceLuid", ctypes.c_uint64), ("InterfaceIndex", ctypes.c_uint32),
        ("InterfaceGuid", ctypes.c_ubyte * 16),
        ("Alias", ctypes.c_uint16 * 257), ("Description", ctypes.c_uint16 * 257),
        ("PhysicalAddressLength", ctypes.c_uint32), ("PhysicalAddress", ctypes.c_ubyte * 32),
        ("PermanentPhysicalAddress", ctypes.c_ubyte * 32),
        ("Mtu", ctypes.c_uint32), ("Type", ctypes.c_uint32), ("TunnelType", ctypes.c_int32),
        ("MediaType", ctypes.c_int32), ("PhysicalMediumType", ctypes.c_int32),
        ("AccessType", ctypes.c_int32), ("DirectionType", ctypes.c_int32),
        ("InterfaceAndOperStatusFlags", ctypes.c_ubyte),
        ("OperStatus", ctypes.c_int32), ("AdminStatus", ctypes.c_int32),
        ("MediaConnectState", ctypes.c_int32), ("NetworkGuid", ctypes.c_ubyte * 16),
        ("ConnectionType", ctypes.c_int32),
        ("TransmitLinkSpeed", ctypes.c_uint64), ("ReceiveLinkSpeed", ctypes.c_uint64),
    ] + [(n, ctypes.c_uint64) for n in (
        "InOctets", "InUcastPkts", "InNUcastPkts", "InDiscards", "InErrors", "InUnknownProtos",
        "InUcastOctets", "InMulticastOctets", "InBroadcastOctets", "OutOctets", "OutUcastPkts",
        "OutNUcastPkts", "OutDiscards", "OutErrors", "OutUcastOctets", "OutMulticastOctets",
        "OutBroadcastOctets", "OutQLen")]


assert ctypes.sizeof(MIB_IF_ROW2) == 1352, ctypes.sizeof(MIB_IF_ROW2)


def _text(arr) -> str:
    chars = []
    for c in arr:
        if c == 0:
            break
        chars.append(c)
    return bytes((ctypes.c_uint16 * len(chars))(*chars)).decode("utf-16-le", "replace")


def rows_to_stats(rows) -> dict[str, bool]:
    """{alias: aktif?}, tanpa lapisan filter. Terpisah supaya bisa dites di luar Windows."""
    out: dict[str, bool] = {}
    for r in rows:
        if r.InterfaceAndOperStatusFlags & FILTER_INTERFACE:
            continue
        name = _text(r.Alias)
        if name:
            out[name] = out.get(name, False) or r.OperStatus == IF_OPER_STATUS_UP
    return out


def interface_stats() -> dict[str, bool]:
    if sys.platform != "win32":
        return {}
    iphlp = ctypes.WinDLL("iphlpapi")
    table = ctypes.c_void_p()
    if iphlp.GetIfTable2(ctypes.byref(table)) != 0 or not table:
        return {}
    try:
        n = ctypes.c_uint32.from_address(table.value).value
        rows = (MIB_IF_ROW2 * n).from_address(table.value + 8)
        return rows_to_stats(rows)
    finally:
        iphlp.FreeMibTable(table)
