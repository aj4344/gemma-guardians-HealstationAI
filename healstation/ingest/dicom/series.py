"""Reading a DICOM upload through the sandbox and choosing the key images (IMGX-01, IMGX-02, IMGX-05).

The upload (one ``.dcm`` or a ZIP of a study) is read twice by a child process that has CPU, memory and file
limits (``worker.py``): a *survey* of every image's header and a cheap intensity statistic, then a *render* of only
the chosen key images. Nothing here parses DICOM itself: the child's answers are validated numbers and short codes.
"""

from __future__ import annotations

import math
import re
import struct
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO

from healstation.ingest.dicom import archive
from healstation.ingest.pdf.sandbox import WorkerReply, run_child
from healstation.settings import Settings

WORKER = Path(__file__).with_name("worker.py")
MAX_REPLY = 96 * 1024 * 1024
UID_RE = re.compile(r"^[0-9]+(\.[0-9]+)*$")
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
EVENLY_SHARE = 0.75  # of the key images are evenly spaced through the series; the rest are the most varied ones


class DicomRejected(Exception):
    """The scan cannot be used; ``code`` is the reason code shown to the worker."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


# ── feeding the child ────────────────────────────────────────────────────────────────────────────────


class FramedSource:
    """A file-like object that frames each DICOM file as ``length + bytes`` and ends with a zero length.

    If reading the archive fails part-way the error is kept in ``error`` and the stream is cut short, which makes
    the child stop; the caller raises ``error`` in preference to the child's complaint.
    """

    def __init__(self, files: Iterator[tuple[int, bytes]]):
        self._files = files
        self._buffer = b""
        self._done = False
        self.orders: list[int] = []
        self.error: Exception | None = None

    def read(self, size: int = -1) -> bytes:
        size = 1024 * 1024 if size is None or size < 0 else size
        while len(self._buffer) < size and not self._done:
            try:
                order, data = next(self._files)
            except StopIteration:
                self._buffer += struct.pack(">Q", 0)
                self._done = True
            except Exception as error:  # ArchiveRejected, DicomRejected: reported by the caller
                self.error = error
                self._done = True
            else:
                self.orders.append(order)
                self._buffer += struct.pack(">Q", len(data)) + data
        chunk, self._buffer = self._buffer[:size], self._buffer[size:]
        return chunk


def _limits(settings: Settings) -> archive.Limits:
    return archive.Limits(
        max_entries=settings.max_dicom_files,
        max_total_bytes=settings.max_dicom_uncompressed_bytes,
        max_entry_bytes=settings.max_dicom_file_bytes,
        max_ratio=settings.max_zip_ratio,
    )


@dataclass
class Upload:
    """Where the DICOM files come from: one file or the entries of a ZIP."""

    source: BinaryIO
    is_zip: bool
    settings: Settings
    entries: list[archive.Entry] = field(default_factory=list)

    def prepare(self) -> None:
        if self.is_zip:
            try:
                self.entries = archive.inspect(self.source, _limits(self.settings))
            except archive.ArchiveRejected as rejected:
                raise DicomRejected(rejected.code) from None

    def files(self, only: set[int] | None = None) -> Iterator[tuple[int, bytes]]:
        if self.is_zip:
            try:
                yield from archive.iter_files(self.source, self.entries, _limits(self.settings), only)
            except archive.ArchiveRejected as rejected:
                raise DicomRejected(rejected.code) from None
            return
        self.source.seek(0)
        data = archive.read_fully(self.source, self.settings.max_dicom_file_bytes + 1)
        if len(data) > self.settings.max_dicom_file_bytes:
            raise DicomRejected("FILE_TOO_LARGE")
        if not archive.is_dicom(data):
            raise DicomRejected("CORRUPT_FILE")
        yield 0, data


def _run(mode: str, extra: dict, files: Iterator[tuple[int, bytes]], settings: Settings, *, timeout: float):
    framed = FramedSource(files)
    args = {
        "cpu_seconds": settings.dicom_worker_cpu_seconds,
        "memory_mb": settings.dicom_worker_memory_mb,
        "max_file_bytes": settings.max_dicom_file_bytes,
        "max_files": settings.max_dicom_files,
        "max_slice_pixels": settings.max_dicom_slice_pixels,
        **extra,
    }
    try:
        reply = run_child(
            WORKER,
            mode,
            args,
            framed,
            timeout=timeout,
            max_reply=MAX_REPLY,
            reject=DicomRejected,
            fail_code="CORRUPT_FILE",
        )
    except DicomRejected:
        if framed.error is not None:
            raise _as_rejected(framed.error) from None
        raise
    if framed.error is not None:
        raise _as_rejected(framed.error)
    return reply, framed.orders


def _as_rejected(error: Exception) -> DicomRejected:
    return error if isinstance(error, DicomRejected) else DicomRejected(getattr(error, "code", "CORRUPT_FILE"))


# ── the survey and the choice of key images ──────────────────────────────────────────────────────────


@dataclass
class Image:
    order: int  # the archive entry it came from
    file: int  # position in the survey stream
    frame: int
    position: float
    variance: float


@dataclass
class Series:
    uid: str
    modality: str
    images: list[Image]
    burned_in: str | None
    samples: int
    sop: str

    @property
    def count(self) -> int:
        return len(self.images)


@dataclass
class Survey:
    series: list[Series]
    total_files: int
    skipped_non_image: int
    skipped_unreadable: int
    series_dropped: int


def _num(value, default: float = 0.0) -> float:
    return (
        float(value)
        if isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)
        else default
    )


def run_survey(upload: Upload, settings: Settings, *, timeout: float) -> Survey:
    reply, orders = _run("survey", {}, upload.files(), settings, timeout=timeout)
    files = reply.header.get("files")
    if not isinstance(files, list) or len(files) != len(orders):
        raise DicomRejected("CORRUPT_FILE")
    by_series: dict[str, Series] = {}
    not_image = unreadable = 0
    first_code: str | None = None
    for item in files:
        if not isinstance(item, dict):
            raise DicomRejected("CORRUPT_FILE")
        kind = item.get("kind")
        if kind == "not_image":
            not_image += 1
            continue
        if kind != "image":
            unreadable += 1
            code = item.get("code")
            first_code = first_code or (code if isinstance(code, str) and code.isupper() else "CORRUPT_FILE")
            continue
        uid = item.get("series_uid") if isinstance(item.get("series_uid"), str) else ""
        if uid and not UID_RE.match(uid):
            uid = ""
        file_index = int(_num(item.get("i"), -1))
        if not 0 <= file_index < len(orders):
            raise DicomRejected("CORRUPT_FILE")
        variances = item.get("variance") if isinstance(item.get("variance"), list) else [0.0]
        modality = item.get("modality") if isinstance(item.get("modality"), str) else "OT"
        series = by_series.setdefault(
            uid,
            Series(
                uid, modality, [], item.get("burned_in"), int(_num(item.get("samples"), 1)), str(item.get("sop") or "")
            ),
        )
        base = _num(item.get("pos"))
        for frame, variance in enumerate(variances[:2000]):
            series.images.append(Image(orders[file_index], file_index, frame, base + frame * 1e-6, _num(variance)))
    ordered = sorted(by_series.values(), key=lambda s: -s.count)
    if not ordered:
        if first_code:
            raise DicomRejected(first_code)
        raise DicomRejected("DICOM_UNSUPPORTED_SOP" if not_image else "CORRUPT_FILE")
    kept = ordered[: settings.max_dicom_series]
    for series in kept:
        series.images.sort(key=lambda image: image.position)
    return Survey(kept, len(files), not_image, unreadable, len(ordered) - len(kept))


def pick_key_images(images: list[Image], limit: int) -> list[Image]:
    """At most ``limit`` images: mostly evenly spaced through the series (coverage), the rest the most varied ones
    (where something is going on). Returned in series order."""
    if len(images) <= limit:
        return list(images)
    even = min(limit, max(1, math.ceil(limit * EVENLY_SHARE)))
    chosen = {round(i * (len(images) - 1) / (even - 1)) for i in range(even)} if even > 1 else {len(images) // 2}
    by_variance = sorted((i for i in range(len(images)) if i not in chosen), key=lambda i: -images[i].variance)
    for index in by_variance:
        if len(chosen) >= limit:
            break
        chosen.add(index)
    return [images[i] for i in sorted(chosen)]


# ── the render pass ─────────────────────────────────────────────────────────────────────────────────


@dataclass
class Rendered:
    image: Image
    meta: dict
    kind: str  # "gray" | "rgb"
    scale: float
    offset: float
    width: int
    height: int
    png: bytes


def run_render(upload: Upload, chosen: list[Image], settings: Settings, *, timeout: float) -> list[Rendered]:
    orders = sorted({image.order for image in chosen})
    rank = {order: position for position, order in enumerate(orders)}
    select = [{"file": rank[image.order], "frame": image.frame} for image in chosen]
    reply, sent = _run(
        "render",
        {"select": select, "max_edge": settings.dicom_key_image_edge_px},
        upload.files(set(orders)),
        settings,
        timeout=timeout,
    )
    if sent != orders:
        raise DicomRejected("CORRUPT_FILE")
    return parse_render_reply(reply, {(rank[image.order], image.frame): image for image in chosen})


def parse_render_reply(reply: WorkerReply, requested: dict[tuple[int, int], Image]) -> list[Rendered]:
    """Validate the child's answer against what was asked: every image exactly once, each a real PNG. The result is
    in series order, whatever order the child produced them in."""
    slices = reply.header.get("slices")
    if not isinstance(slices, list):
        raise DicomRejected("CORRUPT_FILE")
    found: dict[tuple[int, int], Rendered] = {}
    cursor = 0
    for item in slices:
        if not isinstance(item, dict) or item.get("kind") not in ("gray", "rgb"):
            raise DicomRejected("CORRUPT_FILE")
        key = (item.get("file"), item.get("frame"))
        length = item.get("bytes")
        if key not in requested or key in found:
            raise DicomRejected("CORRUPT_FILE")
        if not isinstance(length, int) or length <= 0 or cursor + length > len(reply.payload):
            raise DicomRejected("CORRUPT_FILE")
        png = reply.payload[cursor : cursor + length]
        cursor += length
        if not png.startswith(PNG_SIGNATURE):
            raise DicomRejected("CORRUPT_FILE")
        found[key] = Rendered(
            image=requested[key],
            meta=item.get("meta") if isinstance(item.get("meta"), dict) else {},
            kind=item["kind"],
            scale=_num(item.get("scale"), 1.0),
            offset=_num(item.get("offset")),
            width=int(_num(item.get("width"))),
            height=int(_num(item.get("height"))),
            png=png,
        )
    if len(found) != len(requested) or cursor != len(reply.payload):
        raise DicomRejected("CORRUPT_FILE")
    return sorted(found.values(), key=lambda rendered: rendered.image.position)
