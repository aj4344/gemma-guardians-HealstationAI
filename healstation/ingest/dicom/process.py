"""From an uploaded DICOM study to de-identified key images (IMGX-01..05, orchestration).

Order of work, and why:

1. *Survey* in the sandbox: which images exist, grouped by series, with a cheap intensity statistic.
2. *Choose* at most ``max_key_slices`` key images per series, so a 300-slice CT costs sixteen renders, not three hundred.
3. *Render* only those, in the sandbox, as 16-bit grey (real stored values, so windowing can be chosen later) or RGB.
4. In this process, from validated numbers only: clean burned-in text, build the de-identified DICOM, and write the
   PNG derivative the viewer reads. This process never parses the original file.

Nothing here keeps a date. Acquisition time is kept only *relative to the first image of the study* (PRD D13).
"""

from __future__ import annotations

import io
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
from PIL import Image

from healstation.ingest import ocr
from healstation.ingest.dicom import deid, phi, series
from healstation.settings import Settings


@dataclass
class KeyImage:
    index: int  # position in the series
    png: bytes  # 16-bit grey or 8-bit RGB, de-identified pixels
    dicom: bytes  # de-identified single-frame DICOM
    info: dict  # numbers and flags only


@dataclass
class ProcessedSeries:
    index: int
    modality: str
    body_part: str | None
    total_images: int
    images: list[KeyImage] = field(default_factory=list)


@dataclass
class Processed:
    series: list[ProcessedSeries]
    total_files: int
    skipped_non_image: int
    skipped_unreadable: int
    series_dropped: int
    masked_images: int
    flagged_images: int

    def summary(self) -> dict:
        return {
            "type": "scan",
            "series": [
                {
                    "index": s.index,
                    "modality": s.modality,
                    "body_part": s.body_part,
                    "images_in_series": s.total_images,
                    "key_images": len(s.images),
                }
                for s in self.series
            ],
            "files_read": self.total_files,
            "skipped_non_image": self.skipped_non_image,
            "skipped_unreadable": self.skipped_unreadable,
            "series_not_shown": self.series_dropped,
            "images_cleaned": self.masked_images,
            "images_flagged": self.flagged_images,
        }


def _pixels(rendered: series.Rendered) -> np.ndarray:
    try:
        with Image.open(io.BytesIO(rendered.png)) as image:
            image.load()
            array = np.array(image)
    except Exception:  # a child that produced something unreadable is treated like any other corrupt scan
        raise series.DicomRejected("CORRUPT_FILE") from None
    if rendered.kind == "gray":
        if array.ndim != 2:
            raise series.DicomRejected("CORRUPT_FILE")
        return array.astype(np.uint16, copy=False)
    if array.ndim != 3 or array.shape[2] != 3:
        raise series.DicomRejected("CORRUPT_FILE")
    return array.astype(np.uint8, copy=False)


def _png(pixels: np.ndarray, kind: str) -> bytes:
    image = Image.fromarray(pixels)  # uint16 -> 16-bit grey, uint8 x3 -> RGB; the dtype decides
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=False)
    return buffer.getvalue()


def process(
    upload: series.Upload,
    settings: Settings,
    secret: bytes,
    *,
    timeout: Callable[[], float],
    progress: Callable[[float], None] = lambda fraction: None,
    check: Callable[[], None] = lambda: None,
) -> Processed:
    """``timeout()`` is the time still available to the whole job; each sandbox run gets what is left of it."""
    upload.prepare()
    survey = series.run_survey(upload, settings, timeout=timeout())
    languages = ocr.usable_languages(settings.ocr_languages) if ocr.available() else ""
    ocr_budget = max(5.0, settings.timeout_ocr_page_s)

    acquisition = [s for s in survey.series]
    out: list[ProcessedSeries] = []
    masked_images = flagged_images = 0
    for number, group in enumerate(acquisition):
        check()
        progress(number / max(1, len(acquisition)))
        chosen = series.pick_key_images(group.images, settings.max_key_slices)
        rendered = series.run_render(upload, chosen, settings, timeout=timeout())
        converted = []
        for item in rendered:
            check()
            meta = deid.clean_meta(item.meta)
            converted.append((item, meta, _pixels(item)))

        times = [m["acquisition_s"] for _, m, _ in converted if m["acquisition_s"] is not None]
        first = min(times) if times else None
        body = next((m["body_part"] for _, m, _ in converted if m["body_part"]), None)
        modality = converted[0][1]["modality"] if converted else group.modality
        done = ProcessedSeries(number, modality, body, group.count)
        for index, (item, meta, pixels) in enumerate(converted):
            outcome = phi.Outcome(pixels, checked=False, masked=False, unmasked=False)
            if phi.is_suspect(meta):
                outcome = phi.clean_pixels(
                    pixels, item.kind, languages, timeout=ocr_budget, declared=meta["burned_in"] == "YES"
                )
            if outcome.masked:
                masked_images += 1
            if outcome.unmasked:
                flagged_images += 1
            uids = {
                "instance": deid.new_uid(secret, f"instance:{item.image.frame}", meta["instance_uid"]),
                "series": deid.new_uid(secret, "series", meta["series_uid"] or group.uid),
                "study": deid.new_uid(secret, "study", meta["study_uid"]),
                "frame_of_reference": deid.new_uid(secret, "for", meta["frame_of_reference_uid"])
                if meta["frame_of_reference_uid"]
                else "",
            }
            dicom = deid.build(
                meta,
                outcome.pixels,
                kind=item.kind,
                scale=item.scale,
                offset=item.offset,
                uids=uids,
                instance_number=index + 1,
                pixels_masked=outcome.masked,
                burned_in_remaining=outcome.unmasked,
            )
            done.images.append(
                KeyImage(
                    index=index,
                    png=_png(outcome.pixels, item.kind) if outcome.masked else item.png,
                    dicom=dicom,
                    info={
                        "kind": item.kind,
                        "scale": item.scale,
                        "offset": item.offset,
                        "width": item.width,
                        "height": item.height,
                        "modality": meta["modality"],
                        "body_part": meta["body_part"],
                        "slice_thickness": meta["slice_thickness"],
                        "pixel_spacing": meta["pixel_spacing"],
                        "window_center": meta["window_center"],
                        "window_width": meta["window_width"],
                        "position": item.image.position,
                        "relative_s": None
                        if meta["acquisition_s"] is None or first is None
                        else round(meta["acquisition_s"] - first, 1),
                        "ocr_checked": outcome.checked,
                        "text_removed": outcome.masked,
                        "may_contain_identifying_text": outcome.unmasked,
                    },
                )
            )
        out.append(done)
    progress(1.0)
    return Processed(
        out,
        survey.total_files,
        survey.skipped_non_image,
        survey.skipped_unreadable,
        survey.series_dropped,
        masked_images,
        flagged_images,
    )
