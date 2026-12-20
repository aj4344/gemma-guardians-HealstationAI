"""First aid while waiting for help (CASE-05).

``GET /api/v2/first-aid`` is the whole static library and holds nothing about any patient. The per-case route
says only which guides apply to the case's latest assessment, so the screen can put them first.
"""

from __future__ import annotations

from typing import Literal

import anyio
from fastapi import APIRouter, Depends

from emergency_triage import EMERGENCY_NUMBERS
from healstation.api.errors import ApiError
from healstation.api.v2.cases import load_case
from healstation.firstaid import content
from healstation.runtime import Runtime, get_runtime

router = APIRouter(tags=["first-aid"])


@router.get("/api/v2/first-aid")
async def library(language: Literal["en", "hi", "mr"] = "en"):
    """Every guide in one language, with the version and review status of the text."""
    return {
        **content.meta(),
        "language": language,
        "emergency_number": EMERGENCY_NUMBERS.get("ambulance", "108"),
        "guides": content.all_guides(language),
    }


def _latest_suggestions(runtime: Runtime, case_id: str) -> dict:
    load_case(runtime, case_id)
    records = runtime.assessments.list(case_id)
    if not records:
        raise ApiError("NO_ASSESSMENT")
    latest = records[-1]
    urgency, suggested = content.suggestions_for(latest)
    return {"assessment_id": latest["assessment_id"], "urgency": urgency, "suggested": suggested}


@router.get("/api/v2/cases/{case_id}/first-aid")
async def for_case(case_id: str, runtime: Runtime = Depends(get_runtime)):
    """Which guides to show first for this case: only after a HIGH result, and only where the rules named the type."""
    return await anyio.to_thread.run_sync(_latest_suggestions, runtime, case_id)
