"""Pengerasan: path program sistem lengkap, cache pid, COM volume dibuat sekali."""
from __future__ import annotations

import os

from olympus import syspaths
from olympus.shell import winapi
from olympus.sysinfo import audio, screen


def test_system_programs_use_full_paths(monkeypatch):
    monkeypatch.setenv("SystemRoot", r"D:\Win")
    assert syspaths.system32("netsh.exe") == os.path.join(r"D:\Win", "System32", "netsh.exe")
    assert syspaths.powershell().endswith(os.path.join("WindowsPowerShell", "v1.0", "powershell.exe"))
    assert syspaths.explorer() == os.path.join(r"D:\Win", "explorer.exe")
    import pathlib
    src = pathlib.Path(__file__).resolve().parents[2] / "app" / "olympus"
    bare = [f"{p.relative_to(src)}" for p in src.rglob("*.py")
            if any(s in p.read_text(encoding="utf-8") for s in
                   ('["powershell"', '["netsh"', '["explorer.exe"', "['powershell'"))]
    assert not bare, f"program sistem tanpa path lengkap: {bare}"


def test_netsh_output_decoding():
    assert screen._decode("SSID : Kantor".encode()) == "SSID : Kantor"
    assert "Caf" in screen._decode("SSID : Café".encode("cp850"))   # code page konsol


def test_pid_caches_pruned():
    winapi._exe_cache.update({1: "a.exe", 2: "b.exe"})
    winapi._owner_cache.update({2: "b.exe", 3: "c.exe"})
    winapi._prune_pid_caches({2})
    assert winapi._exe_cache == {2: "b.exe"} and winapi._owner_cache == {2: "b.exe"}
    winapi._exe_cache.clear()
    winapi._owner_cache.clear()


def test_audio_wrapper_cached():
    assert audio._com() is audio._com()
    assert audio.clamp(1.7) == 1.0 and audio.clamp(-1) == 0.0
