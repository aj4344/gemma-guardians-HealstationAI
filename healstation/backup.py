"""Encrypted backups and the restore drill (PRD OPS-06).

What a backup is
    One file, ``healstation-backup-<UTC time>.hsbak``: a tar stream of a consistent snapshot of the database
    and every encrypted blob, sealed end to end with the same chunked AES-256-GCM format the case store uses for
    uploads (``store/blobs.py``). The key is derived from the key-encryption key, so a backup is readable exactly
    when the case store is, and by nobody else: the archive carries no key and no plaintext. The database holds
    some plaintext metadata (user names, the audit chain, timestamps) which is why the whole archive is sealed,
    not just the blobs.

What a backup is not
    * **It does not hold the key.** Restoring on another machine needs the key-encryption key as well: keep a
      passphrase-sealed export of it somewhere else (``cli export-key``, ``store/keyexport.py``).
    * **It is not an erase.** Erasing a case destroys its key in the live store. A backup made earlier still holds
      that key, so the case is recoverable from the backup until the backup is deleted. Backups are therefore
      deleted after ``BACKUP_KEEP_DAYS`` and a restore applies the retention rules at once (the server's start-up
      sweep). The notice patients are shown and the data-principal procedure have to say so (docs/operations.md).

Restore is deliberately incapable of overwriting a live store: it writes into an empty directory and nothing else.
"""

from __future__ import annotations

import contextlib
import io
import json
import logging
import os
import re
import shutil
import sqlite3
import stat
import tarfile
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone, tzinfo
from pathlib import Path

from healstation import __version__
from healstation.observability.metrics import Metrics
from healstation.settings import Settings
from healstation.store.blobs import BlobReader, BlobWriter
from healstation.store.crypto import CryptoError, derive_key

logger = logging.getLogger("healstation.backup")

FORMAT = "healstation-backup-1"
PREFIX = "healstation-backup-"
SUFFIX = ".hsbak"
PART_SUFFIX = ".part"
KEY_LABEL = "healstation/backup/v1"
BLOB_CONTEXT = "backup"  # the "blob id" the archive is sealed under
DB_NAME = "healstation.db"
MANIFEST = "manifest.json"
DB_MEMBER = f"db/{DB_NAME}"
_ID = r"[A-Za-z0-9_-]{1,64}"
_BLOB_MEMBER = re.compile(rf"^blobs/({_ID})/({_ID}\.hse)$")
_STAMP = re.compile(rf"^{PREFIX}(\d{{8}}T\d{{6}}Z){re.escape(SUFFIX)}$")
_STAMP_FORMAT = "%Y%m%dT%H%M%SZ"
COPY_CHUNK = 1024 * 1024


