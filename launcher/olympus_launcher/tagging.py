"""Membuat tag rilis bertanda tangan tanpa Git CLI dan tanpa ssh-keygen.

Dipakai oleh skrip rilis, skrip uji coba lokal, dan tes. Hasilnya tag Git
biasa: `git tag -v` (dengan gpg.format=ssh) dan GitHub bisa memverifikasinya.
"""
from __future__ import annotations

import time
from pathlib import Path

from dulwich.objects import Tag
from dulwich.repo import Repo

from .fetch import tree_files
from .gitobj import build_tag_payload, git_object_sha
from .manifest import manifest_hash
from .sshsig import sign
from .versioning import Version


def manifest_for_commit(repo: Repo, commit_sha: str) -> str:
    return manifest_hash(tree_files(repo, commit_sha))


def _tz_offset() -> str:
    off = -time.altzone if time.localtime().tm_isdst > 0 else -time.timezone
    sign_char = "+" if off >= 0 else "-"
    off = abs(off)
    return f"{sign_char}{off // 3600:02d}{(off % 3600) // 60:02d}"


def create_signed_tag(repo_path: Path, tag: str, private_key, *,
                      commit_sha: str | None = None,
                      tagger_name: str = "Olympus Release",
                      tagger_email: str = "release@olympus.invalid",
                      notes: str = "",
                      manifest_override: str | None = None,
                      object_tag_name: str | None = None) -> str:
    """Buat objek tag bertanda tangan dan ref `refs/tags/<tag>`. Kembalikan SHA tag.

    `manifest_override` dan `object_tag_name` hanya untuk tes serangan
    (manifest palsu, nama tag di objek berbeda dari ref).
    """
    if Version.parse_installed(tag) is None:
        raise ValueError(f"nama tag rilis tidak sah: {tag}")
    repo = Repo(str(repo_path))
    commit = commit_sha or repo.head().decode()
    manifest = manifest_override or manifest_for_commit(repo, commit)
    message = f"Olympus {tag}\n\n"
    if notes:
        message += notes.rstrip() + "\n\n"
    message += f"manifest-sha256: {manifest}\n"
    tagger = f"{tagger_name} <{tagger_email}> {int(time.time())} {_tz_offset()}"
    payload = build_tag_payload(commit, object_tag_name or tag, tagger, message)
    raw = payload + sign(payload, private_key)
    obj = Tag.from_raw_string(Tag.type_num, raw)
    sha = git_object_sha("tag", raw)
    if obj.id.decode() != sha:
        raise RuntimeError("dulwich menyusun ulang objek tag; tanda tangan tidak akan cocok")
    repo.object_store.add_object(obj)
    repo.refs[f"refs/tags/{tag}".encode()] = sha.encode()
    return sha
