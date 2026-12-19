"""Turning stored key images into pictures for the viewer (IMGX-06).

The stored derivative keeps real values (a 16-bit picture with ``value = stored * scale + offset``, Hounsfield units
for CT), so the window is chosen *when looking*, not when processing: switching from "brain" to "bone" re-renders the
same data instead of showing a picture that was already flattened to 8 bits.
"""

from __future__ import annotations

import io
import math

import numpy as np
from PIL import Image

# (centre, width) in Hounsfield units: PRD IMGX-05.
CT_PRESETS = {
    "brain": (40.0, 80.0),
    "subdural": (75.0, 215.0),
    "lung": (-600.0, 1500.0),
    "bone": (400.0, 1800.0),
    "soft": (50.0, 400.0),
}
GENERAL_PRESETS = ("auto", "full")
MAX_CENTRE = 1_000_000.0


class WindowError(ValueError):
    pass


def presets_for(modality: str, kind: str) -> list[str]:
    if kind == "rgb":
        return []
    if modality == "CT":
        return ["auto", *CT_PRESETS, "full"]
    return list(GENERAL_PRESETS)


def default_preset(modality: str, kind: str, body_part: str | None) -> str | None:
    if kind == "rgb":
        return None
    if modality == "CT":
        if body_part in {"HEAD", "BRAIN", "SKULL"}:
            return "brain"
        if body_part in {"CHEST", "LUNG", "THORAX"}:
            return "lung"
    return "auto"


def _window(values: np.ndarray, info: dict, preset: str) -> tuple[float, float]:
    if preset in CT_PRESETS:
        return CT_PRESETS[preset]
    if preset == "full":
        low, high = float(values.min()), float(values.max())
        return (low + high) / 2, max(high - low, 1.0)
    # "auto": the window the scanner recommended, else the middle 98 % of the values
    width = info.get("window_width")
    centre = info.get("window_center")
    if isinstance(width, int | float) and width > 0 and isinstance(centre, int | float):
        return float(centre), float(width)
    low, high = np.percentile(values, [1, 99])
    return (float(low) + float(high)) / 2, max(float(high) - float(low), 1.0)


def render(
    png: bytes,
    info: dict,
    *,
    preset: str | None = None,
    centre: float | None = None,
    width: float | None = None,
) -> bytes:
    """An 8-bit PNG of a stored key image. Colour pictures are returned as they are."""
    if info.get("kind") == "rgb":
        return png
    if centre is not None or width is not None:
        if centre is None or width is None or not (math.isfinite(centre) and math.isfinite(width)):
            raise WindowError("centre and width go together")
        if width <= 0 or width > 4 * MAX_CENTRE or abs(centre) > MAX_CENTRE:
            raise WindowError("window out of range")
        window = (centre, width)
        values = None
    else:
        preset = preset or default_preset(info.get("modality", ""), "gray", info.get("body_part")) or "auto"
        allowed = presets_for(info.get("modality", ""), "gray")
        if preset not in allowed:
            raise WindowError("unknown window")
        values = None
        window = None

    with Image.open(io.BytesIO(png)) as image:
        image.load()
        stored = np.array(image).astype(np.float32)
    values = stored * float(info.get("scale", 1.0)) + float(info.get("offset", 0.0))
    if window is None:
        window = _window(values, info, preset)
    low = window[0] - window[1] / 2
    shown = (np.clip((values - low) / window[1], 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)
    out = io.BytesIO()
    Image.fromarray(shown).save(out, format="PNG", optimize=False)
    return out.getvalue()
