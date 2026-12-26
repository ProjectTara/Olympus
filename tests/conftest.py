"""Alat bantu tes: kunci uji, repo sumber, dan tag bertanda tangan."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from olympus_launcher.sshsig import raw_public_key
from olympus_launcher.tagging import create_signed_tag

# Animasi mati di tes: nilai langsung di tujuan, jendela langsung tampil/tersembunyi.
os.environ.setdefault("OLYMPUS_ANIMASI", "0")



@pytest.fixture(autouse=True, scope="session")
def _no_lyrics_network():
    """Tes tidak boleh menghubungi lrclib.net; tes lirik memakai `opener` palsu."""
    try:
        from olympus.media import lyrics
    except ImportError:
        yield
        return
    real = lyrics._get

    def offline(path, params, user_agent, opener=None):
        return real(path, params, user_agent, opener) if opener is not None else None
    lyrics._get = offline
    yield
    lyrics._get = real


needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="butuh Git CLI")


@pytest.fixture
def key():
    return Ed25519PrivateKey.generate()


@pytest.fixture
def other_key():
    return Ed25519PrivateKey.generate()


@pytest.fixture
def trusted(key):
    return [raw_public_key(key)]


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                          text=True).stdout.strip()


class SourceRepo:
    """Repo sumber palsu yang berperan sebagai remote GitHub."""

    def __init__(self, path: Path):
        self.path = path
        path.mkdir(parents=True)
        git(path, "init", "-q", "-b", "main")
        git(path, "config", "user.name", "Tes")
        git(path, "config", "user.email", "tes@example.invalid")
        git(path, "config", "commit.gpgsign", "false")

    def commit(self, files: dict[str, str], msg="perubahan") -> str:
        for rel, text in files.items():
            p = self.path / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8", newline="\n")
        git(self.path, "add", "-A")
        git(self.path, "commit", "-q", "-m", msg)
        return git(self.path, "rev-parse", "HEAD")

    def release(self, tag, key, **kw) -> str:
        return create_signed_tag(self.path, tag, key, **kw)

    @property
    def url(self) -> str:
        return str(self.path)


def version_files(version: str, runtime: str = "py312-test") -> dict[str, str]:
    """Isi minimal sebuah versi: release.json + peluncur + aplikasi palsu."""
    return {
        "release.json": json.dumps({"runtime": runtime}),
        "app/olympus/__init__.py": f'VERSION = "{version}"\n',
        "launcher/olympus_launcher/__init__.py": "",
        "README.md": f"Olympus {version}\n",
    }


@pytest.fixture
def source(tmp_path):
    return SourceRepo(tmp_path / "remote")
