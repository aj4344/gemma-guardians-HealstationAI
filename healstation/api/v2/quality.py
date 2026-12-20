"""De-identified quality figures for medical officers and admins (IAM-03)."""

from fastapi import APIRouter

from healstation.api import v1

router = APIRouter(prefix="/api/v2/quality", tags=["quality"])


@router.get("/fairness")
def fairness():
    """Parity of triage results across age, sex and language. Aggregates only; no case can be identified."""
    return v1.fairness_tracker.get_metrics()
