"""Rilis resmi Olympus: tag vX.Y.Z bertanda tangan SSH, dibuat di perangkat Anda.

Kunci rahasia tidak pernah keluar dari perangkat: Git for Windows memanggil ssh-keygen
untuk menandatangani (passphrase ditanya di terminal). Skrip ini memastikan semua
syarat rilis terpenuhi SEBELUM menandatangani, memeriksa tag dengan kode verifikasi
yang sama persis dengan peluncur di PC pengguna, baru kemudian push.

Pemakaian (dari folder clone repo, lihat docs/RILIS.md):

    python scripts/release.py v1.0.0              rilis
    python scripts/release.py v1.0.0 --coba       semua langkah, tag lokal dihapus lagi, tanpa push
    python scripts/release.py v1.0.0 --periksa    hanya verifikasi tag yang sudah ada (dipakai CI)

Python yang dipakai cukup Python bawaan Olympus (punya dulwich dan cryptography):
    "%LOCALAPPDATA%\\Olympus\\runtimes\\base\\python.exe" scripts\\release.py v1.0.0
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "launcher"))

from olympus_launcher import net                                   # noqa: E402
from olympus_launcher.gitobj import manifest_from_message, parse_tag  # noqa: E402
from olympus_launcher.sshsig import parse_allowed_signers, verify  # noqa: E402
from olympus_launcher.trusted_keys import trusted_keys             # noqa: E402
from olympus_launcher.versioning import Version                    # noqa: E402

REPO = "ProjectTara/Olympus"
REMOTE = "origin"
BRANCH = "main"
REQUIRED_WORKFLOWS = ("CI", "Installer pratinjau")   # harus hijau untuk commit yang dirilis
RELEASE_WORKFLOW = "Rilis"
_MANIFEST_LINE = re.compile(r"^\s*manifest-sha256\s*:", re.I)


class ReleaseError(Exception):
    pass


# ---------------------------------------------------------------- fungsi murni (dites)
def changelog_section(text: str, version: str) -> str | None:
    """Isi bagian `## [X.Y.Z]` di CHANGELOG (tanpa judulnya), atau None kalau tidak ada."""
    v = version.lstrip("v")
    head = re.compile(rf"^## \[{re.escape(v)}\]")
    lines, out, inside = text.splitlines(), [], False
    for line in lines:
        if head.match(line):
            inside = True
            continue
        if inside and line.startswith("## "):
            break
        if inside:
            out.append(line)
    return "\n".join(out).strip() if inside else None


def build_message(tag: str, notes: str, manifest: str) -> str:
    """Pesan tag: judul, catatan rilis, lalu tepat satu baris manifest-sha256."""
    clean = "\n".join(l for l in notes.splitlines() if not _MANIFEST_LINE.match(l)).strip()
    msg = f"Olympus {tag}\n\n"
    if clean:
        msg += clean + "\n\n"
    return msg + f"manifest-sha256: {manifest}\n"


def ci_verdict(runs: list[dict], required=REQUIRED_WORKFLOWS) -> tuple[bool, str]:
    """Semua workflow wajib punya run terbaru yang selesai dan sukses untuk commit ini."""
    latest: dict[str, dict] = {}
    for r in sorted(runs, key=lambda r: r.get("created_at", "")):
        if r.get("head_branch") and r.get("head_branch") != BRANCH:
            continue          # run dari push tag (pratinjau/rilis) untuk commit yang sama
        latest[r.get("name", "")] = r
    problems = []
    for name in required:
        r = latest.get(name)
        if r is None:
            problems.append(f"{name}: belum jalan")
        elif r.get("status") != "completed":
            problems.append(f"{name}: masih {r.get('status')}")
        elif r.get("conclusion") != "success":
            problems.append(f"{name}: {r.get('conclusion')}")
    return (not problems, "; ".join(problems) or "semua hijau")


CI_WAIT_S = 20 * 60


def wait_for_ci(commit: str, timeout: float = CI_WAIT_S, interval: float = 20,
                fetch=None, sleep=time.sleep, clock=time.monotonic) -> str:
    """Tunggu CI dan Installer pratinjau commit ini selesai. Gagal = berhenti; berjalan = tunggu."""
    fetch = fetch or (lambda: github(f"actions/runs?head_sha={commit}&per_page=50")["workflow_runs"])
    end = clock() + timeout
    while True:
        ok, detail = ci_verdict(fetch())
        if ok:
            return detail
        waiting = all(p.split(": ", 1)[-1].startswith(("masih", "belum jalan"))
                      for p in detail.split("; "))
        if not waiting:
            raise ReleaseError(f"CI tidak hijau: {detail}")
        if clock() >= end:
            raise ReleaseError(f"CI belum selesai setelah {timeout / 60:.0f} menit: {detail}")
        print(f"menunggu CI ({detail})…", flush=True)
        sleep(interval)


PREVIEW_TAG = "pratinjau"
CHECKLIST = ROOT / "docs" / "UJI-PRATINJAU.md"


def preview_build(rel: dict, commit: str, tag: str) -> str:
    """Nama build pratinjau (mis. v1.1.0-pratinjau.57) yang dibuat dari `commit` untuk `tag`.

    Rilis resmi hanya boleh dari commit yang SAMA dengan pratinjau yang sudah diuji tangan."""
    if not rel or not rel.get("prerelease"):
        raise ReleaseError("prerelease 'pratinjau' tidak ditemukan; tunggu workflow Installer pratinjau")
    target = rel.get("target_commitish", "")
    if target != commit:
        raise ReleaseError(f"pratinjau dibuat dari commit {target[:12]}, bukan {commit[:12]}; "
                           "tunggu pratinjau terbaru selesai lalu uji dulu")
    m = re.search(r"\b(v\d+\.\d+\.\d+-pratinjau\.\d+)\b", rel.get("name") or "")
    if not m:
        raise ReleaseError(f"judul pratinjau tanpa nomor build: {rel.get('name')!r}")
    build = m.group(1)
    if build.split("-")[0] != tag:
        raise ReleaseError(f"pratinjau terbaru adalah {build}, bukan untuk {tag}; "
                           "ubah versi di .github/workflows/preview.yml")
    return build


def check_tag_object(raw: bytes, tag: str, commit: str, manifest: str, keys: list[bytes]) -> bytes:
    """Pemeriksaan yang sama dengan peluncur. Kembalikan kunci penanda tangan."""
    t = parse_tag(raw)
    signer = verify(t.payload, t.signature, keys)
    if t.tag != tag:
        raise ReleaseError(f"objek tag bernama {t.tag}, bukan {tag}")
    if t.object_type != "commit" or t.object_sha != commit:
        raise ReleaseError(f"tag menunjuk {t.object_type} {t.object_sha[:12]}, bukan commit {commit[:12]}")
    if manifest_from_message(t.message) != manifest:
        raise ReleaseError("manifest di pesan tag tidak sama dengan isi commit")
    return signer


# ---------------------------------------------------------------- git & GitHub
def git(*args: str, capture: bool = True) -> str:
    r = subprocess.run(["git", *args], cwd=ROOT, text=True,
                       capture_output=capture, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        detail = (r.stderr or r.stdout or "").strip() if capture else ""
        raise ReleaseError(f"git {' '.join(args)} gagal. {detail}")
    return (r.stdout or "").strip() if capture else ""


def github(path: str) -> dict:
    req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/{path}",
                                 headers={"Accept": "application/vnd.github+json",
                                          "User-Agent": "olympus-release"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def manifest_for(commit: str) -> str:
    from dulwich.repo import Repo
    from olympus_launcher.tagging import manifest_for_commit
    return manifest_for_commit(Repo(str(ROOT)), commit)


def tag_raw(tag: str) -> bytes:
    from dulwich.repo import Repo
    repo = Repo(str(ROOT))
    sha = repo.refs[f"refs/tags/{tag}".encode()]
    obj = repo.object_store[sha]
    if obj.type_name != b"tag":
        raise ReleaseError(f"{tag} bukan tag beranotasi bertanda tangan")
    return obj.as_raw_string()


def signing_key_from_git() -> bytes:
    if git("config", "--get", "gpg.format") != "ssh":
        raise ReleaseError("Git belum memakai tanda tangan SSH. Jalankan: git config gpg.format ssh")
    value = git("config", "--get", "user.signingkey")
    if value.startswith("key::"):
        line = value[5:]
    else:
        path = Path(value).expanduser()
        if not path.is_file():
            raise ReleaseError(f"user.signingkey menunjuk file yang tidak ada: {path}")
        if not path.name.endswith(".pub"):
            raise ReleaseError("user.signingkey harus file kunci PUBLIK (.pub)")
        line = path.read_text(encoding="utf-8")
    return parse_allowed_signers("rilis " + line.strip())[0]


def step(msg: str):
    print(f"\n== {msg}", flush=True)


# ---------------------------------------------------------------- alur
def verify_existing(tag: str) -> int:
    """Dipakai CI (release.yml): tag yang di-push harus lolos pemeriksaan peluncur."""
    commit = git("rev-list", "-n", "1", tag)
    signer = check_tag_object(tag_raw(tag), tag, commit, manifest_for(commit), trusted_keys())
    print(f"{tag}: tanda tangan sah (kunci {signer.hex()[:16]}…), manifest cocok, commit {commit[:12]}")
    return 0


def release(tag: str, trial: bool) -> int:
    net.use_system_certs()
    if Version.parse_tag(tag) is None:
        raise ReleaseError(f"nama tag harus vMAJOR.MINOR.PATCH, bukan {tag}")

    step("Repo dan cabang")
    if git("status", "--porcelain"):
        raise ReleaseError("ada perubahan yang belum di-commit; rilis harus dari repo bersih")
    if git("rev-parse", "--abbrev-ref", "HEAD") != BRANCH:
        raise ReleaseError(f"rilis hanya dari cabang {BRANCH}")
    git("fetch", REMOTE, BRANCH, "--tags", "--force")
    commit = git("rev-parse", "HEAD")
    if commit != git("rev-parse", f"{REMOTE}/{BRANCH}"):
        raise ReleaseError(f"HEAD tidak sama dengan {REMOTE}/{BRANCH}; jalankan git pull dulu")
    print(f"commit {commit[:12]} di {BRANCH}")

    step("Versi")
    existing = [t for t in git("tag", "--list", "v*").split() if Version.parse_tag(t)]
    if tag in existing:
        raise ReleaseError(f"{tag} sudah ada")
    newest = max(existing, key=Version.parse_tag, default=None)
    if newest and Version.parse_tag(tag) <= Version.parse_tag(newest):
        raise ReleaseError(f"{tag} harus lebih baru dari {newest}")
    notes = changelog_section((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), tag)
    if notes is None:
        raise ReleaseError(f"CHANGELOG.md belum punya bagian ## [{tag.lstrip('v')}]")
    print(f"{tag} (sebelumnya: {newest or 'belum ada'})")

    step("Kunci tanda tangan")
    key = signing_key_from_git()
    keys = trusted_keys()
    if key not in keys:
        raise ReleaseError("kunci Git Anda tidak ada di launcher/olympus_launcher/trusted_keys.py; "
                           "peluncur di PC pengguna akan menolak tag ini")
    print(f"kunci {key.hex()[:16]}… termasuk {len(keys)} kunci tepercaya")

    step("CI untuk commit ini")
    detail = wait_for_ci(commit)
    print(detail)

    step("Uji tangan versi pratinjau")
    build = preview_build(github(f"releases/tags/{PREVIEW_TAG}"), commit, tag)
    print(f"Pratinjau untuk commit ini: {build}")
    if CHECKLIST.exists():
        print(CHECKLIST.read_text(encoding="utf-8"))
    typed = input("Ketik versi yang tampil di menu tray Olympus di laptop uji: ").strip()
    if typed != build:
        raise ReleaseError(f"laptop uji menjalankan {typed or '(kosong)'}, bukan {build}; "
                           "pasang pratinjau terbaru lalu uji dulu")
    if input("Semua poin daftar cek di atas lolos? Ketik ya: ").strip().lower() != "ya":
        raise ReleaseError("daftar cek pratinjau belum lolos")

    step("Manifest dan tanda tangan")
    manifest = manifest_for(commit)
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8",
                                     newline="\n") as f:
        f.write(build_message(tag, notes, manifest))
        msg_file = f.name
    print("Git akan meminta passphrase kunci Anda.")
    try:
        git("tag", "-s", "--cleanup=verbatim", "-F", msg_file, tag, commit, capture=False)
    finally:
        Path(msg_file).unlink(missing_ok=True)

    step("Verifikasi seperti peluncur")
    try:
        signer = check_tag_object(tag_raw(tag), tag, commit, manifest, keys)
    except Exception:
        git("tag", "-d", tag)
        raise
    print(f"tanda tangan sah (kunci {signer.hex()[:16]}…), manifest {manifest[:16]}…")

    if trial:
        git("tag", "-d", tag)
        step("Mode coba: tag lokal dihapus, tidak ada yang di-push")
        return 0

    step("Push tag")
    git("push", REMOTE, f"refs/tags/{tag}", capture=False)

    step("Menunggu workflow rilis (bisa 10-15 menit)")
    deadline = time.time() + 40 * 60
    while time.time() < deadline:
        runs = [r for r in github("actions/runs?event=push&per_page=30")["workflow_runs"]
                if r.get("name") == RELEASE_WORKFLOW and r.get("head_branch") == tag]
        if runs and runs[0].get("status") == "completed":
            if runs[0].get("conclusion") != "success":
                raise ReleaseError(f"workflow rilis gagal: {runs[0].get('html_url')}")
            break
        time.sleep(30)
    else:
        raise ReleaseError("workflow rilis belum selesai setelah 40 menit; cek tab Actions")

    step("Cek GitHub Release")
    rel = github(f"releases/tags/{tag}")
    names = [a["name"] for a in rel.get("assets", [])]
    need = [f"Olympus-Setup-{tag}.exe", f"Olympus-portable-{tag}.zip", "Olympus-Setup.exe",
            "Olympus-portable.zip", "pasang.ps1", "SHA256SUMS.txt"]
    missing = [n for n in need if n not in names]
    if missing:
        raise ReleaseError(f"aset belum lengkap: {', '.join(missing)}")
    print(f"{rel.get('html_url')}\nSelesai: {tag} dirilis. PC dengan Olympus akan menawarkan update.")
    return 0


def preview_release(trial: bool) -> int:
    """Tandatangani build pratinjau commit HEAD (tag vX.Y.Z-pratinjau.N) supaya perangkat uji
    bisa memasangnya lewat tombol Cek update. Pemeriksaan tanda tangan sama dengan rilis."""
    net.use_system_certs()
    step("Repo dan cabang")
    if git("status", "--porcelain"):
        raise ReleaseError("ada perubahan yang belum di-commit; tanda tangan harus dari repo bersih")
    if git("rev-parse", "--abbrev-ref", "HEAD") != BRANCH:
        raise ReleaseError(f"pratinjau hanya dari cabang {BRANCH}")
    git("fetch", REMOTE, BRANCH, "--tags", "--force")
    commit = git("rev-parse", "HEAD")
    if commit != git("rev-parse", f"{REMOTE}/{BRANCH}"):
        raise ReleaseError(f"HEAD tidak sama dengan {REMOTE}/{BRANCH}; jalankan git pull dulu")
    print(f"commit {commit[:12]} di {BRANCH}")

    step("CI dan build pratinjau untuk commit ini")
    detail = wait_for_ci(commit)
    rel = github(f"releases/tags/{PREVIEW_TAG}")
    m = re.search(r"\b(v\d+\.\d+\.\d+)-pratinjau\.\d+\b", rel.get("name") or "")
    if not m:
        raise ReleaseError(f"judul pratinjau tanpa nomor build: {rel.get('name')!r}")
    tag = preview_build(rel, commit, m.group(1))
    existing = [t for t in git("tag", "--list", "v*").split() if Version.parse_installed(t)]
    if tag in existing:
        raise ReleaseError(f"{tag} sudah ditandatangani")
    newest = max(existing, key=Version.parse_installed, default=None)
    if newest and Version.parse_installed(tag) <= Version.parse_installed(newest):
        raise ReleaseError(f"{tag} harus lebih baru dari {newest}")
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    notes = (changelog_section(text, "Belum dirilis") or changelog_section(text, m.group(1))
             or "Build pratinjau.")
    print(f"{tag} ({detail})")

    step("Kunci tanda tangan")
    key = signing_key_from_git()
    keys = trusted_keys()
    if key not in keys:
        raise ReleaseError("kunci Git Anda tidak ada di launcher/olympus_launcher/trusted_keys.py")

    step("Manifest dan tanda tangan")
    manifest = manifest_for(commit)
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8",
                                     newline="\n") as f:
        f.write(build_message(tag, notes, manifest))
        msg_file = f.name
    print("Git akan meminta passphrase kunci Anda.")
    try:
        git("tag", "-s", "--cleanup=verbatim", "-F", msg_file, tag, commit, capture=False)
    finally:
        Path(msg_file).unlink(missing_ok=True)

    step("Verifikasi seperti peluncur")
    try:
        signer = check_tag_object(tag_raw(tag), tag, commit, manifest, keys)
    except Exception:
        git("tag", "-d", tag)
        raise
    print(f"tanda tangan sah (kunci {signer.hex()[:16]}…), manifest {manifest[:16]}…")
    if trial:
        git("tag", "-d", tag)
        step("Mode coba: tag lokal dihapus, tidak ada yang di-push")
        return 0
    step("Push tag pratinjau")
    git("push", REMOTE, f"refs/tags/{tag}", capture=False)
    print(f"Selesai: {tag}. Di perangkat uji: Tray > Cek update.")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Rilis resmi Olympus (tag bertanda tangan)")
    p.add_argument("tag", nargs="?", help="vX.Y.Z (tidak dipakai dengan --pratinjau)")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--coba", action="store_true", help="semua langkah tanpa push; tag dihapus lagi")
    g.add_argument("--periksa", action="store_true", help="hanya verifikasi tag yang sudah ada")
    p.add_argument("--pratinjau", action="store_true",
                   help="tandatangani build pratinjau commit ini untuk tombol update perangkat uji")
    a = p.parse_args(argv)
    try:
        if a.pratinjau:
            if a.tag or a.periksa:
                raise ReleaseError("--pratinjau tidak memakai nama tag atau --periksa")
            return preview_release(a.coba)
        if not a.tag:
            raise ReleaseError("sebutkan tag, mis. v1.1.0, atau pakai --pratinjau")
        return verify_existing(a.tag) if a.periksa else release(a.tag, a.coba)
    except Exception as e:
        print(f"\nRILIS DIHENTIKAN: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
