"""Uji coba lokal alur update dan rollback, tanpa GitHub dan tanpa kunci asli.

Tidak butuh Git CLI atau ssh-keygen: semuanya lewat dulwich dan cryptography.

    python scripts/dev_trial.py setup                 kunci uji, remote lokal, pasang v1.0.0
    python scripts/dev_trial.py release v1.0.1        rilis baru yang sehat di remote lokal
    python scripts/dev_trial.py release v1.0.2 --rusak   rilis yang gagal start (uji rollback)
    python scripts/dev_trial.py status                tampilkan penunjuk versi
    python scripts/dev_trial.py perintah              cetak perintah untuk menjalankan boot

Semua berkas uji ada di dev-home/, dev-keys/, dev-remote/ (diabaikan Git).
Kode diambil dari commit HEAD repo ini, jadi commit dulu perubahan yang mau diuji.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "launcher"))

from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402
from dulwich import porcelain  # noqa: E402
from dulwich.repo import Repo  # noqa: E402

from olympus_launcher import update  # noqa: E402
from olympus_launcher.sshsig import load_private_key, openssh_public_line, raw_public_key  # noqa: E402
from olympus_launcher.state import Layout  # noqa: E402
from olympus_launcher.tagging import create_signed_tag  # noqa: E402
from olympus_launcher.trusted_keys import trusted_keys  # noqa: E402

BROKEN_MARKER = "# --- dibuat rusak oleh dev_trial.py ---"


class Trial:
    def __init__(self, base: Path = ROOT):
        self.base = Path(base)
        self.home = self.base / "dev-home"
        self.keys = self.base / "dev-keys"
        self.remote = self.base / "dev-remote"
        self.key_file = self.keys / "dev_ed25519"
        self.allowed = self.keys / "allowed_signers"

    # ------------------------------------------------------------ setup
    def setup(self, source: Path = ROOT, force: bool = False):
        if force:
            for d in (self.home, self.keys, self.remote):
                shutil.rmtree(d, ignore_errors=True)
        if self.home.exists() or self.remote.exists():
            raise SystemExit("dev-home/dev-remote sudah ada. Pakai: setup --ulang")
        self.keys.mkdir(parents=True, exist_ok=True)
        key = Ed25519PrivateKey.generate()
        self.key_file.write_bytes(key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.OpenSSH,
            serialization.NoEncryption()))
        self.allowed.write_text("uji-dev " + openssh_public_line(raw_public_key(key)) + "\n",
                                encoding="utf-8")
        self._make_remote(Path(source))
        self._tag("v1.0.0")
        self._install("v1.0.0", current="")
        Boot = _load_boot()
        Boot(self.home).apply_pending()
        print(f"Siap. {self.home} berisi v1.0.0 (kunci uji, remote lokal).")

    def _make_remote(self, source: Path):
        """Remote lokal dari commit HEAD repo ini, atau dari salinan file kalau
        folder ini bukan repo Git (misalnya hasil unduhan ZIP dari GitHub)."""
        if (source / ".git").exists():
            porcelain.clone(str(source), str(self.remote), checkout=True)
            return
        shutil.copytree(source, self.remote, ignore=shutil.ignore_patterns(
            ".git", "__pycache__", ".pytest_cache", "dev-home", "dev-keys", "dev-remote"))
        repo = porcelain.init(str(self.remote))
        files = [str(p) for p in self.remote.rglob("*")
                 if p.is_file() and ".git" not in p.relative_to(self.remote).parts]
        porcelain.add(repo, paths=files)
        porcelain.commit(repo, message=b"Salinan lokal untuk uji coba",
                         author=b"Uji Dev <dev@olympus.invalid>",
                         committer=b"Uji Dev <dev@olympus.invalid>", sign=False)

    # ------------------------------------------------------------ rilis
    def release(self, tag: str, broken: bool = False):
        init = self.remote / "app" / "olympus" / "__init__.py"
        text = init.read_text(encoding="utf-8")
        if BROKEN_MARKER in text:
            text = text.split(BROKEN_MARKER)[0].rstrip() + "\n"
        if broken:
            text += f'\n{BROKEN_MARKER}\nraise RuntimeError("versi rusak untuk uji rollback")\n'
        text += f"\n# rilis uji {tag} {time.strftime('%H:%M:%S')}\n"
        init.write_text(text, encoding="utf-8", newline="\n")
        repo = Repo(str(self.remote))
        porcelain.add(repo, [str(init)])
        porcelain.commit(repo, message=f"Rilis uji {tag}".encode(),
                         author=b"Uji Dev <dev@olympus.invalid>",
                         committer=b"Uji Dev <dev@olympus.invalid>", sign=False)
        sha = self._tag(tag)
        print(f"{tag} dirilis di dev-remote ({'RUSAK' if broken else 'sehat'}), tag {sha[:12]}")

    def _tag(self, tag: str) -> str:
        key = load_private_key(self.key_file.read_bytes())
        return create_signed_tag(self.remote, tag, key, notes="Rilis uji lokal")

    def _install(self, tag: str, current: str):
        """Pasang lewat jalur verifikasi yang sama dengan update biasa."""
        layout = Layout(self.home).ensure()
        info = update.check(str(self.remote), current, set())
        if info is None or info.tag != tag:
            raise SystemExit(f"tag {tag} tidak ditemukan di dev-remote")
        update.prepare(layout, str(self.remote), info, current,
                       trusted_keys(self.allowed), require_runtime=False)

    # ------------------------------------------------------------ info
    def boot_command(self) -> list[str]:
        return [sys.executable, str(ROOT / "boot" / "boot.pyw"), "--home", str(self.home),
                "--dev", "--remote", str(self.remote), "--trusted-keys", str(self.allowed)]

    def status(self) -> dict:
        layout = Layout(self.home)
        return {
            "current": layout.read_pointer("current"),
            "previous": layout.read_pointer("previous"),
            "pending": layout.read_pointer("pending"),
            "bad": sorted(layout.read_bad()),
            "health": layout.read_health(),
            "versi_terpasang": sorted(p.name for p in layout.versions.glob("v*")),
        }


def _load_boot():
    import importlib.machinery
    import importlib.util
    loader = importlib.machinery.SourceFileLoader("olympus_boot", str(ROOT / "boot" / "boot.pyw"))
    spec = importlib.util.spec_from_loader("olympus_boot", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod.Boot


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("setup")
    s.add_argument("--ulang", action="store_true", help="hapus dev-home/dev-keys/dev-remote dulu")
    r = sub.add_parser("release")
    r.add_argument("tag")
    r.add_argument("--rusak", action="store_true", help="versi ini gagal saat start")
    sub.add_parser("status")
    sub.add_parser("perintah")
    sub.add_parser("jalankan")
    args = p.parse_args(argv)
    t = Trial()
    if args.cmd == "setup":
        t.setup(force=args.ulang)
    elif args.cmd == "release":
        t.release(args.tag, broken=args.rusak)
    elif args.cmd == "status":
        print(json.dumps(t.status(), indent=2, ensure_ascii=False))
    elif args.cmd == "perintah":
        print(subprocess.list2cmdline(t.boot_command()))
    elif args.cmd == "jalankan":
        return subprocess.call(t.boot_command())
    return 0


if __name__ == "__main__":
    sys.exit(main())
