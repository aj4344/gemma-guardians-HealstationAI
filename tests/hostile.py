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

from tests import dicom_helpers as dicom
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


def _pdf(objects: list[bytes], root: int = 1) -> bytes:
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % number + body + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    for offset in offsets:
        out.write(b"%010d 00000 n \n" % offset)
    out.write(b"trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, root, xref))
    return out.getvalue()


def pdf_flate_bomb(megabytes: int = 1500) -> bytes:
    """A page whose content stream inflates ~1,000:1 (about 1.5 GB of spaces from ~1.5 MB on disk)."""
    deflater = zlib.compressobj(9)
    chunk = b" " * (1024 * 1024)
    packed = b"".join(deflater.compress(chunk) for _ in range(megabytes)) + deflater.flush()
    return _pdf(
        [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >>",
            b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(packed) + packed + b"\nendstream",
        ]
    )


def pdf_page_tree_loop() -> bytes:
    """The page tree's only kid is the page tree itself."""
    return _pdf(
        [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [2 0 R] /Count 1 >>",
        ]
    )


def pdf_many_pages(count: int) -> bytes:
    kids = b" ".join(b"%d 0 R" % (3 + i) for i in range(count))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [" + kids + b"] /Count %d >>" % count,
    ]
    objects += [b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >>"] * count
    return _pdf(objects)


def pdf_encrypted() -> bytes:
    import pypdf

    writer = pypdf.PdfWriter(clone_from=io.BytesIO(minimal_pdf()))
    writer.encrypt("owner-and-user-password")
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def pdf_damaged() -> bytes:
    """Starts and ends like a PDF but the body is noise."""
    rng = np.random.default_rng(11)
    return b"%PDF-1.7\n" + bytes(rng.integers(0, 256, 4000, dtype=np.uint8)) + b"\nstartxref\n99999\n%%EOF\n"


def pdf_zero_pages() -> bytes:
    return _pdf([b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [] /Count 0 >>"])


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


def dicom_zip_many_entries() -> bytes:
    """A small, valid archive whose end record claims far more entries than any study has."""
    data = bytearray(dicom.zip_of({"a.dcm": dicom.ct_slice(0, 1)}))
    at = data.rfind(b"PK\x05\x06")
    struct.pack_into("<HH", data, at + 8, 60000, 60000)
    return bytes(data)


def dicom_huge_geometry() -> bytes:
    """A scan whose header says 30 000 x 30 000 pixels while carrying a few kilobytes of them."""
    from pydicom import dcmread

    ds = dcmread(io.BytesIO(dicom.ct_slice(0, 1)))
    ds.Rows = ds.Columns = 30000
    return dicom.write(ds)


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
        # ── scans (DICOM) ────────────────────────────────────────────────────────────
        Sample(
            "zip that is not a zip", b"PK\x03\x04" + b"\x00" * 100, "series.zip", "application/zip", job="CORRUPT_FILE"
        ),
        Sample(
            "dicom zip bomb (200 MB of zeros)",
            dicom.zip_of({"a.dcm": b"\x00" * (200 << 20)}),
            "series.zip",
            "application/zip",
            job="ZIP_BOMB",
        ),
        Sample(
            "dicom zip claiming 60 000 entries",
            dicom_zip_many_entries(),
            "series.zip",
            "application/zip",
            job="ZIP_BOMB",
        ),
        Sample(
            "dicom zip with a path that climbs out",
            dicom.zip_of({"../../etc/cron.d/x.dcm": dicom.ct_slice(0, 1)}),
            "series.zip",
            "application/zip",
            job="ZIP_PATH_TRAVERSAL",
        ),
        Sample(
            "dicom zip holding another zip",
            dicom.zip_of({"a.dcm": dicom.ct_slice(0, 1), "inner.zip": dicom.zip_of({"b.dcm": dicom.ct_slice(1, 2)})}),
            "series.zip",
            "application/zip",
            job="UNSUPPORTED_TYPE",
        ),
        Sample(
            "dicom zip with only a structured report",
            dicom.zip_of({"report.dcm": dicom.structured_report()}),
            "series.zip",
            "application/zip",
            job="DICOM_UNSUPPORTED_SOP",
        ),
        Sample(
            "dicom header claiming 900 MP",
            dicom_huge_geometry(),
            "scan.dcm",
            "application/dicom",
            job="IMAGE_TOO_LARGE",
        ),
        Sample(
            "dicom with its pixel data cut off",
            dicom.ct_slice(0, 1)[:-3000],
            "scan.dcm",
            "application/dicom",
            job=("CORRUPT_FILE", "DICOM_UNSUPPORTED_SYNTAX"),
        ),
        Sample(
            "dicom with identifying text burned in",
            dicom.xray(text="SENTINELNAME 4711", burned_in="YES"),
            "scan.dcm",
            "application/dicom",
            job="READY",
            note="accepted; the text is blanked, or the image is flagged and kept out of exports",
        ),
        Sample("pdf with a text layer", minimal_pdf(), "lab.pdf", "application/pdf", job="READY"),
        Sample(
            "pdf with javascript",
            pdf_with_javascript(),
            "lab.pdf",
            "application/pdf",
            job="READY",
            note="accepted, but its script is never run: the parser only reads text",
        ),
        Sample(
            "pdf flate bomb (1.5 GB of spaces)",
            pdf_flate_bomb(),
            "lab.pdf",
            "application/pdf",
            job="READY",
            note="the stream is cut off at the decode cap, so the page has no text and is treated as a scan",
        ),
        Sample(
            "pdf page tree that loops",
            pdf_page_tree_loop(),
            "lab.pdf",
            "application/pdf",
            job="PDF_UNREADABLE",
        ),
        Sample("pdf with 200 pages", pdf_many_pages(200), "lab.pdf", "application/pdf", job="PDF_TOO_MANY_PAGES"),
        Sample("pdf with no pages", pdf_zero_pages(), "lab.pdf", "application/pdf", job="PDF_UNREADABLE"),
        Sample("password-protected pdf", pdf_encrypted(), "lab.pdf", "application/pdf", job="PDF_ENCRYPTED"),
        Sample("pdf body is noise", pdf_damaged(), "lab.pdf", "application/pdf", job="PDF_UNREADABLE"),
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
