"""Viewing and exporting de-identified scans (IMGX-06, IMGX-07).

Only de-identified derivatives exist by the time anything here can run (INV-7). Pictures flagged as possibly carrying
identifying text (``may_contain_identifying_text``) can be looked at by the clinician but are left out of exports.
"""

from __future__ import annotations

import io
import logging
import re
import zipfile

from fastapi import APIRouter, Depends, Query, Response

from healstation.api.errors import ApiError
from healstation.api.v2.cases import load_case
from healstation.ingest.dicom import viewer
from healstation.jobs.imaging import DEID_DICOM, KEY_IMAGE
from healstation.runtime import Runtime, get_runtime
from healstation.store.models import Attachment

logger = logging.getLogger("healstation.imaging")
router = APIRouter(prefix="/api/v2/cases", tags=["imaging"])

SERIES_ID = re.compile(r"^([0-9a-f]{32})-([0-9]{1,3})$")
README = (
    "De-identified images exported from HealStation AI.\n"
    "Patient identity has been removed (DICOM PS3.15 Basic Application Level Confidentiality Profile, "
    "allowlist method). Dates are removed. Images that might carry identifying text are not included.\n"
    "These images support a clinician's review; they are not a diagnosis.\n"
)


def _scan_attachments(runtime: Runtime, case_id: str) -> list[Attachment]:
    return [
        a for a in runtime.attachments.list(case_id, purpose="attachment") if a.kind == "dicom" and a.stage == "READY"
    ]


def _key_images(runtime: Runtime, case_id: str, attachment_id: str) -> dict[int, list[dict]]:
    by_series: dict[int, list[dict]] = {}
    for row in runtime.attachments.derivatives(case_id, attachment_id, type_=KEY_IMAGE):
        by_series.setdefault(int(row["content"]["series"]), []).append(row)
    for rows in by_series.values():
        rows.sort(key=lambda row: row["content"]["index"])
    return by_series


def _series_rows(runtime: Runtime, case_id: str, series_id: str) -> tuple[Attachment, int, list[dict]]:
    load_case(runtime, case_id)
    match = SERIES_ID.fullmatch(series_id)
    attachment = runtime.attachments.get(case_id, match.group(1)) if match else None
    if attachment is None or attachment.kind != "dicom" or attachment.stage != "READY":
        raise ApiError("NOT_FOUND")
    number = int(match.group(2))
    rows = _key_images(runtime, case_id, attachment.id).get(number)
    if not rows:
        raise ApiError("NOT_FOUND")
    return attachment, number, rows


def _series_view(attachment: Attachment, number: int, rows: list[dict]) -> dict:
    first = rows[0]["content"]
    modality, kind = first["modality"], first["kind"]
    flagged = sum(1 for row in rows if row["content"]["may_contain_identifying_text"])
    return {
        "series_id": f"{attachment.id}-{number}",
        "attachment_id": attachment.id,
        "modality": modality,
        "body_part": first.get("body_part"),
        "images_in_series": first["images_in_series"],
        "kind": kind,
        "presets": viewer.presets_for(modality, kind),
        "default_preset": viewer.default_preset(modality, kind, first.get("body_part")),
        "pixel_spacing": first.get("pixel_spacing"),
        "slice_thickness": first.get("slice_thickness"),
        "flagged_images": flagged,
        "exportable_images": len(rows) - flagged,
        "slices": [
            {
                "n": position,
                "position": row["content"]["position"],
                "relative_s": row["content"]["relative_s"],
                "may_contain_identifying_text": row["content"]["may_contain_identifying_text"],
                "text_removed": row["content"]["text_removed"],
            }
            for position, row in enumerate(rows)
        ],
    }


@router.get("/{case_id}/imaging")
def list_imaging(case_id: str, runtime: Runtime = Depends(get_runtime)):
    """Every series of every processed scan on this case, with its slices and the windows that make sense for it."""
    load_case(runtime, case_id)
    series = []
    for attachment in _scan_attachments(runtime, case_id):
        for number, rows in sorted(_key_images(runtime, case_id, attachment.id).items()):
            series.append(_series_view(attachment, number, rows))
    return {"series": series}


@router.get("/{case_id}/imaging/{series_id}/slices/{n}")
def get_slice(
    case_id: str,
    series_id: str,
    n: int,
    window: str | None = Query(None, max_length=16),
    center: float | None = None,
    width: float | None = None,
    runtime: Runtime = Depends(get_runtime),
):
    """One key image as an 8-bit PNG, rendered through the chosen window (a preset, or ``center`` and ``width``)."""
    _attachment, _number, rows = _series_rows(runtime, case_id, series_id)
    if not 0 <= n < len(rows):
        raise ApiError("NOT_FOUND")
    row = rows[n]
    with runtime.cases.blobs.reader(case_id, row["blob_id"], runtime.cases.key(case_id)) as reader:
        stored = reader.read()
    try:
        picture = viewer.render(stored, row["content"], preset=window, centre=center, width=width)
    except viewer.WindowError:
        raise ApiError("BAD_REQUEST") from None
    return Response(
        content=picture,
        media_type="image/png",
        headers={"X-Image-Flagged": "true" if row["content"]["may_contain_identifying_text"] else "false"},
    )


@router.get("/{case_id}/imaging/{series_id}/export")
def export_series(case_id: str, series_id: str, runtime: Runtime = Depends(get_runtime)):
    """The de-identified DICOM files of one series as a ZIP, for the receiving clinician (IMGX-07).

    Images that may carry identifying text are left out. This is an explicit, user-triggered export (INV-5).
    """
    attachment, number, rows = _series_rows(runtime, case_id, series_id)
    flagged = {row["content"]["index"] for row in rows if row["content"]["may_contain_identifying_text"]}
    files = [
        row
        for row in runtime.attachments.derivatives(case_id, attachment.id, type_=DEID_DICOM)
        if row["content"]["series"] == number and row["content"]["index"] not in flagged
    ]
    if not files:
        raise ApiError("NOT_FOUND")
    files.sort(key=lambda row: row["content"]["index"])
    key = runtime.cases.key(case_id)
    case = runtime.cases.get(case_id)
    watermark = f"Exported for case {case.pseudonym} at {runtime.cases.clock().isoformat()} UTC.\n"  # PRIV-08
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("README.txt", README + watermark)
        for position, row in enumerate(files, start=1):
            with runtime.cases.blobs.reader(case_id, row["blob_id"], key) as reader:
                archive.writestr(f"IM{position:04d}.dcm", reader.read())
    logger.info("Scan exported", extra={"hs": {"images": len(files), "left_out": len(flagged)}})
    return Response(
        content=buffer.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="deidentified-series.zip"'},
    )
