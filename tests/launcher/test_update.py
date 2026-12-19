"""Tes end-to-end update: repo Git lokal sebagai remote, tag bertanda tangan, dulwich."""
from __future__ import annotations

import json
import subprocess
import sys

import pytest

from olympus_launcher import update
from olympus_launcher.fetch import FetchError
from olympus_launcher.gitobj import TagFormatError
from olympus_launcher.manifest import manifest_of_dir
from olympus_launcher.sshsig import SignatureError, openssh_public_line, raw_public_key
from olympus_launcher.state import Layout
from olympus_launcher.update import UpdateError, UpdateInfo

from conftest import git, needs_git, version_files

pytestmark = needs_git


@pytest.fixture
def layout(tmp_path):
    return Layout(tmp_path / "home").ensure()


def _prepare(layout, source, tag, sha, keys, current="v1.0.0", previews=False):
    return update.prepare(layout, source.url, UpdateInfo(tag, sha), current, keys,
                          require_runtime=False, previews=previews)


def test_happy_path(layout, source, key, trusted):
    source.commit(version_files("v1.0.0"))
    source.release("v1.0.0", key)
    source.commit(version_files("v1.1.0"))
    sha = source.release("v1.1.0", key)

    info = update.check(source.url, "v1.0.0", set())
    assert info == UpdateInfo("v1.1.0", sha)

    dest = _prepare(layout, source, info.tag, info.sha, trusted)
    assert (dest / "app/olympus/__init__.py").read_text() == 'VERSION = "v1.1.0"\n'
    assert layout.read_pointer("pending") == "v1.1.0"
    # tidak ada sisa folder staging
    assert sorted(p.name for p in layout.versions.iterdir()) == ["v1.1.0"]


def test_check_picks_highest_and_skips_bad_and_older(source, key):
    for v in ("v1.0.0", "v1.2.0", "v1.10.0", "v0.9.0"):
        source.commit(version_files(v))
        source.release(v, key)
    git(source.path, "tag", "v9.9.9-beta")
    git(source.path, "tag", "bukan-rilis")
    assert update.check(source.url, "v1.0.0", set()).tag == "v1.10.0"
    assert update.check(source.url, "v1.0.0", {"v1.10.0"}).tag == "v1.2.0"
    assert update.check(source.url, "v1.10.0", set()) is None


def test_signed_preview_tags_only_for_preview_installs(layout, source, key, trusted):
    source.commit(version_files("v1.0.2"))
    source.release("v1.0.2", key)
    source.commit(version_files("v1.1.0-pratinjau.40"))
    sha = source.release("v1.1.0-pratinjau.40", key)
    # instalasi resmi tidak pernah melihat pratinjau
    assert update.check(source.url, "v1.0.2", set()) is None
    with pytest.raises(update.UpdateError, match="pratinjau di instalasi resmi"):
        _prepare(layout, source, "v1.1.0-pratinjau.40", sha, trusted, current="v1.0.2")
    # instalasi pratinjau: tombol update memasang pratinjau bertanda tangan berikutnya
    info = update.check(source.url, "v1.1.0-pratinjau.37", set())
    assert info == UpdateInfo("v1.1.0-pratinjau.40", sha)
    _prepare(layout, source, info.tag, info.sha, trusted, current="v1.1.0-pratinjau.37")
    assert layout.read_pointer("pending") == "v1.1.0-pratinjau.40"


def test_official_install_can_opt_in_to_signed_previews(layout, source, key, trusted):
    source.commit(version_files("v1.1.1-pratinjau.3"))
    sha = source.release("v1.1.1-pratinjau.3", key)
    assert update.check(source.url, "v1.1.0", set()) is None                 # bawaan: tidak
    info = update.check(source.url, "v1.1.0", set(), previews=True)          # "Ikut versi pratinjau"
    assert info == UpdateInfo("v1.1.1-pratinjau.3", sha)
    _prepare(layout, source, info.tag, info.sha, trusted, current="v1.1.0", previews=True)
    assert layout.read_pointer("pending") == "v1.1.1-pratinjau.3"


