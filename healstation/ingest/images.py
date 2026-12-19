"""Photo sanitisation (IMG-01, IMG-02).

Every photo is decoded under a pixel limit, rotated upright from its EXIF
orientation, and re-encoded without any metadata (EXIF and GPS, XMP, ICC,
text chunks). Only the re-encoded copy is kept; the original is deleted.
"""

from __future__ import annotations

import io
import logging
import warnings
from dataclasses import dataclass
from typing import BinaryIO

from PIL import Image, ImageCms, ImageOps, UnidentifiedImageError

logger = logging.getLogger("healstation.ingest")

# Only the decoders for the formats we accept are ever tried. Pillow chooses a decoder
# from the file's content, so without this list a crafted file could reach the TIFF,
# GIF, BMP, EPS, FPX... parsers, which have had memory-safety bugs of their own.
ALLOWED_FORMATS = ("JPEG", "PNG", "WEBP", "HEIF")

_HEIF_REGISTERED = False


def _register_heif() -> None:
    global _HEIF_REGISTERED
    if not _HEIF_REGISTERED:
        from pillow_heif import register_heif_opener

        register_heif_opener()
        _HEIF_REGISTERED = True


class ImageRejected(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass
class SanitizedImage:
    data: bytes
    format: str  # "jpeg" | "png"
    width: int
    height: int
    original_width: int
    original_height: int


def _open(source: BinaryIO, max_pixels: int) -> Image.Image:
    source.seek(0)
    image = Image.open(source, formats=ALLOWED_FORMATS)
    width, height = image.size
    # Checked from the header, before a single pixel is decoded.
    if width <= 0 or height <= 0 or width * height > max_pixels:
        raise ImageRejected("IMAGE_TOO_LARGE")
    return image


def _to_srgb(image: Image.Image) -> Image.Image:
    profile = image.info.get("icc_profile")
    if not profile or image.mode not in ("RGB", "RGBA"):
        return image
    try:
        source = ImageCms.ImageCmsProfile(io.BytesIO(profile))
        target = ImageCms.createProfile("sRGB")
        return ImageCms.profileToProfile(image, source, target, outputMode=image.mode)
    except (ImageCms.PyCMSError, OSError):
        return image  # an unusable embedded profile is dropped, colours unchanged


def sanitize_image(source: BinaryIO, *, max_pixels: int, max_edge: int) -> SanitizedImage:
    _register_heif()
    Image.MAX_IMAGE_PIXELS = max_pixels  # Pillow's own bomb guard as a second line
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            _open(source, max_pixels).verify()  # structural check; the image is unusable afterwards
            image = _open(source, max_pixels)
            original_width, original_height = image.size
            if getattr(image, "is_animated", False):
                image.seek(0)
            image.load()
            image = ImageOps.exif_transpose(image)
    except ImageRejected:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise ImageRejected("IMAGE_TOO_LARGE") from None
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, EOFError) as error:
        logger.info("Image decode failed", extra={"hs": {"error_type": type(error).__name__}})
        raise ImageRejected("CORRUPT_FILE") from None

    has_alpha = image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info)
    image = image.convert("RGBA" if has_alpha else "RGB")
    image = _to_srgb(image)
    if max(image.size) > max_edge:
        image.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)

    # A fresh image carries no info dict: nothing from the original can leak into the output.
    clean = Image.new(image.mode, image.size)
    clean.paste(image)
    out = io.BytesIO()
    if has_alpha:
        clean.save(out, format="PNG", optimize=True)
        fmt = "png"
    else:
        clean.save(out, format="JPEG", quality=88, optimize=True)
        fmt = "jpeg"
    return SanitizedImage(
        data=out.getvalue(),
        format=fmt,
        width=clean.width,
        height=clean.height,
        original_width=original_width,
        original_height=original_height,
    )
