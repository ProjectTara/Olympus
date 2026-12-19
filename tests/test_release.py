"""Tes skrip rilis: fungsi murni, dan kecocokan tag `git tag -s` (SSH) asli dengan verifikasi peluncur."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import release  # noqa: E402
from olympus_launcher.gitobj import manifest_from_message  # noqa: E402
from olympus_launcher.sshsig import SignatureError, parse_allowed_signers  # noqa: E402

CHANGELOG = """# Changelog

## [Belum dirilis]
- belum

## [1.0.0] - 2026-12-14
### Ditambahkan
- Rilis bertanda tangan pertama.
- manifest-sha256: ini bukan baris manifest yang sah

## [0.5.6]
- lama
"""


def test_changelog_section():
    sec = release.changelog_section(CHANGELOG, "v1.0.0")
    assert sec.startswith("### Ditambahkan") and "lama" not in sec and "belum" not in sec
    assert release.changelog_section(CHANGELOG, "v2.0.0") is None
    assert release.changelog_section(CHANGELOG, "0.5.6") == "- lama"


def test_message_has_exactly_one_manifest_line():
    notes = release.changelog_section(CHANGELOG, "v1.0.0")
    msg = release.build_message("v1.0.0", notes, "a" * 64)
    assert msg.startswith("Olympus v1.0.0\n\n### Ditambahkan") and msg.endswith("\n")
    assert manifest_from_message(msg) == "a" * 64       # baris palsu dari catatan dibuang


def test_ci_verdict():
    runs = [
        {"name": "CI", "status": "completed", "conclusion": "failure", "created_at": "1"},
        {"name": "CI", "status": "completed", "conclusion": "success", "created_at": "2"},
        {"name": "Installer pratinjau", "status": "in_progress", "conclusion": None, "created_at": "2"},
    ]
    ok, detail = release.ci_verdict(runs)
    assert not ok and "Installer pratinjau: masih in_progress" in detail
    runs[2].update(status="completed", conclusion="success")
    assert release.ci_verdict(runs) == (True, "semua hijau")
    assert release.ci_verdict(runs[:2])[0] is False


def _git(repo: Path, *args: str, env=None):
    subprocess.run(["git", "-C", str(repo), "-c", "gpg.ssh.program=ssh-keygen", *args],
                   check=True, capture_output=True, env=env)


@pytest.mark.skipif(not (shutil.which("git") and shutil.which("ssh-keygen")),
                    reason="butuh git dan ssh-keygen")
def test_real_git_ssh_signed_tag_passes_launcher_checks(tmp_path):
    from dulwich.repo import Repo
    from olympus_launcher.tagging import manifest_for_commit
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_AUTHOR_NAME": "Tara", "GIT_AUTHOR_EMAIL": "tara@example.com",
           "GIT_COMMITTER_NAME": "Tara", "GIT_COMMITTER_EMAIL": "tara@example.com"}
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True, env=env)
    (repo / "app").mkdir()
    (repo / "app" / "a.py").write_text("print('olympus')\n")
    (repo / "release.json").write_text('{"runtime": "py312-r3"}\n')
    _git(repo, "add", ".", env=env)
    _git(repo, "commit", "-qm", "rilis", env=env)
    keys = {}
    for name in ("laptop", "lain"):
        k = tmp_path / name
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", name, "-f", str(k)],
                       check=True, capture_output=True)
        keys[name] = parse_allowed_signers("x " + (tmp_path / f"{name}.pub").read_text())[0]
    _git(repo, "config", "gpg.format", "ssh", env=env)
    _git(repo, "config", "user.signingkey", str(tmp_path / "laptop.pub"), env=env)

    commit = Repo(str(repo)).head().decode()
    manifest = manifest_for_commit(Repo(str(repo)), commit)
    msg = tmp_path / "msg.txt"
    msg.write_text(release.build_message("v1.0.0", "### Ditambahkan\n- satu", manifest),
                   encoding="utf-8", newline="\n")
    _git(repo, "tag", "-s", "--cleanup=verbatim", "-F", str(msg), "v1.0.0", commit, env=env)

    r = Repo(str(repo))
    raw = r.object_store[r.refs[b"refs/tags/v1.0.0"]].as_raw_string()
    assert release.check_tag_object(raw, "v1.0.0", commit, manifest, [keys["laptop"]]) == keys["laptop"]
    with pytest.raises(SignatureError):                          # kunci lain tidak dipercaya
        release.check_tag_object(raw, "v1.0.0", commit, manifest, [keys["lain"]])
    with pytest.raises(release.ReleaseError):                    # isi commit berbeda
        release.check_tag_object(raw, "v1.0.0", commit, "b" * 64, [keys["laptop"]])
    with pytest.raises(release.ReleaseError):                    # ref berbeda dengan nama di objek
        release.check_tag_object(raw, "v1.0.1", commit, manifest, [keys["laptop"]])


def test_runtime_lock_is_well_formed():
    """Setiap baris: nama==versi [; penanda] --hash=sha256:<64 hex>. Penanda setelah --hash
    membuat pip membaca ';' sebagai bagian hash (pernah terjadi di CI)."""
    import re
    lock = Path(__file__).resolve().parents[1] / "requirements" / "runtime.lock"
    pat = re.compile(r'^[a-z0-9.\-]+==[0-9!.a-z]+(; sys_platform == "win32")? --hash=sha256:[0-9a-f]{64}$')
    rows = [l for l in lock.read_text(encoding="utf-8").splitlines() if l and not l.startswith("#")]
    assert rows and all(pat.match(l) for l in rows), [l for l in rows if not pat.match(l)]
    names = {l.split("==")[0] for l in rows}
    assert {"dulwich", "cryptography", "pyside6-essentials", "truststore", "winrt-runtime"} <= names


def test_preview_build_must_match_commit_and_version():
    rel = {"prerelease": True, "target_commitish": "abc123" * 6 + "abcd",
           "name": "Olympus v1.1.0-pratinjau.57 (pratinjau)"}
    sha = rel["target_commitish"]
    assert release.preview_build(rel, sha, "v1.1.0") == "v1.1.0-pratinjau.57"
    with pytest.raises(release.ReleaseError, match="bukan"):
        release.preview_build(rel, "f" * 40, "v1.1.0")           # commit lain belum diuji
    with pytest.raises(release.ReleaseError, match="preview.yml"):
        release.preview_build(rel, sha, "v1.2.0")                # versi pratinjau belum dinaikkan
    with pytest.raises(release.ReleaseError, match="nomor build"):
        release.preview_build(dict(rel, name="Olympus v1.1.0 (pratinjau)"), sha, "v1.1.0")
    with pytest.raises(release.ReleaseError, match="tidak ditemukan"):
        release.preview_build({}, sha, "v1.1.0")


def test_preview_mode_arguments(capsys):
    assert release.main([]) == 1 and "--pratinjau" in capsys.readouterr().err
    assert release.main(["--pratinjau", "v1.1.0"]) == 1
    assert "tidak memakai nama tag" in capsys.readouterr().err


def test_ci_verdict_ignores_runs_from_tag_pushes():
    runs = [{"name": "CI", "status": "completed", "conclusion": "success", "head_branch": "main",
             "created_at": "1"},
            {"name": "Installer pratinjau", "status": "completed", "conclusion": "success",
             "head_branch": "main", "created_at": "1"},
            {"name": "CI", "status": "in_progress", "conclusion": None,
             "head_branch": "v1.1.0-pratinjau.50", "created_at": "2"}]
    assert release.ci_verdict(runs) == (True, "semua hijau")


def test_wait_for_ci_waits_then_passes_and_stops_on_failure():
    def run(name, status, concl=None):
        return {"name": name, "status": status, "conclusion": concl, "head_branch": "main",
                "created_at": "1"}
    seq = [[run("CI", "in_progress"), run("Installer pratinjau", "queued")],
           [run("CI", "completed", "success"), run("Installer pratinjau", "in_progress")],
           [run("CI", "completed", "success"), run("Installer pratinjau", "completed", "success")]]
    slept = []
    assert release.wait_for_ci("x", fetch=lambda: seq.pop(0), sleep=slept.append) == "semua hijau"
    assert len(slept) == 2
    with pytest.raises(release.ReleaseError, match="tidak hijau"):
        release.wait_for_ci("x", fetch=lambda: [run("CI", "completed", "failure"),
                                                run("Installer pratinjau", "completed", "success")],
                            sleep=slept.append)
    t = iter(range(0, 10000, 600))
    with pytest.raises(release.ReleaseError, match="belum selesai"):
        release.wait_for_ci("x", fetch=lambda: [run("CI", "in_progress")], sleep=lambda s: None,
                            clock=lambda: next(t))