def test_unsigned_preview_tag_is_rejected(layout, source, key, trusted):
    source.commit(version_files("v1.1.0-pratinjau.41"))
    git(source.path, "tag", "-a", "-m", "tanpa tanda tangan", "v1.1.0-pratinjau.41")
    info = update.check(source.url, "v1.1.0-pratinjau.37", set())
    assert info.tag == "v1.1.0-pratinjau.41"
    with pytest.raises(Exception):
        _prepare(layout, source, info.tag, info.sha, trusted, current="v1.1.0-pratinjau.37")
    assert layout.read_pointer("pending") is None


def test_check_from_preview_only_takes_newer_release(source, key):
    for v in ("v1.0.2", "v1.1.0"):
        source.commit(version_files(v))
        source.release(v, key)
    # pratinjau v1.1.0 terpasang: v1.0.2 bukan update, v1.1.0 resmi menggantikannya
    assert update.check(source.url, "v1.1.0-pratinjau.7", set()).tag == "v1.1.0"
    assert update.check(source.url, "v1.2.0-pratinjau.1", set()) is None


def test_rejects_untrusted_signer(layout, source, other_key, trusted):
    source.commit(version_files("v1.1.0"))
    sha = source.release("v1.1.0", other_key)
    with pytest.raises(SignatureError, match="tidak dipercaya"):
        _prepare(layout, source, "v1.1.0", sha, trusted)
    assert layout.read_pointer("pending") is None
    assert not (layout.versions / "v1.1.0").exists()


def test_rejects_unsigned_annotated_tag(layout, source, trusted):
    source.commit(version_files("v1.1.0"))
    git(source.path, "tag", "-a", "v1.1.0", "-m", "tanpa tanda tangan")
    sha = git(source.path, "rev-parse", "refs/tags/v1.1.0")
    with pytest.raises(TagFormatError):
        _prepare(layout, source, "v1.1.0", sha, trusted)


def test_rejects_lightweight_tag(layout, source, trusted):
    source.commit(version_files("v1.1.0"))
    git(source.path, "tag", "v1.1.0")
    sha = git(source.path, "rev-parse", "refs/tags/v1.1.0")
    with pytest.raises(FetchError, match="bertipe commit"):
        _prepare(layout, source, "v1.1.0", sha, trusted)


def test_rejects_renamed_tag(layout, source, key, trusted):
    """Tag lama yang sah dipasang ulang dengan nama lebih tinggi."""
    source.commit(version_files("v1.0.1"))
    old = source.release("v1.0.1", key)
    git(source.path, "update-ref", "refs/tags/v9.0.0", old)
    info = update.check(source.url, "v1.0.0", set())
    assert info.tag == "v9.0.0"
    with pytest.raises(UpdateError, match="ref-nya v9.0.0"):
        _prepare(layout, source, info.tag, info.sha, trusted)


def test_rejects_wrong_manifest(layout, source, key, trusted):
    source.commit(version_files("v1.1.0"))
    sha = source.release("v1.1.0", key, manifest_override="0" * 64)
    with pytest.raises(UpdateError, match="manifest"):
        _prepare(layout, source, "v1.1.0", sha, trusted)
    assert not any(p.name.startswith(".staging") for p in layout.versions.iterdir())


def test_rejects_downgrade_and_same_version(layout, source, key, trusted):
    source.commit(version_files("v1.1.0"))
    sha = source.release("v1.1.0", key)
    for current in ("v1.1.0", "v2.0.0"):
        with pytest.raises(UpdateError, match="downgrade"):
            _prepare(layout, source, "v1.1.0", sha, trusted, current=current)


def test_rejects_version_marked_bad(layout, source, key, trusted):
    source.commit(version_files("v1.1.0"))
    sha = source.release("v1.1.0", key)
    layout.add_bad("v1.1.0")
    with pytest.raises(UpdateError, match="pernah gagal"):
        _prepare(layout, source, "v1.1.0", sha, trusted)


