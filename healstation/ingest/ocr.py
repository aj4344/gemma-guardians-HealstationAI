"""Offline OCR with Tesseract (PDF-02, SPIKE-03).

Pages are read as 200 DPI greyscale after contrast stretching and Otsu binarisation, the combination that kept
every number of the spike's degraded reports. Line structure is preserved because lab rows are parsed line by line.
"""

from __future__ import annotations

import io
import os
import shutil
import statistics
import subprocess
from dataclasses import dataclass

from PIL import Image, ImageOps

WORD_MARGIN = 40  # pixels of margin added around a picture read for word boxes
LOW_CONFIDENCE = 60.0  # mean word confidence (0-100) below which a page is flagged


class OcrFailed(Exception):
    pass


@dataclass
class OcrPage:
    text: str
    confidence: float  # mean word confidence, 0-100
    words: int


def _binary() -> str | None:
    return shutil.which("tesseract")


def available() -> bool:
    return _binary() is not None


def installed_languages() -> set[str]:
    binary = _binary()
    if binary is None:
        return set()
    try:
        out = subprocess.run([binary, "--list-langs"], capture_output=True, text=True, timeout=15).stdout  # noqa: S603
    except (OSError, subprocess.SubprocessError):
        return set()
    return {line.strip() for line in out.splitlines()[1:] if line.strip()}


def usable_languages(requested: str) -> str:
    """The requested languages that are installed, so a missing Marathi pack degrades instead of failing."""
    wanted = [lang for lang in requested.split("+") if lang]
    have = installed_languages()
    kept = [lang for lang in wanted if lang in have] or (["eng"] if "eng" in have else [])
    return "+".join(kept)


def binarise(image: Image.Image) -> Image.Image:
    image = ImageOps.autocontrast(image.convert("L"))
    histogram = image.histogram()
    total = sum(histogram)
    sum_all = sum(i * count for i, count in enumerate(histogram))
    weight_bg = sum_bg = 0
    best, threshold = 0.0, 128
    for i, count in enumerate(histogram):
        weight_bg += count
        if not weight_bg or weight_bg == total:
            continue
        sum_bg += i * count
        mean_bg = sum_bg / weight_bg
        mean_fg = (sum_all - sum_bg) / (total - weight_bg)
        between = weight_bg * (total - weight_bg) * (mean_bg - mean_fg) ** 2
        if between > best:
            best, threshold = between, i
    return image.point(lambda p: 255 if p > threshold else 0)


def read_page(png: bytes, languages: str, *, timeout: float, max_pixels: int) -> OcrPage:
    """OCR one rendered page (PNG bytes from our own renderer)."""
    binary = _binary()
    if binary is None:
        raise OcrFailed("tesseract is not installed")
    Image.MAX_IMAGE_PIXELS = max_pixels
    try:
        with Image.open(io.BytesIO(png), formats=["PNG"]) as opened:
            prepared = binarise(opened)
    except Exception as error:  # a bad render is an OCR failure, not a crash
        raise OcrFailed(type(error).__name__) from None
    buffer = io.BytesIO()
    prepared.save(buffer, format="PNG")
    env = {**os.environ, "OMP_THREAD_LIMIT": "1"}  # one core per page: two OCR jobs must not starve the rest
    try:
        result = subprocess.run(  # noqa: S603 - fixed argument list, no shell; the page image goes in on stdin
            [binary, "stdin", "stdout", "-l", languages, "--psm", "6", "tsv"],
            input=buffer.getvalue(),
            capture_output=True,
            timeout=timeout,
            env=env,
            check=True,
        )
    except subprocess.TimeoutExpired:
        raise OcrFailed("timeout") from None
    except (OSError, subprocess.CalledProcessError):
        raise OcrFailed("tesseract failed") from None

    lines: dict[tuple[str, str, str], list[str]] = {}
    confidences: list[float] = []
    for row in result.stdout.decode("utf-8", "replace").splitlines()[1:]:
        parts = row.split("\t")
        if len(parts) != 12 or not parts[11].strip():
            continue
        try:
            confidence = float(parts[10])
        except ValueError:
            continue
        if confidence < 0:
            continue
        lines.setdefault((parts[2], parts[3], parts[4]), []).append(parts[11])
        confidences.append(confidence)
    text = "\n".join(" ".join(words) for words in lines.values())
    return OcrPage(text, statistics.mean(confidences) if confidences else 0.0, len(confidences))


@dataclass
class Word:
    text: str
    confidence: float
    left: int
    top: int
    width: int
    height: int


def _tsv_words(binary: str, picture: Image.Image, languages: str, timeout: float) -> list[Word]:
    buffer = io.BytesIO()
    picture.save(buffer, format="PNG")
    env = {**os.environ, "OMP_THREAD_LIMIT": "1"}
    try:
        result = subprocess.run(  # noqa: S603 - fixed argument list, no shell; the image goes in on stdin
            [binary, "stdin", "stdout", "-l", languages, "--psm", "11", "tsv"],
            input=buffer.getvalue(),
            capture_output=True,
            timeout=timeout,
            env=env,
            check=True,
        )
    except subprocess.TimeoutExpired:
        raise OcrFailed("timeout") from None
    except (OSError, subprocess.CalledProcessError):
        raise OcrFailed("tesseract failed") from None
    words: list[Word] = []
    for row in result.stdout.decode("utf-8", "replace").splitlines()[1:]:
        parts = row.split("\t")
        if len(parts) != 12 or not parts[11].strip():
            continue
        try:
            confidence = float(parts[10])
            box = [int(parts[i]) for i in (6, 7, 8, 9)]
        except ValueError:
            continue
        if confidence >= 0:
            words.append(
                Word(parts[11].strip(), confidence, box[0] - WORD_MARGIN, box[1] - WORD_MARGIN, box[2], box[3])
            )
    return words


def read_words(image: Image.Image, languages: str, *, timeout: float) -> list[Word]:
    """Words with their boxes, for finding text drawn into a picture (burned-in annotations, IMGX-04).

    Uses sparse-text mode: annotations sit anywhere in the frame, not in lines of a page. That mode finds nothing in
    text that touches the edge of the picture, and machines print annotations at the edges, so the picture is read
    with a margin. The margin must look like what the text is printed on (a dark band needs a dark margin), which is
    not known in advance, so it is read once with a black and once with a white margin; a word seen in both counts once.
    """
    binary = _binary()
    if binary is None:
        raise OcrFailed("tesseract is not installed")
    grey = ImageOps.autocontrast(image.convert("L"))
    found: list[Word] = []
    for fill in (0, 255):
        for word in _tsv_words(binary, ImageOps.expand(grey, border=WORD_MARGIN, fill=fill), languages, timeout):
            if not any(_same_word(word, other) for other in found):
                found.append(word)
    return found


def _same_word(a: Word, b: Word) -> bool:
    """Two readings of one printed word: boxes that overlap by at least half of the smaller one."""
    width = min(a.left + a.width, b.left + b.width) - max(a.left, b.left)
    height = min(a.top + a.height, b.top + b.height) - max(a.top, b.top)
    return width > 0 and height > 0 and width * height >= 0.5 * min(a.width * a.height, b.width * b.height)
