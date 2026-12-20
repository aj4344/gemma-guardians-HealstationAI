"""The de-identified key images of a case's scans, read back from the encrypted store.

Shared by the viewer API (IMGX-06) and the referral slip (CASE-03). Only de-identified derivatives exist by the
time anything here can run (INV-7).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from healstation.jobs.imaging import KEY_IMAGE
from healstation.store.models import Attachment

if TYPE_CHECKING:
    from healstation.runtime import Runtime


def scan_attachments(runtime: Runtime, case_id: str) -> list[Attachment]:
    return [
        a for a in runtime.attachments.list(case_id, purpose="attachment") if a.kind == "dicom" and a.stage == "READY"
    ]


def key_images(runtime: Runtime, case_id: str, attachment_id: str) -> dict[int, list[dict]]:
    """The key images of one scan by series number, each series in slice order."""
    by_series: dict[int, list[dict]] = {}
    for row in runtime.attachments.derivatives(case_id, attachment_id, type_=KEY_IMAGE):
        by_series.setdefault(int(row["content"]["series"]), []).append(row)
    for rows in by_series.values():
        rows.sort(key=lambda row: row["content"]["index"])
    return by_series
