"""The referral slip (CASE-03): a printable PDF for the clinician who receives the patient.

A slip leaves the device only when a signed-in person asks for it, after seeing what it holds (INV-5, PRIV-08);
each one is audited. It holds only the fields listed in ``healstation/referral/content.py``.
"""

from __future__ import annotations

import logging
import re
from typing import Literal

import anyio
from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field

from healstation.api.deps import audit_object, current_principal
from healstation.api.errors import ApiError
from healstation.api.v2.cases import load_case
from healstation.referral import content, pdf
from healstation.referral.content import NoAssessment
from healstation.runtime import Runtime, get_runtime
from healstation.security.context import mark_sensitive
from healstation.security.principal import LOCAL

logger = logging.getLogger("healstation.referral")
router = APIRouter(prefix="/api/v2/cases", tags=["referral"])

ASSESSMENT_ID = re.compile(r"^[0-9a-f]{32}$")
LEFT_OUT = ["the symptom text", "the patient's name", "the area", "the ABHA number"]


def _slip(runtime: Runtime, case_id: str, request: Request, assessment_id, language, destination) -> content.Slip:
    case = load_case(runtime, case_id)
    if assessment_id is not None and not ASSESSMENT_ID.fullmatch(assessment_id):
        raise ApiError("NOT_FOUND")
    principal = current_principal(request)
    try:
        return content.build(
            runtime,
            case,
            assessment_id=assessment_id,
            language=language,
            destination=destination,
            referred_by=None if principal.role == LOCAL else principal.username,
        )
    except NoAssessment:
        raise ApiError("NO_ASSESSMENT") from None
    except LookupError:
        raise ApiError("NOT_FOUND") from None


@router.get("/{case_id}/referral/preview")
async def preview_referral(
    case_id: str,
    request: Request,
    assessment_id: str | None = Query(None, max_length=32),
    language: Literal["en", "hi", "mr"] | None = None,
    runtime: Runtime = Depends(get_runtime),
):
    """What the slip would hold, as counts. Nothing leaves the device."""
    slip = await anyio.to_thread.run_sync(_slip, runtime, case_id, request, assessment_id, language, None)
    return {
        "pseudonym": slip.pseudonym,
        "urgency": slip.urgency,
        "complete": slip.complete,
        "contains": {
            "reasons": len(slip.reasons),
            "actions": len(slip.actions),
            "vital_signs": len(slip.vitals),
            "abnormal_lab_values": len(slip.labs),
            "scan_images": len(slip.images),
        },
        "referred_by": slip.referred_by,
        "left_out": LEFT_OUT,
    }


class ReferralRequest(BaseModel):
    confirm: Literal[True] = Field(..., description="The person saw the preview and wants the slip.")
    destination: str | None = Field(None, max_length=content.MAX_DESTINATION, description="The facility it is for.")
    assessment_id: str | None = Field(None, max_length=32, description="Defaults to the latest assessment.")
    language: Literal["en", "hi", "mr"] | None = None


@router.post("/{case_id}/referral")
async def make_referral(case_id: str, body: ReferralRequest, request: Request, runtime: Runtime = Depends(get_runtime)):
    """The referral slip as a PDF. An explicit, audited action (PRIV-08); the footer carries the case pseudonym
    and the time."""
    mark_sensitive(body.destination)

    def build() -> bytes:
        slip = _slip(runtime, case_id, request, body.assessment_id, body.language, body.destination)
        return pdf.render(slip)

    document = await anyio.to_thread.run_sync(build)
    case = await anyio.to_thread.run_sync(load_case, runtime, case_id)
    audit_object(request, f"case:{case_id}")
    logger.info("Referral slip made", extra={"hs": {"bytes": len(document)}})
    return Response(
        content=document,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="referral-{case.pseudonym}.pdf"'},
    )
