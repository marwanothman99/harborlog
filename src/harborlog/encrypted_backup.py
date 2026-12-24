"""Passphrase-encrypted backup files, standard library only.

The runtime has no third-party dependencies, so there is no AES-GCM or
ChaCha20-Poly1305 available. This module builds an authenticated
encryption format from HMAC-SHA256 instead, and says so plainly:

- PBKDF2-HMAC-SHA256 (600,000 iterations, random 16-byte salt) derives
  64 bytes from the passphrase, split into an encryption key and a
  separate MAC key.
- The keystream is HMAC-SHA256 in counter mode:
  ``HMAC(enc_key, nonce || counter)`` for counter 0, 1, 2, ... with a
  random 16-byte nonce, XORed with the plaintext.
- Encrypt-then-MAC: the file ends with
  ``HMAC(mac_key, header || ciphertext)``, verified with
  ``hmac.compare_digest`` before any plaintext is trusted, so a wrong
  passphrase and a tampered file are both refused the same way.

This is a sound construction from a reviewed primitive, but it is not
a standard AEAD and has had no external audit; the header records the
format version and iteration count so it can be replaced later.
Passphrases come from the environment, never argv, and are never
stored, logged, or audited.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import struct
from pathlib import Path

from harborlog.errors import EnvironmentProblem

MAGIC = b"MOORWISE-ENC-BACKUP\x00"
VERSION = 1
ITERATIONS = 600_000
MIN_ITERATIONS = 100_000
MAX_ITERATIONS = 5_000_000
MIN_PASSPHRASE_LENGTH = 12
_SALT_BYTES = 16
_NONCE_BYTES = 16
_TAG_BYTES = 32
_CHUNK = 64 * 1024
# magic, version, iterations, salt, nonce, plaintext length
_HEADER = struct.Struct(f">{len(MAGIC)}sBI{_SALT_BYTES}s{_NONCE_BYTES}sQ")


def _derive_keys(passphrase: str, salt: bytes, iterations: int) -> tuple[bytes, bytes]:
    material = hashlib.pbkdf2_hmac("sha256", passphrase.encode("utf-8"), salt, iterations, dklen=64)
    return material[:32], material[32:]


def _keystream(enc_key: bytes, nonce: bytes, counter: int, length: int) -> bytes:
    blocks = []
    produced = 0
    while produced < length:
        blocks.append(
            hmac.new(enc_key, nonce + struct.pack(">Q", counter), hashlib.sha256).digest()
        )
        produced += _TAG_BYTES
        counter += 1
    return b"".join(blocks)[:length]


def _xor(data: bytes, stream: bytes) -> bytes:
    # Whole-buffer integer XOR: byte-for-byte the per-byte result,
    # without a Python-level loop over every backup byte. The length
    # check keeps the strict pairing the zip form enforced.
    if len(data) != len(stream):
        raise ValueError("xor operands differ in length")
    mixed = int.from_bytes(data, "big") ^ int.from_bytes(stream, "big")
    return mixed.to_bytes(len(data), "big")


def require_passphrase(passphrase: str | None, *, creating: bool) -> str:
    """The passphrase must be present; new backups also enforce length."""
    if not passphrase:
        raise EnvironmentProblem(
            "backup_passphrase_required",
            "set MOORWISE_BACKUP_PASSPHRASE in the environment; "
            "the passphrase is never taken from the command line",
        )
    if creating and len(passphrase) < MIN_PASSPHRASE_LENGTH:
        raise EnvironmentProblem(
            "backup_passphrase_too_short",
            f"backup passphrase must be at least {MIN_PASSPHRASE_LENGTH} characters",
        )
    return passphrase


def is_encrypted_backup(path: Path) -> bool:
    """True when the file starts with the encrypted-backup magic."""
    try:
        with path.open("rb") as handle:
            return handle.read(len(MAGIC)) == MAGIC
    except OSError:
        return False


def encrypt_file(plaintext: Path, destination: Path, passphrase: str) -> None:
    """Encrypt ``plaintext`` into the already-created ``destination``."""
    salt = os.urandom(_SALT_BYTES)
    nonce = os.urandom(_NONCE_BYTES)
    enc_key, mac_key = _derive_keys(passphrase, salt, ITERATIONS)
    header = _HEADER.pack(MAGIC, VERSION, ITERATIONS, salt, nonce, plaintext.stat().st_size)
    mac = hmac.new(mac_key, header, hashlib.sha256)
    counter = 0
    with plaintext.open("rb") as source, destination.open("r+b") as target:
        target.write(header)
        while chunk := source.read(_CHUNK):
            blocks = (len(chunk) + _TAG_BYTES - 1) // _TAG_BYTES
            ciphertext = _xor(chunk, _keystream(enc_key, nonce, counter, len(chunk)))
            counter += blocks
            mac.update(ciphertext)
            target.write(ciphertext)
        target.write(mac.digest())


def decrypt_file(source: Path, destination: Path, passphrase: str) -> None:
    """Decrypt into the already-created ``destination``.

    The MAC is verified in a first pass before any plaintext is
    written, so a wrong passphrase leaves no partial plaintext behind.
    """
    size = source.stat().st_size
    if size < _HEADER.size + _TAG_BYTES:
        raise EnvironmentProblem("backup_corrupt", f"encrypted backup {source} is truncated")
    with source.open("rb") as handle:
        header = handle.read(_HEADER.size)
        magic, version, iterations, salt, nonce, plain_len = _HEADER.unpack(header)
        if magic != MAGIC or version != VERSION:
            raise EnvironmentProblem(
                "backup_corrupt", f"encrypted backup {source} has an unknown format"
            )
        if not MIN_ITERATIONS <= iterations <= MAX_ITERATIONS:
            raise EnvironmentProblem(
                "backup_corrupt",
                f"encrypted backup {source} declares an implausible iteration count",
            )
        if size != _HEADER.size + plain_len + _TAG_BYTES:
            raise EnvironmentProblem(
                "backup_corrupt", f"encrypted backup {source} has an inconsistent length"
            )
        enc_key, mac_key = _derive_keys(passphrase, salt, iterations)
        mac = hmac.new(mac_key, header, hashlib.sha256)
        remaining = plain_len
        while remaining:
            chunk = handle.read(min(_CHUNK, remaining))
            if not chunk:
                raise EnvironmentProblem(
                    "backup_corrupt", f"encrypted backup {source} is truncated"
                )
            mac.update(chunk)
            remaining -= len(chunk)
        tag = handle.read(_TAG_BYTES)
    if not hmac.compare_digest(mac.digest(), tag):
        raise EnvironmentProblem(
            "backup_passphrase_invalid",
            "backup passphrase is wrong, or the encrypted backup has been tampered with",
        )
    counter = 0
    remaining = plain_len
    with source.open("rb") as handle, destination.open("r+b") as target:
        handle.seek(_HEADER.size)
        while remaining:
            chunk = handle.read(min(_CHUNK, remaining))
            blocks = (len(chunk) + _TAG_BYTES - 1) // _TAG_BYTES
            target.write(_xor(chunk, _keystream(enc_key, nonce, counter, len(chunk))))
            counter += blocks
            remaining -= len(chunk)