class BackupError(Exception):
    """A backup or restore that could not be done. ``code`` is a short token; messages never hold patient data."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class BackupInfo:
    path: Path
    files: int
    blob_bytes: int
    size_bytes: int


@dataclass(frozen=True)
class RestoreReport:
    created: str
    app_version: str
    schema_revision: str | None
    files: int
    blob_bytes: int
    integrity: str  # what SQLite's own consistency check said


def backup_key(kek: bytes) -> bytes:
    return derive_key(kek, KEY_LABEL)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def archive_name(moment: datetime) -> str:
    return f"{PREFIX}{moment.astimezone(timezone.utc).strftime(_STAMP_FORMAT)}{SUFFIX}"


def archive_time(path: Path) -> datetime | None:
    """When the archive was made, from its name (never from file times, which a copy changes)."""
    found = _STAMP.fullmatch(path.name)
    if not found:
        return None
    return datetime.strptime(found.group(1), _STAMP_FORMAT).replace(tzinfo=timezone.utc)


def list_backups(directory: Path) -> list[tuple[Path, datetime]]:
    """Archives in ``directory``, oldest first."""
    if not directory.is_dir():
        return []
    found = [(p, archive_time(p)) for p in directory.iterdir() if p.is_file()]
    return sorted(((p, t) for p, t in found if t is not None), key=lambda item: item[1])


# ── making a backup ──────────────────────────────────────────────────────────
def _inside(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def _snapshot_database(db_path: Path, into: Path) -> None:
    """A consistent copy of the live database (SQLite's online backup API), safe while the server is writing."""
    source = sqlite3.connect(str(db_path), timeout=30)
    try:
        target = sqlite3.connect(str(into))
        try:
            source.backup(target)
        finally:
            target.close()
    finally:
        source.close()


def _info(name: str, size: int, now: datetime) -> tarfile.TarInfo:
    info = tarfile.TarInfo(name)
    info.size, info.mode, info.mtime = size, 0o600, int(now.timestamp())
    return info


def create_backup(settings: Settings, key: bytes, directory: Path, *, now: datetime | None = None) -> BackupInfo:
    """Write one encrypted archive into ``directory``. ``key`` is ``backup_key(kek)``."""
    now = now or utc_now()
    data_dir = settings.data_dir
    if _inside(directory, data_dir):
        raise BackupError("DIRECTORY_INSIDE_DATA", "the backup directory must not be inside the data directory")
    if not settings.db_path.is_file():
        raise BackupError("NO_DATABASE", "there is no case store to back up")
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    final = directory / archive_name(now)
    if final.exists():
        raise BackupError("EXISTS", "a backup with this timestamp already exists")

    # Plaintext metadata passes through this file for the length of the copy: private, in the data directory
    # (already holding the live database), removed in every outcome.
    fd, snapshot_name = tempfile.mkstemp(prefix=".backup-", suffix=".db", dir=data_dir)
    os.close(fd)
    snapshot = Path(snapshot_name)
    writer: BlobWriter | None = None
    files, blob_bytes = 0, 0
    try:
        os.chmod(snapshot, stat.S_IRUSR | stat.S_IWUSR)
        _snapshot_database(settings.db_path, snapshot)
        writer = BlobWriter(final, key, BLOB_CONTEXT)
        with tarfile.open(fileobj=writer, mode="w|", format=tarfile.PAX_FORMAT) as archive:
            with open(snapshot, "rb") as handle:
                archive.addfile(_info(DB_MEMBER, os.fstat(handle.fileno()).st_size, now), handle)
            cases_dir = data_dir / "cases"
            blobs = sorted(cases_dir.glob("*/*.hse")) if cases_dir.is_dir() else []
            for blob in blobs:
                name = f"blobs/{blob.parent.name}/{blob.name}"
                if not _BLOB_MEMBER.fullmatch(name):
                    continue
                try:
                    with open(blob, "rb") as handle:
                        size = os.fstat(handle.fileno()).st_size
                        archive.addfile(_info(name, size, now), handle)
                except FileNotFoundError:
                    continue  # erased while the backup ran: its key is gone too, so there is nothing to keep
                files += 1
                blob_bytes += size
            manifest = json.dumps(
                {
                    "format": FORMAT,
                    "created": now.astimezone(timezone.utc).isoformat(),
                    "app_version": __version__,
                    "blob_files": files,
                    "blob_bytes": blob_bytes,
                    "schema_revision": _schema_revision(snapshot),
                },
                sort_keys=True,
            ).encode()
            archive.addfile(_info(MANIFEST, len(manifest), now), io.BytesIO(manifest))
        writer.close()
    except BaseException:
        if writer is not None:
            writer.abort()
        raise
    finally:
        snapshot.unlink(missing_ok=True)
    return BackupInfo(path=final, files=files, blob_bytes=blob_bytes, size_bytes=final.stat().st_size)


def _schema_revision(db: Path) -> str | None:
    try:
        connection = sqlite3.connect(str(db))
        try:
            row = connection.execute("SELECT version_num FROM alembic_version").fetchone()
        finally:
            connection.close()
        return row[0] if row else None
    except sqlite3.Error:
        return None


# ── restoring ────────────────────────────────────────────────────────────────
def _copy_member(source, destination: Path, expected: int) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    written = 0
    fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as out:
        while True:
            chunk = source.read(COPY_CHUNK)
            if not chunk:
                break
            out.write(chunk)
            written += len(chunk)
        out.flush()
        os.fsync(out.fileno())
    if written != expected:
        raise BackupError("CORRUPT", "the archive is damaged")


def restore_backup(archive_path: Path, target: Path, key: bytes) -> RestoreReport:
    """Unpack ``archive_path`` into ``target``, which must not exist or must be empty. ``key`` is ``backup_key(kek)``.

    Nothing is written to ``target`` until the whole archive has been decrypted, checked and found consistent:
    a failed restore leaves no half-restored store behind."""
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise BackupError("TARGET_NOT_EMPTY", "restore only into a directory that does not exist or is empty")
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{target.name}-restoring-", dir=target.parent))
    os.chmod(staging, stat.S_IRWXU)
    try:
        report = _unpack(archive_path, staging, key)
        if target.exists():
            target.rmdir()
        os.replace(staging, target)
        return report
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def _unpack(archive_path: Path, staging: Path, key: bytes) -> RestoreReport:
    try:
        reader = BlobReader(archive_path, key, BLOB_CONTEXT)
    except FileNotFoundError:
        raise BackupError("NOT_FOUND", "no such backup file") from None
    except CryptoError:
        # A file that is not a backup, a damaged header, or the wrong key: they look the same on purpose.
        raise BackupError("WRONG_KEY_OR_FILE", "this is not a backup made with this installation's key") from None
    seen: set[str] = set()
    files, blob_bytes = 0, 0
    manifest: dict | None = None
    try:
        with reader, tarfile.open(fileobj=io.BufferedReader(reader, COPY_CHUNK), mode="r|") as archive:
            for member in archive:
                name = member.name
                if not member.isreg() or name in seen:
                    raise BackupError("CORRUPT", "the archive holds something that is not a backup member")
                seen.add(name)
                source = archive.extractfile(member)
                if name == MANIFEST:
                    manifest = json.loads(source.read(1024 * 1024))
                elif name == DB_MEMBER:
                    _copy_member(source, staging / DB_NAME, member.size)
                elif _BLOB_MEMBER.fullmatch(name):
                    case_id, blob = _BLOB_MEMBER.fullmatch(name).groups()
                    _copy_member(source, staging / "cases" / case_id / blob, member.size)
                    files += 1
                    blob_bytes += member.size
                else:
                    raise BackupError("CORRUPT", "the archive holds an unexpected member")
    except (CryptoError, tarfile.TarError, EOFError, json.JSONDecodeError):
        raise BackupError("CORRUPT", "the archive is damaged or incomplete") from None
    if manifest is None or DB_MEMBER not in seen or manifest.get("format") != FORMAT:
        raise BackupError("CORRUPT", "the archive is incomplete")
    if manifest.get("blob_files") != files or manifest.get("blob_bytes") != blob_bytes:
        raise BackupError("CORRUPT", "the archive does not match its manifest")
    integrity = _integrity(staging / DB_NAME)
    if integrity != "ok":
        raise BackupError("CORRUPT", "the restored database failed SQLite's consistency check")
    return RestoreReport(
        created=str(manifest.get("created", "")),
        app_version=str(manifest.get("app_version", "")),
        schema_revision=manifest.get("schema_revision"),
        files=files,
        blob_bytes=blob_bytes,
        integrity=integrity,
    )


def _integrity(db: Path) -> str:
    connection = sqlite3.connect(str(db))
    try:
        return str(connection.execute("PRAGMA integrity_check").fetchone()[0])
    except sqlite3.Error:
        return "unreadable"
    finally:
        connection.close()


def verify_backup(archive_path: Path, key: bytes) -> RestoreReport:
    """The restore drill without keeping the result: unpack into a scratch directory, check, delete it."""
    scratch = Path(tempfile.mkdtemp(prefix="healstation-verify-"))
    try:
        return restore_backup(archive_path, scratch / "store", key)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


# ── keeping the directory tidy ───────────────────────────────────────────────
def prune(directory: Path, keep_days: int, now: datetime | None = None) -> int:
    """Delete archives older than ``keep_days``. The newest archive is never deleted, so a schedule that has
    stalled cannot leave a machine with no backup at all. Returns how many were removed."""
    now = now or utc_now()
    removed = 0
    archives = list_backups(directory)
    for path, made in archives[:-1]:
        if now - made > timedelta(days=keep_days):
            path.unlink(missing_ok=True)
            removed += 1
    for stale in directory.glob(f"{PREFIX}*{SUFFIX}{PART_SUFFIX}") if directory.is_dir() else []:
        if time.time() - stale.stat().st_mtime > 24 * 3600:  # a backup that died part-way
            stale.unlink(missing_ok=True)
    return removed


# ── the nightly schedule ─────────────────────────────────────────────────────
class BackupService:
    """Runs the nightly backup from the server's maintenance loop (Mode B), when ``BACKUP_DIR`` is set."""

    def __init__(
        self,
        settings: Settings,
        key: bytes,
        *,
        metrics: Metrics | None = None,
        audit=None,
        now: Callable[[], datetime] = utc_now,
        local_tz: tzinfo | None = None,
    ):
        self.settings = settings
        self._key = key
        self.metrics = metrics
        self.audit = audit
        self._now = now
        self._tz = local_tz
        self._lock = threading.Lock()

    @property
    def directory(self) -> Path | None:
        return Path(self.settings.backup_dir) if self.settings.backup_dir else None

    @property
    def enabled(self) -> bool:
        return self.directory is not None

    def last_success(self) -> datetime | None:
        directory = self.directory
        archives = list_backups(directory) if directory else []
        return archives[-1][1] if archives else None

    def due(self) -> bool:
        """After the configured hour (local time), and no backup yet today."""
        if not self.enabled:
            return False
        local_now = self._now().astimezone(self._tz)
        if local_now.hour < self.settings.backup_hour:
            return False
        last = self.last_success()
        return last is None or last.astimezone(self._tz).date() < local_now.date()

    def run_if_due(self) -> BackupInfo | None:
        return self.run() if self.due() else None

    def run(self) -> BackupInfo | None:
        """Make one backup and tidy up. Never raises: a failed backup is logged, counted and shown by ``/metrics``."""
        directory = self.directory
        if directory is None or not self._lock.acquire(blocking=False):
            return None
        try:
            started = time.monotonic()
            info = create_backup(self.settings, self._key, directory, now=self._now())
            removed = prune(directory, self.settings.backup_keep_days, self._now())
            self._record("ok", info=info, removed=removed, seconds=time.monotonic() - started)
            return info
        except BackupError as error:
            self._record("failed", code=error.code)
        except Exception as error:
            self._record("failed", code=type(error).__name__)
        finally:
            self._lock.release()
        return None

    def _record(self, outcome: str, *, info: BackupInfo | None = None, removed: int = 0, seconds: float = 0.0, code=""):
        if self.metrics is not None:
            self.metrics.count("healstation_backups_total", outcome=outcome)
        if outcome == "ok":
            logger.info(
                "Backup written",
                extra={
                    "hs": {
                        "event": "backup",
                        "count": info.files,
                        "size_bytes": info.size_bytes,
                        "duration_ms": int(seconds * 1000),
                    }
                },
            )
        else:
            logger.error("Backup failed", extra={"hs": {"event": "backup", "reason_code": code}})
        if self.audit is not None:
            detail = {"files": info.files, "removed": removed} if info else {"reason": code}
            with contextlib.suppress(Exception):  # the log must never take the service down
                self.audit.record("backup.create", actor="system", role="system", outcome=outcome, detail=detail)
