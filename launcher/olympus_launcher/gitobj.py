"""Membaca objek tag Git mentah secara ketat.

Kita tidak memakai parser bawaan dulwich untuk bagian yang menyangkut
keamanan: byte yang ditandatangani harus persis byte yang Git tanda tangani.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from .sshsig import BEGIN, END

_HEX40 = re.compile(rb"^[0-9a-f]{40}$")
_MANIFEST_RE = re.compile(r"^manifest-sha256: ([0-9a-f]{64})$")


class TagFormatError(Exception):
    """Objek tag tidak sesuai format yang kita terima."""


@dataclass(frozen=True)
class TagObject:
    object_sha: str
    object_type: str
    tag: str
    tagger: str
    message: str        # pesan tanpa blok tanda tangan
    payload: bytes      # byte yang ditandatangani
    signature: bytes    # blok tanda tangan ber-armor


def git_object_sha(obj_type: str, raw: bytes) -> str:
    """SHA-1 objek Git dari isi mentahnya (header 'tipe panjang\\0' + isi)."""
    return hashlib.sha1(f"{obj_type} {len(raw)}".encode() + b"\0" + raw).hexdigest()


def parse_tag(raw: bytes) -> TagObject:
    head, sep, _ = raw.partition(b"\n\n")
    if not sep:
        raise TagFormatError("objek tag tidak punya pesan")
    headers: dict[bytes, bytes] = {}
    for line in head.split(b"\n"):
        key, space, value = line.partition(b" ")
        if not space or key in headers:
            raise TagFormatError("header tag rusak atau ganda")
        if key not in (b"object", b"type", b"tag", b"tagger"):
            raise TagFormatError(f"header tag tidak dikenal: {key!r}")
        headers[key] = value
    for key in (b"object", b"type", b"tag", b"tagger"):
        if key not in headers:
            raise TagFormatError(f"header tag '{key.decode()}' tidak ada")
    if not _HEX40.match(headers[b"object"]):
        raise TagFormatError("header 'object' bukan SHA-1")

    marker = b"\n" + BEGIN + b"\n"
    count = raw.count(marker)
    if count != 1:
        raise TagFormatError("tag harus punya tepat satu tanda tangan SSH")
    idx = raw.index(marker)
    if idx < len(head):
        raise TagFormatError("tanda tangan berada di header")
    signature = raw[idx + 1:]
    if not signature.endswith(END + b"\n"):
        raise TagFormatError("ada isi setelah tanda tangan")
    payload = raw[:idx + 1]
    message = payload[len(head) + 2:].decode("utf-8")
    return TagObject(
        object_sha=headers[b"object"].decode(),
        object_type=headers[b"type"].decode(),
        tag=headers[b"tag"].decode("utf-8"),
        tagger=headers[b"tagger"].decode("utf-8", errors="replace"),
        message=message,
        payload=payload,
        signature=signature,
    )


def manifest_from_message(message: str) -> str:
    """Ambil nilai `manifest-sha256:` dari pesan tag (wajib tepat satu)."""
    found = [m.group(1) for line in message.splitlines()
             if (m := _MANIFEST_RE.match(line.strip()))]
    if len(found) != 1:
        raise TagFormatError("pesan tag harus memuat tepat satu baris manifest-sha256")
    return found[0]


def build_tag_payload(object_sha: str, tag: str, tagger: str, message: str,
                      object_type: str = "commit") -> bytes:
    """Susun byte tag yang akan ditandatangani (format yang sama dengan Git)."""
    if not message.endswith("\n"):
        message += "\n"
    return (f"object {object_sha}\ntype {object_type}\ntag {tag}\ntagger {tagger}\n\n"
            f"{message}").encode("utf-8")
