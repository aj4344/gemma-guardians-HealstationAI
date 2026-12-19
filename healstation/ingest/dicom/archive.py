"""Safe reading of a ZIP of DICOM files (IMGX-01).

A ZIP from a hospital's export tool is untrusted input like any other. Nothing here ever extracts to disk: entries
are read straight from the (encrypted) upload into memory, one at a time, with every limit enforced before the
data is trusted:

  * the entry count is read from the end-of-central-directory record *before* the directory is loaded, so a ZIP
    that lists millions of files cannot exhaust memory by being opened;
  * entry count, total and per-entry uncompressed size, and the per-entry compression ratio are checked from the
    directory and again while reading (the directory can lie);
  * absolute paths, ``..``, drive letters, NUL bytes, symlinks, encrypted entries and nested archives are refused.

Entry names are never used for anything: not stored, not logged.
"""

from __future__ import annotations

import io
import stat
import struct
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from typing import BinaryIO

DICOM_OFFSET = 128  # the preamble; "DICM" follows it
ARCHIVE_MAGICS = (b"PK\x03\x04", b"PK\x05\x06", b"\x1f\x8b", b"7z\xbc\xaf", b"Rar!", b"BZh")
RATIO_MIN_BYTES = 1024 * 1024  # a small entry that compresses well is harmless; the totals bound the rest
MAX_DIRECTORY_BYTES = 8 * 1024 * 1024
EOCD = struct.Struct("<4s4H2LH")
_ALLOWED_METHODS = (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
CHUNK = 1024 * 1024


class ArchiveRejected(Exception):
    """The archive cannot be used; ``code`` is the reason code shown to the worker."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Limits:
    max_entries: int
    max_total_bytes: int
    max_entry_bytes: int
    max_ratio: int


def read_fully(source: BinaryIO, size: int) -> bytes:
    """Up to ``size`` bytes. A ``read(n)`` on the encrypted upload stops at a chunk boundary, so loop until the
    requested amount (or the end of the file) is in."""
    parts: list[bytes] = []
    left = size
    while left > 0:
        chunk = source.read(left)
        if not chunk:
            break
        parts.append(chunk)
        left -= len(chunk)
    return b"".join(parts)


def _entry_count(source: BinaryIO, max_entries: int) -> None:
    """Refuse an absurd entry count from the end-of-central-directory record, before ``ZipFile`` loads the list."""
    source.seek(0, io.SEEK_END)
    size = source.tell()
    window = min(size, 22 + 65535)
    source.seek(size - window)
    tail = read_fully(source, window)
    at = tail.rfind(b"PK\x05\x06")
    if at < 0 or len(tail) - at < EOCD.size:
        raise ArchiveRejected("CORRUPT_FILE")
    _sig, _disk, _cd_disk, _here, total, cd_size, _cd_offset, _comment = EOCD.unpack_from(tail, at)
    # 0xFFFF / 0xFFFFFFFF mean "see the Zip64 record": far beyond any limit this product allows.
    if total == 0xFFFF or cd_size == 0xFFFFFFFF or total > max_entries + 64 or cd_size > MAX_DIRECTORY_BYTES:
        raise ArchiveRejected("ZIP_BOMB")


def unsafe_name(name: str) -> bool:
    if not name or "\x00" in name or name.startswith(("/", "\\")):
        return True
    if len(name) > 1 and name[1] == ":":  # a drive letter
        return True
    return any(part == ".." for part in name.replace("\\", "/").split("/"))


@dataclass(frozen=True)
class Entry:
    info: zipfile.ZipInfo
    order: int


def inspect(source: BinaryIO, limits: Limits) -> list[Entry]:
    """The file entries of the archive, or ArchiveRejected. Directories are dropped."""
    _entry_count(source, limits.max_entries)
    source.seek(0)
    try:
        archive = zipfile.ZipFile(source)
        infos = archive.infolist()
    except (zipfile.BadZipFile, OSError, ValueError, NotImplementedError, EOFError):
        raise ArchiveRejected("CORRUPT_FILE") from None
    entries: list[Entry] = []
    total = 0
    for info in infos:
        if unsafe_name(info.filename):
            raise ArchiveRejected("ZIP_PATH_TRAVERSAL")
        if stat.S_ISLNK(info.external_attr >> 16):
            raise ArchiveRejected("ZIP_PATH_TRAVERSAL")
        if info.is_dir():
            continue
        if info.flag_bits & 0x1:  # encrypted: cannot be read, and not something to ask a worker to unlock here
            raise ArchiveRejected("CORRUPT_FILE")
        if info.compress_type not in _ALLOWED_METHODS:
            raise ArchiveRejected("CORRUPT_FILE")
        if info.file_size > limits.max_entry_bytes:
            raise ArchiveRejected("ZIP_BOMB")
        if info.file_size >= RATIO_MIN_BYTES and info.file_size > limits.max_ratio * max(info.compress_size, 1):
            raise ArchiveRejected("ZIP_BOMB")
        total += info.file_size
        if total > limits.max_total_bytes:
            raise ArchiveRejected("ZIP_BOMB")
        entries.append(Entry(info, len(entries)))
        if len(entries) > limits.max_entries:
            raise ArchiveRejected("ZIP_BOMB")
    if not entries:
        raise ArchiveRejected("CORRUPT_FILE")
    return entries


def _read_entry(archive: zipfile.ZipFile, entry: Entry, budget: list[int]) -> bytes:
    """One entry's bytes, never more than it declared and never more than what is left of the total budget."""
    declared = entry.info.file_size
    out = bytearray()
    try:
        with archive.open(entry.info) as stream:
            while chunk := stream.read(min(CHUNK, declared - len(out) + 1)):
                out.extend(chunk)
                budget[0] -= len(chunk)
                if len(out) > declared or budget[0] < 0:
                    raise ArchiveRejected("ZIP_BOMB")
    except ArchiveRejected:
        raise
    except (zipfile.BadZipFile, OSError, ValueError, EOFError, NotImplementedError, RuntimeError):
        raise ArchiveRejected("CORRUPT_FILE") from None
    return bytes(out)


def is_dicom(data: bytes) -> bool:
    return len(data) > DICOM_OFFSET + 4 and data[DICOM_OFFSET : DICOM_OFFSET + 4] == b"DICM"


def is_nested_archive(data: bytes, name: str) -> bool:
    return data.startswith(ARCHIVE_MAGICS) or name.lower().endswith((".zip", ".gz", ".7z", ".rar", ".tar", ".bz2"))


def iter_files(
    source: BinaryIO, entries: list[Entry], limits: Limits, only: set[int] | None = None
) -> Iterator[tuple[int, bytes]]:
    """``(entry order, bytes)`` for each DICOM file of the archive, in directory order. Files without the DICM marker
    are skipped (a readme, a thumbnail); a nested archive is refused outright. With ``only``, entries outside that set
    are not even decompressed."""
    source.seek(0)
    archive = zipfile.ZipFile(source)
    budget = [limits.max_total_bytes]
    for entry in entries:
        if only is not None and entry.order not in only:
            continue
        data = _read_entry(archive, entry, budget)
        if is_nested_archive(data, entry.info.filename):
            raise ArchiveRejected("UNSUPPORTED_TYPE")
        if is_dicom(data):
            yield entry.order, data
