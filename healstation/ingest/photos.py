"""What a photo shows and whether it is good enough (IMG-03, IMG-04).

Every photo is read once by OCR. A page of printed text (a lab report, a prescription) has dozens of confidently read
words; a wound, rash or eye has none worth the name. That text density is the "heuristic with OCR confidence" the PRD
asks for, and it decides the route: documents go to the lab parser, clinical photos stay attached for the clinician.
If OCR is not installed the kind is ``unknown`` and nothing is read: never a guess.

Quality advice is just that, advice: a worker may well need the photo as it is, so nothing is rejected for it.
"""

from __future__ import annotations

import io
from dataclasses import dataclass

import numpy as np
from PIL import Image

from healstation.ingest import ocr
from healstation.settings import Settings

DOCUMENT = "document"
CLINICAL = "clinical"
UNKNOWN = "unknown"

DOCUMENT_MIN_WORDS = 25
DOCUMENT_MIN_CONFIDENCE = 50.0  # mean word confidence, 0-100

BLUR_VARIANCE = 40.0  # variance of the Laplacian of the (reduced) greyscale picture; sharp photos are far above
DARK_MEAN = 45.0  # mean brightness, 0-255
BRIGHT_MEAN = 225.0
MIN_LONG_EDGE = 480  # pixels of the original
ANALYSIS_EDGE = 1024


def quality_issues(image: Image.Image, original_size: tuple[int, int]) -> list[str]:
    """Reasons the photo may be hard to use: ``blurry``, ``too_dark``, ``too_bright``, ``low_resolution``."""
    issues: list[str] = []
    grey = image.convert("L")
    grey.thumbnail((ANALYSIS_EDGE, ANALYSIS_EDGE), Image.Resampling.BOX)
    pixels = np.asarray(grey, dtype=np.float32)
    mean = float(pixels.mean())
    if mean < DARK_MEAN:
        issues.append("too_dark")
    elif mean > BRIGHT_MEAN:
        issues.append("too_bright")
    if min(pixels.shape) >= 3:
        laplacian = 4 * pixels[1:-1, 1:-1] - pixels[:-2, 1:-1] - pixels[2:, 1:-1] - pixels[1:-1, :-2] - pixels[1:-1, 2:]
        # A uniformly dark or bright picture is also flat; say one thing about it, not two.
        if float(laplacian.var()) < BLUR_VARIANCE and not issues:
            issues.append("blurry")
    if max(original_size) < MIN_LONG_EDGE:
        issues.append("low_resolution")
    return issues


@dataclass
class Reading:
    kind: str
    page: ocr.OcrPage | None = None  # the text and its confidence, kept only for documents


def read_photo(image: Image.Image, settings: Settings) -> Reading:
    """Classify the photo and, for a document, keep what was read from it."""
    if not ocr.available():
        return Reading(UNKNOWN)
    languages = ocr.usable_languages(settings.ocr_languages)
    if not languages:
        return Reading(UNKNOWN)
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, format="PNG")
    try:
        page = ocr.read_page(
            buffer.getvalue(), languages, timeout=settings.timeout_ocr_page_s, max_pixels=settings.max_image_pixels
        )
    except ocr.OcrFailed:
        return Reading(UNKNOWN)
    if page.words >= DOCUMENT_MIN_WORDS and page.confidence >= DOCUMENT_MIN_CONFIDENCE:
        return Reading(DOCUMENT, page)
    return Reading(CLINICAL)
