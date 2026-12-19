"""IMG-01, IMG-02: photos are decoded under limits and re-encoded without metadata."""

import io
import struct
import time
import tracemalloc
import zlib

import pytest
from PIL import Image

from healstation.ingest.images import ImageRejected, sanitize_image
from tests.helpers import jpeg_bytes, new_case, upload

GPS_IFD = 0x8825
ORIENTATION = 0x0112


def _exif_with_gps_and_rotation() -> bytes:
    exif = Image.Exif()
    exif[ORIENTATION] = 6  # rotate 90° clockwise to display
    exif[0x010F] = "PhoneMaker"
    exif[0x9286] = "Patient Ramesh, village Khed"  # UserComment-like free text
    exif.get_ifd(GPS_IFD).update({1: "N", 2: (18.0, 31.0, 12.0), 3: "E", 4: (73.0, 51.0, 24.0)})
    return exif.tobytes()


def _bomb_png(width=30_000, height=30_000) -> bytes:
    """A PNG whose header claims 900 megapixels; the pixel data is tiny."""

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(b"\x00" * 100))
        + chunk(b"IEND", b"")
    )


def process(client, runtime, data, filename="photo.jpg", content_type="image/jpeg"):
    case_id = new_case(client)
    response = upload(client, case_id, data, filename=filename, content_type=content_type)
    assert response.status_code == 202, response.text
    body = response.json()
    job = runtime.queue.wait(body["job_id"], timeout=20)
    view = client.get(f"/api/v2/cases/{case_id}/attachments/{body['attachment_id']}").json()
    return case_id, view, job


def _sanitized(runtime, case_id):
    [derivative] = runtime.attachments.derivatives(case_id, type_="sanitized_image")
    data = runtime.cases.blobs.read_bytes(case_id, derivative["blob_id"], runtime.cases.key(case_id))
    return derivative, data


def test_exif_gps_is_stripped_and_orientation_applied(client, runtime):
    original = jpeg_bytes(size=(80, 40), exif=_exif_with_gps_and_rotation())
    assert b"Ramesh" in original
    case_id, view, job = process(client, runtime, original)
    assert job.status == "SUCCEEDED" and view["stage"] == "READY"
    assert {k: v for k, v in view["summary"].items() if k in {"type", "format", "width", "height"}} == {
        "type": "photo",
        "format": "jpeg",
        "width": 40,
        "height": 80,
    }

    _derivative, data = _sanitized(runtime, case_id)
    image = Image.open(io.BytesIO(data))
    assert image.size == (40, 80)  # rotated upright
    assert len(image.getexif()) == 0 and "exif" not in image.info and "icc_profile" not in image.info
    assert b"Ramesh" not in data and b"PhoneMaker" not in data
    # INV-6: only the sanitized derivative is left.
    assert len(list(runtime.blobs.case_dir(case_id).iterdir())) == 1


def test_decompression_bomb_is_rejected_without_decoding(client, runtime):
    tracemalloc.start()
    case_id, view, job = process(client, runtime, _bomb_png(), filename="scan.png", content_type="image/png")
    _current, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert job.error_code == "IMAGE_TOO_LARGE"
    assert view["stage"] == "REJECTED" and view["reason_code"] == "IMAGE_TOO_LARGE"
    assert peak < 50 * 1024 * 1024
    assert list(runtime.blobs.case_dir(case_id).iterdir()) == []


def test_truncated_photo_is_corrupt(client, runtime):
    data = jpeg_bytes(size=(200, 200))
    _case_id, view, _job = process(client, runtime, data[: len(data) // 2])
    assert view["reason_code"] == "CORRUPT_FILE"


def test_large_photo_is_scaled_to_2048_and_alpha_kept_as_png(client, runtime):
    buffer = io.BytesIO()
    Image.new("RGBA", (3000, 1000), (0, 0, 255, 128)).save(buffer, format="PNG")
    case_id, view, _job = process(client, runtime, buffer.getvalue(), filename="wound.png", content_type="image/png")
    assert view["summary"]["format"] == "png"
    assert (view["summary"]["width"], view["summary"]["height"]) == (2048, 683)


def test_heic_from_phones_is_converted(client, runtime):
    from pillow_heif import register_heif_opener

    register_heif_opener()
    buffer = io.BytesIO()
    Image.new("RGB", (64, 48), (10, 200, 10)).save(buffer, format="HEIF")
    _case_id, view, job = process(client, runtime, buffer.getvalue(), filename="IMG_1.HEIC", content_type="image/heic")
    assert job.status == "SUCCEEDED" and view["summary"]["format"] == "jpeg"


def test_webp_is_accepted(client, runtime):
    buffer = io.BytesIO()
    Image.new("RGB", (64, 48), (200, 10, 10)).save(buffer, format="WEBP")
    _case_id, view, _job = process(client, runtime, buffer.getvalue(), filename="x.webp", content_type="image/webp")
    assert view["stage"] == "READY"


@pytest.mark.parametrize("fmt", ["TIFF", "GIF", "BMP", "PPM", "ICO", "PDF"])
def test_decoders_outside_the_allowlist_are_never_reached(fmt):
    """Even if the signature gate were bypassed, Pillow only tries the four accepted decoders."""
    buffer = io.BytesIO()
    Image.new("RGB", (16, 16), (1, 2, 3)).save(buffer, format=fmt)
    with pytest.raises(ImageRejected) as rejected:
        sanitize_image(io.BytesIO(buffer.getvalue()), max_pixels=25_000_000, max_edge=2048)
    assert rejected.value.code == "CORRUPT_FILE"


def test_pixel_limit_is_checked_before_decoding():
    started = time.perf_counter()
    with pytest.raises(ImageRejected) as rejected:
        sanitize_image(io.BytesIO(_bomb_png(60_000, 60_000)), max_pixels=25_000_000, max_edge=2048)
    assert rejected.value.code == "IMAGE_TOO_LARGE"
    assert time.perf_counter() - started < 1
