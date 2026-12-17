"""Status adaptor jaringan tanpa memegang GIL (pengganti psutil.net_if_stats di Windows)."""
import sys

import pytest


def test_netif_rows_skip_filters_and_merge():
    from olympus.sysinfo import netif

    def row(name, up, flags=0):
        r = netif.MIB_IF_ROW2()
        data = name.encode("utf-16-le")
        for i in range(0, len(data), 2):
            r.Alias[i // 2] = data[i] | (data[i + 1] << 8)
        r.OperStatus = 1 if up else 2
        r.InterfaceAndOperStatusFlags = flags
        return r

    rows = [row("Wi-Fi", True, 1), row("Wi-Fi-WFP Native MAC Layer LightWeight Filter-0000", True, 2),
            row("FortiClient VPN", False), row("FortiClient VPN", True), row("Ethernet 2", False)]
    assert netif.rows_to_stats(rows) == {"Wi-Fi": True, "FortiClient VPN": True, "Ethernet 2": False}


@pytest.mark.skipif(sys.platform != "win32", reason="Windows")
def test_netif_matches_windows_adapters():
    import psutil
    from olympus.sysinfo import netif
    mine = netif.interface_stats()
    assert mine and any("loopback" in n.lower() for n in mine)
    theirs = psutil.net_if_stats()
    common = set(mine) & set(theirs)
    assert common, (sorted(mine), sorted(theirs))
    assert all(mine[n] == theirs[n].isup for n in common)
