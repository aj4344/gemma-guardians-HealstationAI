"""Reads DICOM files in a child process with hard limits (IMGX-02, IMGX-03, IMGX-05).

The parent (``sandbox.py``) starts this file with ``python -I`` and streams DICOM files to stdin, each as an
8-byte big-endian length followed by the bytes, ended by a zero length. The file is deliberately self-contained
(standard library, numpy, Pillow and pydicom only), so a hostile scan can reach nothing but this process's memory:

  * CPU time and address space are capped before anything is read; no file may be created;
  * the only things that leave are numbers, short validated codes and rendered pixels: no text from the file is
    ever copied to the output, so a patient's name cannot ride along (IMGX-03). Free-text attributes (series
    description, protocol name, body part when not a known term) are not part of the output at all;
  * modes: ``survey`` (headers and a cheap intensity statistic per image) and ``render`` (decode the chosen images,
    apply the modality LUT and encode them as 16-bit PNG, or 8-bit RGB for colour images).

Exit status 0 means "answered" (the JSON says whether it succeeded); anything else means a limit stopped it.
"""

from __future__ import annotations

import os

# Set before numpy is imported: one thread, so the address-space limit is not eaten by per-thread arenas.
for _name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[_name] = "1"

import io  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
import re  # noqa: E402
import struct  # noqa: E402
import sys  # noqa: E402

MiB = 1024 * 1024
MAX_FRAMES = 2000
MAX_DECODED_BYTES = 256 * MiB
UID_RE = re.compile(r"^[0-9]+(\.[0-9]+)*$")

# (0008,0016) values this product treats as images, relative to 1.2.840.10008.5.1.4.1.1.
IMAGE_SOP_SUFFIXES = {
    "1", "1.1", "1.1.1", "1.2", "1.2.1", "1.3", "1.3.1", "2", "2.1", "3.1", "4", "4.1", "6.1", "7", "7.1", "7.2",
    "7.3", "7.4", "12.1", "12.1.1", "12.2", "12.2.1", "13.1.1", "13.1.2", "13.1.3", "13.1.4", "13.1.5", "20", "77.1.1",
    "77.1.1.1", "77.1.2", "77.1.2.1", "77.1.3", "77.1.4", "77.1.4.1", "77.1.5.1", "77.1.5.2", "128", "130",
}  # fmt: skip
SOP_PREFIX = "1.2.840.10008.5.1.4.1.1."
MODALITIES = {"CT", "MR", "CR", "DX", "MG", "US", "XA", "RF", "NM", "PT", "OT", "SC", "ES", "XC", "OP", "IO"}
# A body part is free text in the file. Only these defined terms are ever passed on.
BODY_PARTS = {
    "HEAD", "BRAIN", "SKULL", "NECK", "HEADNECK", "CSPINE", "TSPINE", "LSPINE", "SPINE", "CHEST", "LUNG", "HEART",
    "BREAST", "ABDOMEN", "PELVIS", "ABDOMENPELVIS", "CHESTABDPELVIS", "KIDNEY", "LIVER", "SHOULDER", "ARM", "ELBOW",
    "WRIST", "HAND", "HIP", "LEG", "KNEE", "ANKLE", "FOOT", "EXTREMITY", "EYE", "SINUS", "SKIN",
}  # fmt: skip
SUPPORTED_PHOTOMETRIC = {"MONOCHROME1", "MONOCHROME2", "RGB", "YBR_FULL", "YBR_FULL_422", "YBR_ICT", "YBR_RCT"}


class Reject(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _limit(cpu_seconds: int, memory_mb: int) -> None:
    try:
        import resource
    except ImportError:  # Windows: only the parent's wall-clock timeout applies
        return
    resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds + 2))
    resource.setrlimit(resource.RLIMIT_AS, (memory_mb * MiB, memory_mb * MiB))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))  # no file may be written
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def _say(payload: dict, extra: bytes = b"") -> None:
    out = sys.stdout.buffer
    out.write(json.dumps(payload, ensure_ascii=True).encode() + b"\n" + extra)
    out.flush()


def _fail(code: str) -> int:
    _say({"ok": False, "code": code})
    return 0


# ── input ────────────────────────────────────────────────────────────────────────────────────────────


def _read_exact(stream, size: int) -> bytes | None:
    chunks, left = [], size
    while left:
        chunk = stream.read(min(left, MiB))
        if not chunk:
            return None
        chunks.append(chunk)
        left -= len(chunk)
    return b"".join(chunks)


