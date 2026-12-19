"""Builders for the hostile-file corpus (PRD §12). Generated, not committed, so the repository
carries no binary blobs and every sample's intent is readable.

Each sample says what it is, how it is sent, and what must happen:
  ``gate``  -> refused at upload with (HTTP status, reason code); nothing is stored
  ``job``   -> accepted, then rejected by processing with a reason code (or finished READY)
"""

from __future__ import annotations

import io
import struct
import wave
import zlib
from dataclasses import dataclass

import numpy as np

from tests.helpers import audio_bytes, jpeg_bytes, minimal_pdf, png_bytes


@dataclass
class Sample:
    name: str
    data: bytes
    filename: str
    content_type: str
    endpoint: str = "attachments"  # or "transcriptions"
    gate: tuple[int, str] | None = None
    job: str | tuple[str, ...] | None = None  # expected reason code(s) after processing; "READY" if it may succeed
    note: str = ""


def _png_chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)


def png_bomb(width: int = 30_000, height: int = 30_000) -> bytes:
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", header)
        + _png_chunk(b"IDAT", zlib.compress(b"\x00" * 100))
        + _png_chunk(b"IEND", b"")
    )


def png_truncated_idat() -> bytes:
    data = png_bytes(size=(200, 200))
    return data[: len(data) // 2]


def webp_huge_canvas() -> bytes:
    """A WebP whose VP8X chunk declares a 16384 x 16384 canvas (268 megapixels)."""
    canvas = (16384 - 1).to_bytes(3, "little") * 2
    vp8x = struct.pack("<I", 0) + canvas  # flags, then width-1 and height-1
    body = b"WEBP" + b"VP8X" + struct.pack("<I", len(vp8x)) + vp8x
    return b"RIFF" + struct.pack("<I", len(body)) + body


def jpeg_with_hostile_exif() -> bytes:
    """A JPEG whose EXIF block claims huge, overlapping tag data."""
    ifd = struct.pack(">H", 4)
    for tag in (0x010F, 0x0110, 0x0131, 0x9286):
        ifd += struct.pack(">HHII", tag, 2, 0x00FFFFFF, 8)  # ASCII value of ~16 MB at offset 8
    tiff = b"MM\x00\x2a" + struct.pack(">I", 8) + ifd + struct.pack(">I", 0)
    exif = b"Exif\x00\x00" + tiff
    app1 = b"\xff\xe1" + struct.pack(">H", len(exif) + 2) + exif
    clean = jpeg_bytes(size=(40, 40))
    return clean[:2] + app1 + clean[2:]


def jpeg_pdf_polyglot() -> bytes:
    clean = jpeg_bytes()
    return clean[:20] + b"%PDF-1.4 hidden" + clean[20:]


def jpeg_with_zip_tail() -> bytes:
    import zipfile

    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("payload.txt", "x")
    return jpeg_bytes() + archive.getvalue()


def pdf_with_javascript() -> bytes:
    return minimal_pdf().replace(
        b"/Type /Catalog", b"/Type /Catalog /OpenAction << /S /JavaScript /JS (app.alert(1)) >>"
    )


def wav_long(seconds: int = 600, rate: int = 8000) -> bytes:
    """A 10-minute recording: small on disk, over the duration limit when decoded."""
    t = np.arange(seconds * rate) / rate
    samples = (127 * np.sin(2 * np.pi * 440 * t) + 128).astype(np.uint8)
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(1)
        w.setframerate(rate)
        w.writeframes(samples.tobytes())
    return out.getvalue()


def wav_header_lies_about_size() -> bytes:
    """RIFF/data chunk sizes claim ~4 GB; only a few hundred bytes follow."""
    data = b"\x80" * 400
    return (
        b"RIFF"
        + struct.pack("<I", 0xFFFFFFF0)
        + b"WAVEfmt "
        + struct.pack("<IHHIIHH", 16, 1, 1, 8000, 8000, 1, 8)
        + b"data"
        + struct.pack("<I", 0xFFFFFFF0)
        + data
    )


def corpus() -> list[Sample]:
    rng = np.random.default_rng(7)
    noise = bytes(rng.integers(0, 256, 100_000, dtype=np.uint8))
    return [
        # ── refused at the upload gate ───────────────────────────────────────────────
        Sample(
            "exe renamed .pdf",
            b"MZ\x90\x00" + b"\x00" * 300,
            "report.pdf",
            "application/pdf",
            gate=(415, "UNSUPPORTED_TYPE"),
        ),
        Sample(
            "exe claiming to be a png",
            b"MZ\x90\x00" + b"\x00" * 300,
            "scan.png",
            "image/png",
            gate=(415, "UNSUPPORTED_TYPE"),
        ),
        Sample("jpeg labelled pdf", jpeg_bytes(), "report.pdf", "application/pdf", gate=(415, "TYPE_MISMATCH")),
        Sample("jpeg with a .pdf name", jpeg_bytes(), "report.pdf", "image/jpeg", gate=(415, "TYPE_MISMATCH")),
        Sample("jpeg+pdf polyglot", jpeg_pdf_polyglot(), "photo.jpg", "image/jpeg", gate=(415, "POLYGLOT_FILE")),
        Sample("pdf (no processor yet)", minimal_pdf(), "lab.pdf", "application/pdf", gate=(415, "UNSUPPORTED_TYPE")),
        Sample(
            "pdf with javascript", pdf_with_javascript(), "lab.pdf", "application/pdf", gate=(415, "UNSUPPORTED_TYPE")
        ),
        Sample(
            "zip (no processor yet)",
            b"PK\x03\x04" + b"\x00" * 100,
            "series.zip",
            "application/zip",
            gate=(415, "UNSUPPORTED_TYPE"),
        ),
        Sample(
            "svg with script",
            b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>",
            "x.svg",
            "image/svg+xml",
            gate=(415, "UNSUPPORTED_TYPE"),
        ),
        Sample(
            "html disguised as jpg",
            b"<html><script>alert(1)</script></html>",
            "x.jpg",
            "image/jpeg",
            gate=(415, "UNSUPPORTED_TYPE"),
        ),
        Sample(
            "tiff (decoder not allowed)",
            b"II*\x00" + b"\x00" * 200,
            "x.tif",
            "image/tiff",
            gate=(415, "UNSUPPORTED_TYPE"),
        ),
        Sample(
            "image sent for transcription",
            png_bytes(),
            "x.png",
            "image/png",
            endpoint="transcriptions",
            gate=(415, "UNSUPPORTED_TYPE"),
        ),
        Sample(
            "audio sent as an attachment",
            audio_bytes(seconds=0.5),
            "x.webm",
            "audio/webm",
            gate=(415, "UNSUPPORTED_TYPE"),
        ),
        # ── accepted, then rejected by processing ────────────────────────────────────
        Sample("png decompression bomb (900 MP)", png_bomb(), "scan.png", "image/png", job="IMAGE_TOO_LARGE"),
        Sample(
            "webp with a 268 MP canvas",
            webp_huge_canvas(),
            "x.webp",
            "image/webp",
            job=("IMAGE_TOO_LARGE", "CORRUPT_FILE"),
            note="newer Pillow reads the declared size, older Pillow fails on the missing image data: both reject it",
        ),
        Sample("png truncated mid-data", png_truncated_idat(), "scan.png", "image/png", job="CORRUPT_FILE"),
        Sample("jpeg truncated", jpeg_bytes(size=(200, 200))[:300], "photo.jpg", "image/jpeg", job="CORRUPT_FILE"),
        Sample(
            "heic brand with garbage",
            b"\x00\x00\x00\x18ftypheic" + noise[:2000],
            "IMG.HEIC",
            "image/heic",
            job="CORRUPT_FILE",
        ),
        Sample(
            "jpeg with hostile exif",
            jpeg_with_hostile_exif(),
            "photo.jpg",
            "image/jpeg",
            job="READY",
            note="EXIF is dropped",
        ),
        Sample("jpeg with a zip appended", jpeg_with_zip_tail(), "photo.jpg", "image/jpeg", job="POLYGLOT_FILE"),
        Sample(
            "ten minutes of audio in 4.8 MB",
            wav_long(),
            "rec.wav",
            "audio/wav",
            endpoint="transcriptions",
            job="AUDIO_TOO_LONG",
        ),
        Sample(
            "wav claiming 4 GB",
            wav_header_lies_about_size(),
            "rec.wav",
            "audio/wav",
            endpoint="transcriptions",
            job="READY",
            note="short audio; accepted or rejected, never a crash",
        ),
        Sample(
            "webm header then garbage",
            b"\x1a\x45\xdf\xa3" + noise[:5000],
            "rec.webm",
            "audio/webm",
            endpoint="transcriptions",
            job="CORRUPT_FILE",
        ),
        Sample(
            "mp3 frame-sync noise",
            b"\xff\xfb\x90\x00" + noise,
            "rec.mp3",
            "audio/mpeg",
            endpoint="transcriptions",
            job="CORRUPT_FILE",
        ),
        Sample(
            "ogg truncated",
            audio_bytes("ogg", "libopus", seconds=1)[:400],
            "rec.ogg",
            "audio/ogg",
            endpoint="transcriptions",
            job="CORRUPT_FILE",
        ),
    ]