def test_requires_known_runtime(layout, source, key, trusted):
    source.commit(version_files("v1.1.0", runtime="py312-baru"))
    sha = source.release("v1.1.0", key)
    (layout.runtimes / "base").mkdir(parents=True)
    (layout.runtimes / "base" / "RUNTIME_ID").write_text("py312-lama")
    with pytest.raises(UpdateError, match="runtime py312-baru"):
        update.prepare(layout, source.url, UpdateInfo("v1.1.0", sha), "v1.0.0", trusted)
    (layout.runtimes / "base" / "RUNTIME_ID").write_text("py312-baru")
    update.prepare(layout, source.url, UpdateInfo("v1.1.0", sha), "v1.0.0", trusted)


def test_tampered_existing_folder_is_replaced(layout, source, key, trusted):
    source.commit(version_files("v1.1.0"))
    sha = source.release("v1.1.0", key)
    dest = _prepare(layout, source, "v1.1.0", sha, trusted)
    good = manifest_of_dir(dest)
    (dest / "README.md").write_text("diubah")
    layout.write_pointer("pending", None)
    dest = _prepare(layout, source, "v1.1.0", sha, trusted)
    assert manifest_of_dir(dest) == good
    assert any(p.name.startswith(".trash-v1.1.0") for p in layout.versions.iterdir())


@pytest.mark.skipif(sys.platform == "win32", reason="membuat symlink butuh hak khusus di Windows")
def test_rejects_symlink_in_tree(layout, source, key, trusted):
    source.commit(version_files("v1.1.0"))
    (source.path / "tautan").symlink_to("README.md")
    source.commit({}, "symlink")
    # tree_files juga menolak symlink saat membuat tag, jadi manifest diisi manual
    sha = source.release("v1.1.0", key, manifest_override="0" * 64)
    with pytest.raises(FetchError, match="tidak diizinkan"):
        _prepare(layout, source, "v1.1.0", sha, trusted)


def test_git_cli_accepts_our_tags(source, key, tmp_path):
    """Tag buatan kita lolos `git tag -v` (bukti formatnya sama dengan Git)."""
    import shutil
    if shutil.which("ssh-keygen") is None:
        pytest.skip("git tag -v butuh ssh-keygen")
    source.commit(version_files("v1.1.0"))
    source.release("v1.1.0", key, tagger_email="rilis@example.invalid")
    allowed = tmp_path / "allowed"
    allowed.write_text("rilis@example.invalid " + openssh_public_line(raw_public_key(key)) + "\n")
    git(source.path, "-c", "gpg.format=ssh", "-c", "gpg.ssh.program=ssh-keygen",
        "-c", f"gpg.ssh.allowedSignersFile={allowed}",
        "tag", "-v", "v1.1.0")


def test_cli_check_and_prepare(tmp_path, source, key, trusted):
    source.commit(version_files("v1.1.0"))
    sha = source.release("v1.1.0", key)
    keys = tmp_path / "allowed"
    keys.write_text("tes " + openssh_public_line(trusted[0]) + "\n")
    home = tmp_path / "home"
    base = [sys.executable, "-m", "olympus_launcher", "--home", str(home)]
    import os
    from pathlib import Path
    launcher_dir = str(Path(__file__).resolve().parents[2] / "launcher")
    env = {**os.environ, "PYTHONPATH": launcher_dir, "OLYMPUS_VERSION": "v1.0.0"}

    # tanpa --dev, opsi remote ditolak
    r = subprocess.run(base + ["--remote", source.url, "check"], capture_output=True, text=True, env=env)
    assert r.returncode == 2

    dev = base + ["--dev", "--remote", source.url, "--trusted-keys", str(keys)]
    r = subprocess.run(dev + ["check"], capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == {"status": "update", "current": "v1.0.0",
                                    "tag": "v1.1.0", "sha": sha}
    r = subprocess.run(dev + ["prepare", "v1.1.0", sha], capture_output=True, text=True, env=env)
    out = json.loads(r.stdout)
    assert out["status"] == "ready", out
    assert (home / "state" / "pending").read_text().strip() == "v1.1.0"

    # kunci bawaan (kosong di tahap 1) menolak update
    r = subprocess.run(base + ["--dev", "--remote", source.url, "prepare", "v1.1.0", sha],
                       capture_output=True, text=True, env=env)
    assert json.loads(r.stdout)["status"] == "error"
