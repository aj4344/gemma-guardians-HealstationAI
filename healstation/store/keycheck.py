"""Refuse to start with a key that does not belong to the data in the folder (PRIV-01).

Every case key, the audit log's chain and the backups are sealed under keys derived from the one
key-encryption key. Start the server with a *different* key (a regenerated secrets file, the wrong
volume mounted, a keyring entry from another account) and nothing would complain: new cases would be
sealed under the new key, old cases would fail one by one when somebody opens them, and the audit chain
could never verify again. Better to stop at start-up with a message that says what happened.

The folder keeps ``key-check`` (a one-way fingerprint of the key, which reveals nothing about it). A
folder that has data but no such file (made before this check existed, or the file was deleted) is
accepted only if the key can open one of its cases.
"""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

from sqlalchemy import select

from healstation.store.crypto import CryptoError, unwrap_key
from healstation.store.keyexport import fingerprint
from healstation.store.models import CaseKey

CHECK_FILE = "key-check"


class KeyMismatchError(CryptoError):
    """The key does not match the data in DATA_DIR. Nothing was changed."""


def _write(path: Path, label: str) -> None:
    temporary = path.with_name(path.name + ".part")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, stat.S_IRUSR | stat.S_IWUSR)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump({"fingerprint": label, "version": 1}, handle)
    os.replace(temporary, path)


def _opens_a_case(db, kek: bytes) -> bool | None:
    """True/False: the key does/does not open an existing case. None: there is no case to try."""
    with db.session() as session:
        row = session.execute(select(CaseKey).limit(1)).scalar_one_or_none()
        if row is None:
            return None
        try:
            unwrap_key(kek, row.wrapped_key, f"case:{row.id}")
        except CryptoError:
            return False
        return True


def recorded_fingerprint(data_dir: Path) -> str | None:
    """The fingerprint the folder was created with, or None when there is no (readable) record."""
    try:
        value = json.loads((data_dir / CHECK_FILE).read_text(encoding="utf-8")).get("fingerprint")
    except (OSError, ValueError, AttributeError):
        return None
    return value if isinstance(value, str) else None


def verify_key(data_dir: Path, db, kek: bytes) -> str:
    """Return ``recorded``, ``verified`` or ``adopted``; raise KeyMismatchError when the key is the wrong one."""
    label = fingerprint(kek)
    path = data_dir / CHECK_FILE
    if path.is_file():
        expected = recorded_fingerprint(data_dir)
        if expected == label:
            return "verified"
        raise KeyMismatchError(
            f"The key-encryption key (fingerprint {label}) is not the one this data was created with"
            + (f" ({expected})" if isinstance(expected, str) else "")
            + ". Start with the original key (KEK_FILE, the keyring or HEALSTATION_KEK), or import it from "
            "a sealed export with `import-key`. To begin again with a new key, use a new, empty DATA_DIR; "
            "existing patient data cannot be read without the old key."
        )
    opened = _opens_a_case(db, kek)
    if opened is False:
        raise KeyMismatchError(
            f"The key-encryption key (fingerprint {label}) cannot open the cases stored in {data_dir}. "
            "Start with the original key, or import it from a sealed export with `import-key`."
        )
    _write(path, label)
    return "recorded" if opened is None else "adopted"