def frames(stream, max_file_bytes: int, max_files: int):
    """Yield (index, bytes) for each file on stdin. A truncated stream is an error (the parent gave up)."""
    index = 0
    while True:
        head = _read_exact(stream, 8)
        if head is None:
            raise SystemExit(2)
        (size,) = struct.unpack(">Q", head)
        if size == 0:
            return
        if size > max_file_bytes or index >= max_files:
            raise Reject("ZIP_BOMB" if index >= max_files else "FILE_TOO_LARGE")
        data = _read_exact(stream, size)
        if data is None:
            raise SystemExit(2)
        yield index, data
        index += 1


# ── safe conversions: nothing from the file is passed on unless it passes one of these ────────────────


def _number(value, low: float, high: float):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and low <= number <= high else None


def _numbers(value, count: int, low: float, high: float):
    try:
        items = [float(v) for v in value]
    except (TypeError, ValueError):
        return None
    if len(items) != count or not all(math.isfinite(v) and low <= v <= high for v in items):
        return None
    return items


def _first(value):
    if isinstance(value, (list, tuple)) or (hasattr(value, "__iter__") and not isinstance(value, (str, bytes))):
        for item in value:
            return item
        return None
    return value


def _uid(value) -> str | None:
    text = str(value or "")
    return text if 0 < len(text) <= 64 and UID_RE.match(text) else None


def _modality(ds) -> str:
    value = str(ds.get("Modality", "") or "").strip().upper()
    return value if value in MODALITIES else "OT"


def _body_part(ds) -> str | None:
    value = re.sub(r"[^A-Z]", "", str(ds.get("BodyPartExamined", "") or "").upper())
    return value if value in BODY_PARTS else None


def _seconds(value) -> float | None:
    """(0008,0032) style time of day "HHMMSS.ffffff" as seconds since midnight."""
    match = re.match(r"^(\d{2})(\d{2})?(\d{2})?(\.\d+)?$", str(value or "").strip())
    if not match:
        return None
    hours, minutes, seconds = int(match[1]), int(match[2] or 0), int(match[3] or 0)
    if hours > 23 or minutes > 59 or seconds > 60:
        return None
    return hours * 3600 + minutes * 60 + seconds + float(match[4] or 0)


def _yes_no(value) -> str | None:
    text = str(value or "").strip().upper()
    return text if text in ("YES", "NO") else None


def _is_image_sop(uid: str) -> bool:
    return uid.startswith(SOP_PREFIX) and uid[len(SOP_PREFIX) :] in IMAGE_SOP_SUFFIXES


def _position(ds, fallback: float) -> float:
    """Where along the scan axis this image lies, for ordering a series."""
    orientation = _numbers(ds.get("ImageOrientationPatient") or [], 6, -1.01, 1.01)
    point = _numbers(ds.get("ImagePositionPatient") or [], 3, -1e5, 1e5)
    if orientation and point:
        row, col = orientation[:3], orientation[3:]
        normal = (
            row[1] * col[2] - row[2] * col[1],
            row[2] * col[0] - row[0] * col[2],
            row[0] * col[1] - row[1] * col[0],
        )
        return sum(p * n for p, n in zip(point, normal, strict=True))
    instance = _number(ds.get("InstanceNumber"), -1e9, 1e9)
    return instance if instance is not None else fallback


# ── decoding ─────────────────────────────────────────────────────────────────────────────────────────


def _open(data: bytes, args: dict):
    import pydicom

    try:
        ds = pydicom.dcmread(io.BytesIO(data))  # without force: the DICM preamble is required
    except Exception:
        raise Reject("CORRUPT_FILE") from None
    return ds


