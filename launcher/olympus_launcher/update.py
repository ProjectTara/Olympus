"""Cek, verifikasi, dan siapkan versi baru. Pemasangan terjadi saat restart (oleh boot).

Urutan di `prepare` penting: tanda tangan diverifikasi SEBELUM ada file
yang ditulis, dan manifest diperiksa SEBELUM folder versi diberi nama final.
"""
from __future__ import annotations

import logging
import os
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

from . import fetch
from .gitobj import manifest_from_message, parse_tag
from .manifest import manifest_of_dir
from .sshsig import verify
from .state import Layout, file_lock, read_json
from .versioning import Version

log = logging.getLogger("olympus.launcher.update")


class UpdateError(Exception):
    """Update ditolak atau gagal. Pesannya ditampilkan ke pengguna."""


@dataclass(frozen=True)
class UpdateInfo:
    tag: str
    sha: str


def allowed_tag(tag: str, current: str, previews: bool = False) -> Version | None:
    """Versi tag yang boleh dipasang di atas `current`.

    Instalasi resmi hanya menerima tag rilis vX.Y.Z, kecuali pengguna memilih "Ikut versi
    pratinjau" (`previews`). Instalasi pratinjau selalu juga menerima tag pratinjau
    vX.Y.Z-pratinjau.N. Semuanya wajib bertanda tangan (diperiksa di prepare)."""
    cur = Version.parse_installed(current) if current else None
    if previews or (cur is not None and cur.is_preview):
        return Version.parse_installed(tag)
    return Version.parse_tag(tag)


def check(remote: str, current: str, bad: set[str], previews: bool = False) -> UpdateInfo | None:
    """Tag tertinggi yang boleh dipasang, lebih baru dari `current`, dan tidak ditandai buruk."""
    cur = Version.parse_installed(current) if current else None
    best: tuple[Version, str, str] | None = None
    for tag, sha in fetch.list_release_tags(remote).items():
        v = allowed_tag(tag, current, previews)
        if v is None or tag in bad or (cur is not None and v <= cur):
            continue
        if best is None or v > best[0]:
            best = (v, tag, sha)
    return UpdateInfo(best[1], best[2]) if best else None


def find_runtime(layout: Layout, runtime_id: str) -> Path | None:
    """Folder runtime dengan RUNTIME_ID yang cocok, atau None."""
    if not layout.runtimes.is_dir():
        return None
    for d in sorted(layout.runtimes.iterdir()):
        marker = d / "RUNTIME_ID"
        if marker.is_file() and marker.read_text(encoding="utf-8").strip() == runtime_id:
            return d
    return None


def prepare(layout: Layout, remote: str, info: UpdateInfo, current: str,
            keys: list[bytes], require_runtime: bool = True, previews: bool = False) -> Path:
    """Ambil dan verifikasi `info`, salin ke versions/<tag>, lalu tulis penunjuk pending."""
    new_v, cur_v = allowed_tag(info.tag, current, previews), Version.parse_installed(current)
    if new_v is None:
        raise UpdateError(f"nama tag bukan rilis (atau pratinjau di instalasi resmi): {info.tag}")
    if cur_v is not None and new_v <= cur_v:
        raise UpdateError(f"{info.tag} tidak lebih baru dari {current}; downgrade ditolak")
    if info.tag in layout.read_bad():
        raise UpdateError(f"{info.tag} pernah gagal jalan dan tidak dipasang lagi")

    with file_lock(layout.state / "update.lock"):
        repo = fetch.open_cache_repo(layout.repo)
        fetch.fetch_object(remote, repo, info.sha)
        _, raw = fetch.load_raw(repo, info.sha, "tag")

        tag = parse_tag(raw)
        signer = verify(tag.payload, tag.signature, keys)
        log.info("tanda tangan %s sah (kunci %s…)", info.tag, signer.hex()[:16])
        if tag.tag != info.tag:
            raise UpdateError(f"objek tag bernama {tag.tag}, tetapi ref-nya {info.tag}")
        if tag.object_type != "commit":
            raise UpdateError("tag rilis harus menunjuk ke commit")
        expected = manifest_from_message(tag.message)

        dest = layout.versions / info.tag
        if dest.exists():
            if manifest_of_dir(dest) == expected:
                log.info("%s sudah ada dan utuh; dipakai ulang", info.tag)
                _check_runtime(layout, dest, require_runtime)
                layout.write_pointer("pending", info.tag)
                return dest
            trash = layout.versions / f".trash-{info.tag}-{int(time.time())}"
            os.replace(dest, trash)
            log.warning("%s rusak; dipindah ke %s", info.tag, trash.name)

        staging = layout.versions / f".staging-{info.tag}-{os.getpid()}"
        if staging.exists():
            shutil.rmtree(staging)
        try:
            fetch.write_files(fetch.tree_files(repo, tag.object_sha), staging)
            got = manifest_of_dir(staging)
            if got != expected:
                raise UpdateError(f"manifest {info.tag} tidak cocok "
                                  f"(diharapkan {expected[:12]}…, didapat {got[:12]}…)")
            _check_runtime(layout, staging, require_runtime)
            os.replace(staging, dest)
        finally:
            if staging.exists():
                shutil.rmtree(staging, ignore_errors=True)

        layout.write_pointer("pending", info.tag)
        log.info("%s siap; dipasang saat restart", info.tag)
        return dest


def _check_runtime(layout: Layout, version_dir: Path, require_runtime: bool):
    rel = read_json(version_dir / "release.json", None)
    if not isinstance(rel, dict) or not isinstance(rel.get("runtime"), str):
        raise UpdateError("release.json tidak ada atau tidak memuat 'runtime'")
    if require_runtime and find_runtime(layout, rel["runtime"]) is None:
        raise UpdateError(f"versi ini butuh runtime {rel['runtime']} yang belum terpasang")
