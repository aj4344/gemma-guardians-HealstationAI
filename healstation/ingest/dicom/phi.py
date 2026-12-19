"""Text burned into scan pixels (IMGX-04, INV-7).

Ultrasound and secondary-capture images, and radiographs whose header does not say otherwise, often carry the
patient's name or ID drawn into the picture itself. No header scrub removes that. For such images the picture is read
with OCR; every confident word of three or more letters or digits is blanked, and the result is read again. If text is
still found, or OCR is not available to check, the image is *kept but flagged*: it is shown only to the clinician, stays
out of any automatic analysis and out of exports (``BURNED_IN_PHI_UNMASKED`` is the reason shown).

Short marks such as the laterality letters "L" and "R" are deliberately left alone: they matter clinically.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np
from PIL import Image

from healstation.ingest import ocr

MIN_CONFIDENCE = 50.0
MIN_CHARS = 3
PAD = 4
SUSPECT_MODALITIES = {"US", "SC", "OT"}
RADIOGRAPH_MODALITIES = {"CR", "DX", "MG"}
SC_SOP_PREFIX = "1.2.840.10008.5.1.4.1.1.7"
ALNUM = re.compile(r"[^\W_]", re.UNICODE)


@dataclass
class Outcome:
    pixels: np.ndarray
    checked: bool  # OCR ran on this image
    masked: bool  # something was blanked
    unmasked: bool  # text may remain, or it could not be checked


def is_suspect(meta: dict) -> bool:
    if meta.get("burned_in") == "YES":
        return True
    if meta.get("modality") in SUSPECT_MODALITIES or str(meta.get("sop_class") or "").startswith(SC_SOP_PREFIX):
        return True
    return meta.get("modality") in RADIOGRAPH_MODALITIES and meta.get("burned_in") != "NO"


def _preview(pixels: np.ndarray, kind: str) -> Image.Image:
    """An 8-bit picture for the OCR engine: auto-windowed greyscale, enlarged so small overlay text is legible."""
    if kind == "rgb":
        image = Image.fromarray(pixels).convert("L")
    else:
        low, high = np.percentile(pixels, [1, 99])
        span = max(float(high - low), 1.0)
        image = Image.fromarray((np.clip((pixels.astype(np.float32) - low) / span, 0, 1) * 255).astype(np.uint8))
    longest = max(image.size)
    factor = 2 if longest <= 1024 else 1
    return (
        image.resize((image.width * factor, image.height * factor), Image.Resampling.LANCZOS) if factor > 1 else image
    )


def _text_words(words: list[ocr.Word]) -> list[ocr.Word]:
    return [w for w in words if w.confidence >= MIN_CONFIDENCE and len(ALNUM.findall(w.text)) >= MIN_CHARS]


def clean_pixels(pixels: np.ndarray, kind: str, languages: str, *, timeout: float, declared: bool = False) -> Outcome:
    """Blank confidently-read text, then read again to confirm. ``declared``: the header says text is burned in, so
    finding none is unexplained and the image is flagged rather than passed."""
    if not ocr.available() or not languages:
        return Outcome(pixels, checked=False, masked=False, unmasked=True)
    try:
        preview = _preview(pixels, kind)
        factor = preview.width / pixels.shape[1]
        found = _text_words(ocr.read_words(preview, languages, timeout=timeout))
    except ocr.OcrFailed:
        return Outcome(pixels, checked=False, masked=False, unmasked=True)
    if not found:
        return Outcome(pixels, checked=True, masked=False, unmasked=declared)

    masked = pixels.copy()
    fill = 0 if kind == "rgb" else int(masked.min())
    for word in found:
        x0 = max(0, int(word.left / factor) - PAD)
        y0 = max(0, int(word.top / factor) - PAD)
        x1 = min(masked.shape[1], int((word.left + word.width) / factor) + PAD + 1)
        y1 = min(masked.shape[0], int((word.top + word.height) / factor) + PAD + 1)
        masked[y0:y1, x0:x1] = fill
    try:
        remaining = _text_words(ocr.read_words(_preview(masked, kind), languages, timeout=timeout))
    except ocr.OcrFailed:
        return Outcome(masked, checked=True, masked=True, unmasked=True)
    return Outcome(masked, checked=True, masked=True, unmasked=bool(remaining))
