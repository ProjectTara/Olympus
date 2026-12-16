"""Tes unit: versi, SSHSIG, objek tag, manifest."""
from __future__ import annotations

import base64
import shutil
import subprocess

import pytest

from olympus_launcher import gitobj, manifest, sshsig
from olympus_launcher.versioning import Version


# ---------------------------------------------------------------- versi
@pytest.mark.parametrize("tag", ["v1.0.0", "v0.0.1", "v10.20.30"])
def test_tag_valid(tag):
    assert Version.parse_tag(tag).tag == tag


@pytest.mark.parametrize("tag", ["1.0.0", "v1.0", "v1.0.0-rc1", "v01.0.0", "main",
                                 "v1.0.0 ", "refs/tags/v1.0.0", "v1.0.0\n"])
def test_tag_invalid(tag):
    assert Version.parse_tag(tag) is None


def test_version_order():
    tags = ["v1.10.0", "v1.2.0", "v1.2.10", "v2.0.0", "v1.2.9"]
    assert [v.tag for v in sorted(map(Version.parse_tag, tags))] == \
        ["v1.2.0", "v1.2.9", "v1.2.10", "v1.10.0", "v2.0.0"]


def test_preview_is_not_a_release_tag():
    assert Version.parse_tag("v1.1.0-pratinjau.5") is None


@pytest.mark.parametrize("name", ["v1.1.0-pratinjau.0", "v1.1.0-pratinjau.05", "v1.1.0-pratinjau",
                                  "v1.1.0-beta.1", "v1.1.0-pratinjau.1 "])
def test_installed_name_invalid(name):
    assert Version.parse_installed(name) is None


def test_preview_sorts_between_releases():
    names = ["v1.1.0", "v1.1.0-pratinjau.12", "v1.0.2", "v1.1.0-pratinjau.9", "v1.1.1"]
    assert [v.tag for v in sorted(map(Version.parse_installed, names))] == \
        ["v1.0.2", "v1.1.0-pratinjau.9", "v1.1.0-pratinjau.12", "v1.1.0", "v1.1.1"]
    assert Version.parse_installed("v1.1.0-pratinjau.9").is_preview
    assert not Version.parse_installed("v1.1.0").is_preview


# ---------------------------------------------------------------- SSHSIG
def test_sign_verify_roundtrip(key, trusted):
    sig = sshsig.sign(b"isi", key)
    assert sshsig.verify(b"isi", sig, trusted) == trusted[0]


def test_verify_rejects_changed_message(key, trusted):
    sig = sshsig.sign(b"isi", key)
    with pytest.raises(sshsig.SignatureError, match="tidak cocok"):
        sshsig.verify(b"isi lain", sig, trusted)


def test_verify_rejects_untrusted_key(other_key, trusted):
    sig = sshsig.sign(b"isi", other_key)
    with pytest.raises(sshsig.SignatureError, match="tidak dipercaya"):
        sshsig.verify(b"isi", sig, trusted)


def test_verify_rejects_wrong_namespace(key, trusted):
    sig = sshsig.sign(b"isi", key, namespace="file")
    with pytest.raises(sshsig.SignatureError, match="namespace"):
        sshsig.verify(b"isi", sig, trusted)


def test_verify_rejects_empty_trust_list(key):
    with pytest.raises(sshsig.SignatureError, match="tidak ada kunci"):
        sshsig.verify(b"isi", sshsig.sign(b"isi", key), [])


def test_verify_rejects_garbage(trusted):
    for bad in (b"", b"-----BEGIN SSH SIGNATURE-----\n!!\n-----END SSH SIGNATURE-----\n",
                sshsig.armor(b"SSHSIG\x00\x00\x00\x01")):
        with pytest.raises(sshsig.SignatureError):
            sshsig.verify(b"isi", bad, trusted)


def test_allowed_signers_roundtrip(key, trusted):
    line = "rilis@laptop " + sshsig.openssh_public_line(trusted[0], "komentar")
    text = f"# komentar\n\n{line}\n"
    assert sshsig.parse_allowed_signers(text) == trusted


def test_allowed_signers_rejects_typo():
    with pytest.raises(sshsig.SignatureError):
        sshsig.parse_allowed_signers("rilis ssh-ed25519 bukan-base64!!\n")