def _geometry(ds, args: dict) -> tuple[int, int, int, int]:
    """(rows, columns, frames, samples per pixel), after the limits that must hold before any decoding."""
    try:
        rows, cols = int(ds.Rows), int(ds.Columns)
        count = int(ds.get("NumberOfFrames", 1) or 1)
        samples = int(ds.get("SamplesPerPixel", 1) or 1)
        bits = int(ds.BitsAllocated)
    except (AttributeError, TypeError, ValueError):
        raise Reject("CORRUPT_FILE") from None
    if rows <= 0 or cols <= 0 or count <= 0 or samples not in (1, 3) or bits not in (8, 16, 32):
        raise Reject("CORRUPT_FILE")
    if rows * cols > int(args["max_slice_pixels"]):
        raise Reject("IMAGE_TOO_LARGE")
    if count > MAX_FRAMES or rows * cols * count * samples * (bits // 8) > MAX_DECODED_BYTES:
        raise Reject("IMAGE_TOO_LARGE")
    return rows, cols, count, samples


def _pixels(ds, args: dict):
    """All frames as an array (frames, rows, cols[, 3]), or Reject."""
    import numpy as np

    if str(ds.get("PhotometricInterpretation", "")) not in SUPPORTED_PHOTOMETRIC or "PixelData" not in ds:
        raise Reject("DICOM_UNSUPPORTED_SOP")
    rows, cols, count, samples = _geometry(ds, args)
    try:
        array = ds.pixel_array
    except MemoryError:
        raise Reject("IMAGE_TOO_LARGE") from None
    except Exception:
        # A compressed file that cannot be decoded here is "unsupported"; anything else is simply damaged.
        compressed = bool(getattr(ds.file_meta.get("TransferSyntaxUID", None), "is_compressed", False))
        raise Reject("DICOM_UNSUPPORTED_SYNTAX" if compressed else "CORRUPT_FILE") from None
    array = np.asarray(array)
    expected = (count, rows, cols) if samples == 1 else (count, rows, cols, 3)
    if count == 1:
        array = array[None]
    if array.shape != expected:
        raise Reject("CORRUPT_FILE")
    return array


def _values(ds, frame):
    """The frame as real-world numbers: modality LUT applied, MONOCHROME1 turned so that larger is brighter."""
    import numpy as np

    values = frame.astype(np.float32)
    slope = _number(ds.get("RescaleSlope", 1), -1e6, 1e6) or 1.0
    intercept = _number(ds.get("RescaleIntercept", 0), -1e9, 1e9) or 0.0
    values = values * np.float32(slope) + np.float32(intercept)
    if str(ds.get("PhotometricInterpretation", "")) == "MONOCHROME1":
        values = np.float32(values.max() + values.min()) - values
    return values


def _to_rgb(ds, frame):
    import numpy as np

    photometric = str(ds.get("PhotometricInterpretation", ""))
    if photometric.startswith("YBR") and photometric not in ("YBR_ICT", "YBR_RCT"):
        from pydicom.pixels import convert_color_space

        frame = convert_color_space(frame, photometric, "RGB")
    if frame.dtype != np.uint8:
        bits = int(ds.get("BitsStored", 16) or 16)
        frame = (frame.astype(np.uint32) >> max(0, bits - 8)).clip(0, 255).astype(np.uint8)
    return frame


def _variance(values) -> float:
    import numpy as np

    step_r, step_c = max(1, values.shape[0] // 128), max(1, values.shape[1] // 128)
    sample = values[::step_r, ::step_c]
    return float(np.var(sample)) if sample.size else 0.0


# ── modes ────────────────────────────────────────────────────────────────────────────────────────────


def survey(args: dict) -> int:
    files = []
    for index, data in frames(sys.stdin.buffer, int(args["max_file_bytes"]), int(args["max_files"])):
        entry: dict = {"i": index, "kind": "bad"}
        try:
            ds = _open(data, args)
            sop = str(ds.file_meta.get("MediaStorageSOPClassUID", "") or ds.get("SOPClassUID", "") or "")
            if not _is_image_sop(sop) or "PixelData" not in ds:
                entry["kind"] = "not_image"
                files.append(entry)
                continue
            rows, cols, count, samples = _geometry(ds, args)
            array = _pixels(ds, args)
            if samples == 1:
                variance = [_variance(_values(ds, array[f])) for f in range(count)]
            else:
                variance = [_variance(array[f].mean(axis=-1)) for f in range(count)]
            entry = {
                "i": index,
                "kind": "image",
                "series_uid": _uid(ds.get("SeriesInstanceUID")) or "",
                "modality": _modality(ds),
                "instance": _number(ds.get("InstanceNumber"), -1e9, 1e9),
                "pos": _position(ds, float(index)),
                "rows": rows,
                "cols": cols,
                "frames": count,
                "samples": samples,
                "variance": variance,
                "burned_in": _yes_no(ds.get("BurnedInAnnotation")),
                "sop": sop,
            }
        except Reject as rejected:
            entry = {"i": index, "kind": "bad", "code": rejected.code}
        except Exception:
            entry = {"i": index, "kind": "bad", "code": "CORRUPT_FILE"}
        files.append(entry)
    _say({"ok": True, "files": files})
    return 0


def _encode_gray(values, max_edge: int):
    """(png bytes, width, height, scale, offset) with value = pixel * scale + offset."""
    import numpy as np
    from PIL import Image

    rows, cols = values.shape
    if max(rows, cols) > max_edge:
        ratio = max_edge / max(rows, cols)
        size = (max(1, round(cols * ratio)), max(1, round(rows * ratio)))
        values = np.asarray(Image.fromarray(values).resize(size, Image.Resampling.BOX), dtype=np.float32)
    low, high = float(values.min()), float(values.max())
    whole = bool(np.all(values == np.round(values)))
    if whole and high - low <= 65535:
        scale, offset = 1.0, low
    else:
        scale, offset = max((high - low) / 65535.0, 1e-9), low
    pixels = np.clip(np.round((values - np.float32(offset)) / np.float32(scale)), 0, 65535).astype(np.uint16)
    buffer = io.BytesIO()
    Image.fromarray(pixels).save(buffer, format="PNG")
    return buffer.getvalue(), pixels.shape[1], pixels.shape[0], scale, offset


def _encode_rgb(frame, max_edge: int):
    from PIL import Image

    image = Image.fromarray(frame)
    if max(image.size) > max_edge:
        image.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue(), image.width, image.height


def _meta(ds, rows: int, cols: int) -> dict:
    """The technical attributes a reader needs, each passed through a validator. No identifying field is here."""
    window_center = _number(_first(ds.get("WindowCenter")), -1e7, 1e7)
    window_width = _number(_first(ds.get("WindowWidth")), 0, 1e7)
    syntax = ds.file_meta.get("TransferSyntaxUID", None)
    return {
        "modality": _modality(ds),
        "body_part": _body_part(ds),
        "sop_class": _uid(ds.file_meta.get("MediaStorageSOPClassUID", "") or ds.get("SOPClassUID", "")),
        "transfer_syntax": _uid(syntax),
        "study_uid": _uid(ds.get("StudyInstanceUID")),
        "series_uid": _uid(ds.get("SeriesInstanceUID")),
        "instance_uid": _uid(ds.get("SOPInstanceUID")),
        "frame_of_reference_uid": _uid(ds.get("FrameOfReferenceUID")),
        "instance_number": _number(ds.get("InstanceNumber"), -1e9, 1e9),
        "slice_thickness": _number(ds.get("SliceThickness"), 0.001, 1000),
        "spacing_between_slices": _number(ds.get("SpacingBetweenSlices"), 0.001, 1000),
        "pixel_spacing": _numbers(ds.get("PixelSpacing") or [], 2, 0.001, 1000),
        "orientation": _numbers(ds.get("ImageOrientationPatient") or [], 6, -1.01, 1.01),
        "position": _numbers(ds.get("ImagePositionPatient") or [], 3, -1e5, 1e5),
        "window_center": window_center,
        "window_width": window_width,
        "acquisition_s": _seconds(ds.get("AcquisitionTime")),
        "burned_in": _yes_no(ds.get("BurnedInAnnotation")),
        "rows": rows,
        "cols": cols,
        "photometric": str(ds.get("PhotometricInterpretation", "")),  # checked against SUPPORTED_PHOTOMETRIC
    }


def render(args: dict) -> int:
    selected: dict[int, list[int]] = {}
    for item in args["select"]:
        selected.setdefault(int(item["file"]), []).append(int(item["frame"]))
    max_edge = int(args["max_edge"])
    out, payload = [], []
    for index, data in frames(sys.stdin.buffer, int(args["max_file_bytes"]), int(args["max_files"])):
        wanted = selected.get(index)
        if wanted is None:
            continue
        ds = _open(data, args)
        rows, cols, _count, samples = _geometry(ds, args)
        array = _pixels(ds, args)
        meta = _meta(ds, rows, cols)
        for frame_number in wanted:
            if not 0 <= frame_number < array.shape[0]:
                raise Reject("CORRUPT_FILE")
            frame = array[frame_number]
            if samples == 1:
                values = _values(ds, frame)
                if meta["photometric"] == "MONOCHROME1" and meta["window_center"] is not None:
                    meta["window_center"] = float(values.max() + values.min()) - meta["window_center"]
                png, width, height, scale, offset = _encode_gray(values, max_edge)
                record = {"kind": "gray", "scale": scale, "offset": offset}
            else:
                png, width, height = _encode_rgb(_to_rgb(ds, frame), max_edge)
                record = {"kind": "rgb", "scale": 1.0, "offset": 0.0}
            out.append({**record, "file": index, "frame": frame_number, "width": width, "height": height,
                        "bytes": len(png), "meta": meta})  # fmt: skip
            payload.append(png)
            del frame
        del array
    _say({"ok": True, "slices": out}, b"".join(payload))
    return 0


def main(argv: list[str]) -> int:
    mode, args = argv[1], json.loads(argv[2])
    _limit(int(args["cpu_seconds"]), int(args["memory_mb"]))
    try:
        if mode == "survey":
            return survey(args)
        if mode == "render":
            return render(args)
        return _fail("CORRUPT_FILE")
    except Reject as rejected:
        return _fail(rejected.code)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
