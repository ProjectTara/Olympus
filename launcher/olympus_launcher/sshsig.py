"""Tanda tangan SSH (format SSHSIG) untuk tag Git, hanya Ed25519.

Ini format yang sama dengan `git tag -s` saat `gpg.format=ssh`, dan dengan
`ssh-keygen -Y sign`. Spesifikasi: PROTOCOL.sshsig di repo OpenSSH.

Verifikasi ditulis sendiri supaya PC tanpa Git, GPG, atau ssh-keygen tetap
bisa memeriksa rilis. Fungsi `sign` dipakai skrip rilis dan tes.
"""
from __future__ import annotations

import base64
import hashlib
import struct

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from cryptography.hazmat.primitives import serialization

MAGIC = b"SSHSIG"
BEGIN = b"-----BEGIN SSH SIGNATURE-----"
END = b"-----END SSH SIGNATURE-----"
KEY_TYPE = b"ssh-ed25519"
GIT_NAMESPACE = "git"
_HASHES = {"sha256": hashlib.sha256, "sha512": hashlib.sha512}


class SignatureError(Exception):
    """Tanda tangan tidak sah, rusak, atau dari kunci yang tidak dipercaya."""


# ---------------------------------------------------------------- wire format
def _string(data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + data


class _Reader:
    def __init__(self, data: bytes):
        self.data, self.pos = data, 0

    def take(self, n: int) -> bytes:
        if n < 0 or self.pos + n > len(self.data):
            raise SignatureError("data tanda tangan terpotong")
        out = self.data[self.pos:self.pos + n]
        self.pos += n
        return out

    def uint32(self) -> int:
        return struct.unpack(">I", self.take(4))[0]

    def string(self) -> bytes:
        return self.take(self.uint32())

    def done(self):
        if self.pos != len(self.data):
            raise SignatureError("ada data berlebih di tanda tangan")


# ---------------------------------------------------------------- public keys
def public_key_from_blob(blob: bytes) -> bytes:
    """Ambil 32 byte kunci Ed25519 dari blob kunci publik SSH."""
    r = _Reader(blob)
    if r.string() != KEY_TYPE:
        raise SignatureError("hanya kunci ssh-ed25519 yang diterima")
    key = r.string()
    r.done()
    if len(key) != 32:
        raise SignatureError("panjang kunci Ed25519 salah")
    return key


def public_key_blob(raw_key: bytes) -> bytes:
    return _string(KEY_TYPE) + _string(raw_key)


def parse_allowed_signers(text: str) -> list[bytes]:
    """Baca kunci dari format allowed_signers Git/OpenSSH.

    Baris kosong dan baris komentar (#) diabaikan. Hanya kunci ssh-ed25519
    yang diambil; baris lain menimbulkan galat, supaya salah ketik terlihat.
    """
    keys = []
    for n, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        try:
            i = parts.index(KEY_TYPE.decode())
            blob = base64.b64decode(parts[i + 1], validate=True)
        except (ValueError, IndexError) as e:
            raise SignatureError(f"baris {n} allowed_signers tidak sah") from e
        keys.append(public_key_from_blob(blob))
    return keys


def openssh_public_line(raw_key: bytes, comment: str = "") -> str:
    line = "ssh-ed25519 " + base64.b64encode(public_key_blob(raw_key)).decode()
    return f"{line} {comment}".rstrip()


# ---------------------------------------------------------------- sign / verify
def _signed_data(namespace: bytes, reserved: bytes, hash_alg: bytes, message: bytes) -> bytes:
    digest = _HASHES[hash_alg.decode()](message).digest()
    return MAGIC + _string(namespace) + _string(reserved) + _string(hash_alg) + _string(digest)


def unarmor(armored: bytes) -> bytes:
    text = armored.strip()
    if not (text.startswith(BEGIN) and text.endswith(END)):
        raise SignatureError("blok tanda tangan SSH tidak lengkap")
    body = b"".join(text[len(BEGIN):-len(END)].split())
    try:
        return base64.b64decode(body, validate=True)
    except ValueError as e:
        raise SignatureError("base64 tanda tangan rusak") from e


def armor(blob: bytes) -> bytes:
    b64 = base64.b64encode(blob)
    lines = [b64[i:i + 70] for i in range(0, len(b64), 70)]
    return BEGIN + b"\n" + b"\n".join(lines) + b"\n" + END + b"\n"


def verify(message: bytes, armored: bytes, trusted_keys: list[bytes],
           namespace: str = GIT_NAMESPACE) -> bytes:
    """Periksa tanda tangan. Kembalikan kunci (32 byte) yang menandatangani.

    Menimbulkan SignatureError untuk semua kegagalan, termasuk kunci yang
    sah tetapi tidak ada di daftar `trusted_keys`.
    """
    if not trusted_keys:
        raise SignatureError("tidak ada kunci tepercaya; update ditolak")
    r = _Reader(unarmor(armored))
    if r.take(6) != MAGIC:
        raise SignatureError("bukan tanda tangan SSHSIG")
    if r.uint32() != 1:
        raise SignatureError("versi SSHSIG tidak dikenal")
    key = public_key_from_blob(r.string())
    ns, reserved, hash_alg, sig_blob = r.string(), r.string(), r.string(), r.string()
    r.done()
    if ns != namespace.encode():
        raise SignatureError(f"namespace tanda tangan bukan '{namespace}'")
    if hash_alg.decode(errors="replace") not in _HASHES:
        raise SignatureError("algoritma hash tidak didukung")
    s = _Reader(sig_blob)
    if s.string() != KEY_TYPE:
        raise SignatureError("jenis tanda tangan bukan ssh-ed25519")
    sig = s.string()
    s.done()
    if len(sig) != 64:
        raise SignatureError("panjang tanda tangan Ed25519 salah")
    if key not in trusted_keys:
        raise SignatureError("kunci penanda tangan tidak dipercaya")
    try:
        Ed25519PublicKey.from_public_bytes(key).verify(
            sig, _signed_data(ns, reserved, hash_alg, message))
    except InvalidSignature as e:
        raise SignatureError("tanda tangan tidak cocok dengan isi") from e
    return key


def load_private_key(data: bytes, password: bytes | None = None) -> Ed25519PrivateKey:
    key = serialization.load_ssh_private_key(data, password=password)
    if not isinstance(key, Ed25519PrivateKey):
        raise SignatureError("kunci privat harus Ed25519")
    return key


def raw_public_key(private_key: Ed25519PrivateKey) -> bytes:
    return private_key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def sign(message: bytes, private_key: Ed25519PrivateKey,
         namespace: str = GIT_NAMESPACE, hash_alg: str = "sha512") -> bytes:
    """Hasilkan blok tanda tangan SSH ber-armor untuk `message`."""
    ns, reserved, alg = namespace.encode(), b"", hash_alg.encode()
    sig = private_key.sign(_signed_data(ns, reserved, alg, message))
    blob = (MAGIC + struct.pack(">I", 1)
            + _string(public_key_blob(raw_public_key(private_key)))
            + _string(ns) + _string(reserved) + _string(alg)
            + _string(_string(KEY_TYPE) + _string(sig)))
    return armor(blob)