@pytest.mark.skipif(shutil.which("ssh-keygen") is None, reason="butuh ssh-keygen")
def test_compatible_with_ssh_keygen(tmp_path):
    """Tanda tangan ssh-keygen lolos verifier kita, dan sebaliknya."""
    keyfile = tmp_path / "k"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(keyfile)], check=True)
    pub = keyfile.with_suffix(".pub").read_text().split()
    raw = sshsig.public_key_from_blob(base64.b64decode(pub[1]))
    msg = tmp_path / "msg"
    msg.write_bytes(b"pesan uji\n")
    subprocess.run(["ssh-keygen", "-q", "-Y", "sign", "-n", "git", "-f", str(keyfile), str(msg)],
                   check=True)
    sig = (tmp_path / "msg.sig").read_bytes()
    assert sshsig.verify(b"pesan uji\n", sig, [raw]) == raw

    ours = sshsig.sign(b"pesan uji\n", sshsig.load_private_key(keyfile.read_bytes()))
    (tmp_path / "ours.sig").write_bytes(ours)
    (tmp_path / "allowed").write_text(f"tes {pub[0]} {pub[1]}\n")
    subprocess.run(["ssh-keygen", "-Y", "verify", "-f", str(tmp_path / "allowed"), "-I", "tes",
                    "-n", "git", "-s", str(tmp_path / "ours.sig")],
                   input=b"pesan uji\n", check=True, capture_output=True)


# ---------------------------------------------------------------- objek tag
def _tag_raw(key, message="Olympus v1.0.0\n\nmanifest-sha256: " + "a" * 64 + "\n"):
    payload = gitobj.build_tag_payload("1" * 40, "v1.0.0",
                                       "Tes <t@example.invalid> 1700000000 +0700", message)
    return payload, payload + sshsig.sign(payload, key)


def test_parse_tag(key):
    payload, raw = _tag_raw(key)
    tag = gitobj.parse_tag(raw)
    assert (tag.object_sha, tag.object_type, tag.tag) == ("1" * 40, "commit", "v1.0.0")
    assert tag.payload == payload
    assert gitobj.manifest_from_message(tag.message) == "a" * 64


def test_parse_tag_rejects_unsigned():
    payload = gitobj.build_tag_payload("1" * 40, "v1.0.0", "T <t@x> 1 +0000", "isi\n")
    with pytest.raises(gitobj.TagFormatError, match="tanda tangan"):
        gitobj.parse_tag(payload)


def test_parse_tag_rejects_trailing_data(key):
    _, raw = _tag_raw(key)
    with pytest.raises(gitobj.TagFormatError):
        gitobj.parse_tag(raw + b"tambahan\n")


def test_parse_tag_rejects_two_signatures(key):
    _, raw = _tag_raw(key)
    with pytest.raises(gitobj.TagFormatError):
        gitobj.parse_tag(raw + sshsig.sign(b"x", key))


def test_parse_tag_rejects_unknown_header(key):
    raw = b"object " + b"1" * 40 + b"\ntype commit\ntag v1.0.0\ntagger T <t@x> 1 +0000\nextra x\n\nisi\n"
    with pytest.raises(gitobj.TagFormatError, match="tidak dikenal"):
        gitobj.parse_tag(raw + sshsig.sign(raw, key))


def test_manifest_line_required():
    with pytest.raises(gitobj.TagFormatError):
        gitobj.manifest_from_message("Olympus v1.0.0\n")
    with pytest.raises(gitobj.TagFormatError):
        gitobj.manifest_from_message(f"manifest-sha256: {'a' * 64}\nmanifest-sha256: {'b' * 64}\n")


def test_git_object_sha_matches_git(tmp_path):
    if shutil.which("git") is None:
        pytest.skip("butuh Git CLI")
    blob = tmp_path / "b"
    blob.write_bytes(b"halo\n")
    out = subprocess.run(["git", "hash-object", str(blob)], capture_output=True, text=True).stdout
    assert gitobj.git_object_sha("blob", b"halo\n") == out.strip()


# ---------------------------------------------------------------- manifest
def test_manifest_dir_matches_entries(tmp_path):
    files = {"a.txt": b"1", "sub/b.py": b"2", "sub/dalam/c": b""}
    for rel, data in files.items():
        p = tmp_path.joinpath(*rel.split("/"))
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    assert manifest.manifest_of_dir(tmp_path) == manifest.manifest_hash(files.items())


def test_manifest_detects_changes(tmp_path):
    (tmp_path / "a").write_bytes(b"1")
    before = manifest.manifest_of_dir(tmp_path)
    (tmp_path / "b").write_bytes(b"")
    assert manifest.manifest_of_dir(tmp_path) != before


def test_manifest_rejects_bad_paths():
    for bad in ("../x", "/abs", "a\\b"):
        with pytest.raises(ValueError):
            manifest.manifest_hash([(bad, b"")])


# ---------------------------------------------------------------- kunci tepercaya
def test_embedded_keys_match_allowed_signers_file():
    """trusted_keys.py dan keys/allowed_signers harus selalu sama."""
    from pathlib import Path
    from olympus_launcher.trusted_keys import trusted_keys
    root = Path(__file__).resolve().parents[2]
    assert trusted_keys() == trusted_keys(root / "keys" / "allowed_signers")
