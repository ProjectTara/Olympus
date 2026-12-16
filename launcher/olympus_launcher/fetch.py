"""Mengambil tag rilis lewat dulwich (Git murni Python) dan membaca objeknya.

Setiap objek yang dibaca dihitung ulang SHA-1-nya, supaya isi yang dipakai
pasti sama dengan objek yang dirujuk tag bertanda tangan.
"""
from __future__ import annotations

from pathlib import Path, PurePosixPath

from dulwich.client import get_transport_and_path
from dulwich.objects import Commit, Tree
from dulwich.repo import Repo

from .gitobj import git_object_sha
from .versioning import Version

DEFAULT_REMOTE = "https://github.com/ProjectTara/Olympus.git"

_MODE_DIR = 0o040000
_MODE_FILES = (0o100644, 0o100755)
_WIN_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                 *(f"LPT{i}" for i in range(1, 10))}


class FetchError(Exception):
    """Gagal mengambil atau membaca objek Git."""


def list_release_tags(remote: str) -> dict[str, str]:
    """Semua ref `refs/tags/vX.Y.Z` dan `refs/tags/vX.Y.Z-pratinjau.N` di remote:
    {nama_tag: sha_objek_ref}. Pemanggil memilih jenis yang boleh dipakai."""
    client, path = get_transport_and_path(remote)
    try:
        result = client.get_refs(path)
    except Exception as e:  # jaringan, proxy, TLS, repo tidak ada
        raise FetchError(f"tidak bisa membaca daftar tag dari {remote}: {e}") from e
    refs = getattr(result, "refs", result)
    tags = {}
    for name, sha in refs.items():
        if not name.startswith(b"refs/tags/") or name.endswith(b"^{}"):
            continue
        tag = name[len(b"refs/tags/"):].decode("utf-8", errors="replace")
        if Version.parse_installed(tag) is not None and sha:   # rilis dan pratinjau bertanda tangan
            tags[tag] = sha.decode()
    return tags


def open_cache_repo(repo_dir: Path) -> Repo:
    repo_dir = Path(repo_dir)
    if (repo_dir / "objects").is_dir():
        return Repo(str(repo_dir))
    repo_dir.mkdir(parents=True, exist_ok=True)
    return Repo.init_bare(str(repo_dir))


def fetch_object(remote: str, repo: Repo, sha: str):
    """Ambil satu objek (tag rilis) beserta commit dan tree-nya, depth 1."""
    if sha.encode() in repo.object_store:
        return
    client, path = get_transport_and_path(remote)

    def wants(refs, depth=None):
        return [sha.encode()]

    try:
        client.fetch(path, repo, determine_wants=wants, depth=1)
    except Exception as e:
        raise FetchError(f"gagal mengambil {sha[:12]} dari {remote}: {e}") from e
    if sha.encode() not in repo.object_store:
        raise FetchError(f"objek {sha[:12]} tidak diterima dari remote")


def load_raw(repo: Repo, sha: str, expected_type: str) -> tuple[object, bytes]:
    """Baca objek, pastikan tipenya benar dan SHA-1 isinya cocok."""
    try:
        obj = repo.object_store[sha.encode()]
    except KeyError as e:
        raise FetchError(f"objek {sha[:12]} tidak ada di cache") from e
    raw = obj.as_raw_string()
    type_name = obj.type_name.decode()
    if type_name != expected_type:
        raise FetchError(f"objek {sha[:12]} bertipe {type_name}, seharusnya {expected_type}")
    if git_object_sha(type_name, raw) != sha:
        raise FetchError(f"isi objek {sha[:12]} tidak cocok dengan SHA-1-nya")
    return obj, raw


def _check_name(name: str):
    if (not name or name in (".", "..") or any(c in name for c in '/\\:*?"<>|')
            or name.rstrip(" .") != name
            or name.split(".")[0].upper() in _WIN_RESERVED):
        raise FetchError(f"nama file tidak aman: {name!r}")


def tree_files(repo: Repo, commit_sha: str) -> list[tuple[str, bytes]]:
    """Semua file di tree commit sebagai (path, isi). Symlink/submodule ditolak."""
    commit, _ = load_raw(repo, commit_sha, "commit")
    assert isinstance(commit, Commit)
    files: list[tuple[str, bytes]] = []
    seen_lower: set[str] = set()

    def walk(tree_sha: str, prefix: PurePosixPath | None):
        tree, _ = load_raw(repo, tree_sha, "tree")
        assert isinstance(tree, Tree)
        for entry in tree.iteritems():
            name = entry.path.decode("utf-8")
            _check_name(name)
            path = prefix / name if prefix else PurePosixPath(name)
            if entry.mode == _MODE_DIR:
                walk(entry.sha.decode(), path)
            elif entry.mode in _MODE_FILES:
                key = str(path).lower()
                if key in seen_lower:
                    raise FetchError(f"dua file hanya beda huruf besar/kecil: {path}")
                seen_lower.add(key)
                _, data = load_raw(repo, entry.sha.decode(), "blob")
                files.append((str(path), data))
            else:
                raise FetchError(f"jenis entri tidak diizinkan ({oct(entry.mode)}): {path}")

    walk(commit.tree.decode(), None)
    return files


def write_files(files: list[tuple[str, bytes]], dest: Path):
    dest = Path(dest)
    for rel, data in files:
        target = dest.joinpath(*rel.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
