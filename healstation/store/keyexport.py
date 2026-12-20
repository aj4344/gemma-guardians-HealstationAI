"""A passphrase-sealed copy of the key-encryption key, to be kept somewhere safe (OPS-06, PRD §13).

Everything in the case store and in every backup is unreadable without the key-encryption key. Lose the key
(a dead disk that held the key file, a re-imaged computer, a keyring that was cleared) and the data is gone for
good — by design, and also by accident. This module makes the one copy that must exist *outside* the machine:
an export sealed under a passphrase, safe to print or put on a USB stick kept in a locked cupboard.

* scrypt (memory-hard, standard library) turns the passphrase into a key; AES-256-GCM seals the KEK.
* The file says what it is, which parameters were used and a **fingerprint** of the key, so whoever restores can
  check they are about to import the right one. The fingerprint is a one-way derivation, not a part of the key.
* The passphrase is never stored. A forgotten passphrase is as final as a lost key.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os

from healstation.store.crypto import CryptoError, derive_key, open_sealed, seal

FORMAT = "healstation-kek-export"
VERSION = 1
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**15, 8, 1
SCRYPT_MAXMEM = 128 * 1024 * 1024
SALT_BYTES = 16
MIN_PASSPHRASE_CHARS = 12
_AAD = b"healstation/kek-export/v1"


class KeyExportError(CryptoError):
    """The file is not a key export, or the passphrase is wrong."""


def fingerprint(kek: bytes) -> str:
    """Short, one-way label for a key: enough to tell two keys apart, useless for recovering either."""
    return derive_key(kek, "healstation/key-fingerprint/v1").hex()[:16]


def _stretch(passphrase: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(passphrase.encode("utf-8"), salt=salt, n=n, r=r, p=p, maxmem=SCRYPT_MAXMEM, dklen=32)


def seal_kek(kek: bytes, passphrase: str) -> str:
    if len(passphrase) < MIN_PASSPHRASE_CHARS:
        raise KeyExportError(f"the passphrase must be at least {MIN_PASSPHRASE_CHARS} characters")
    salt = os.urandom(SALT_BYTES)
    sealed = seal(_stretch(passphrase, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P), kek, _AAD)
    document = {
        "format": FORMAT,
        "version": VERSION,
        "kdf": {"name": "scrypt", "n": SCRYPT_N, "r": SCRYPT_R, "p": SCRYPT_P, "salt": base64.b64encode(salt).decode()},
        "fingerprint": fingerprint(kek),
        "sealed_key": base64.b64encode(sealed).decode(),
    }
    return json.dumps(document, indent=2) + "\n"


def open_kek(text: str, passphrase: str) -> tuple[bytes, str]:
    """(key, fingerprint). Raises KeyExportError for a file that is not an export or a passphrase that is wrong."""
    try:
        document = json.loads(text)
        if document["format"] != FORMAT or document["version"] != VERSION:
            raise KeyExportError("this is not a HealStation key export (or a newer one)")
        kdf = document["kdf"]
        if kdf["name"] != "scrypt":
            raise KeyExportError("unsupported key derivation")
        n, r, p = int(kdf["n"]), int(kdf["r"]), int(kdf["p"])
        # A file we did not write must not be able to make this machine allocate gigabytes.
        if not (2**10 <= n and n & (n - 1) == 0 and 1 <= r <= 16 and 1 <= p <= 4 and 128 * n * r <= SCRYPT_MAXMEM):
            raise KeyExportError("unreasonable key-derivation parameters")
        salt = base64.b64decode(kdf["salt"], validate=True)
        sealed = base64.b64decode(document["sealed_key"], validate=True)
        expected = str(document["fingerprint"])
    except KeyExportError:
        raise
    except (ValueError, KeyError, TypeError) as error:
        raise KeyExportError("this is not a HealStation key export") from error
    try:
        kek = open_sealed(_stretch(passphrase, salt, n, r, p), sealed, _AAD)
    except CryptoError as error:
        raise KeyExportError("wrong passphrase, or the file was changed") from error
    if fingerprint(kek) != expected:
        raise KeyExportError("the key does not match the fingerprint in the file")
    return kek, expected
