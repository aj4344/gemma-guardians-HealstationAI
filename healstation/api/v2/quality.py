"""De-identified quality figures for medical officers and admins (IAM-03)."""

import anyio
from fastapi import APIRouter, Depends

from healstation.api import v1
from healstation.runtime import Runtime, get_runtime

router = APIRouter(prefix="/api/v2/quality", tags=["quality"])


@router.get("/fairness")
def fairness():
    """Parity of triage results across age, sex and language. Aggregates only; no case can be identified."""
    return v1.fairness_tracker.get_metrics()


@router.get("/outcomes")
async def outcomes(runtime: Runtime = Depends(get_runtime)):
    """What happened to patients at follow-up, by the urgency they were given (CASE-04).

    Counts only, from rows that hold no case id, name, place or facility. A group smaller than ``min_group_size`` is
    ``null``, so a figure cannot point at one person. These are raw counts to be read by a clinician: they are not
    an under-triage rate, and a patient nobody rated is its own row ("unrated"), never "low" (INV-3).
    """
    return await anyio.to_thread.run_sync(runtime.follow_ups.summary)
