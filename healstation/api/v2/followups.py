"""Follow-up days and outcomes (CASE-04).

A worker sets the day to see the patient again, and later says how it went. The list holds only what is needed to
find the person (pseudonym, age, sex, area) and when to go; no symptoms, results or notes.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

import anyio
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from healstation.api.deps import audit_object, current_principal
from healstation.api.errors import ApiError
from healstation.api.v2.cases import load_case
from healstation.runtime import Runtime, get_runtime
from healstation.store.followups import OUTCOMES, FollowUpDateInvalid

router = APIRouter(tags=["follow-up"])


class FollowUpSet(BaseModel):
    follow_up_on: date | None = Field(None, description="The day to see the patient again; null clears it.")


class OutcomeSet(BaseModel):
    outcome: Literal["admitted", "treated", "referred_on", "died", "unknown"]


class FollowUpState(BaseModel):
    case_id: str
    follow_up_on: date | None
    outcome: str | None
    outcome_at: datetime | None
    earliest: date
    latest: date


def _state(runtime: Runtime, case) -> FollowUpState:
    earliest, latest = runtime.follow_ups.window(case)
    return FollowUpState(
        case_id=case.id,
        follow_up_on=case.follow_up_on,
        outcome=case.outcome,
        outcome_at=case.outcome_at,
        earliest=earliest,
        latest=latest,
    )


@router.put("/api/v2/cases/{case_id}/follow-up", response_model=FollowUpState)
async def set_follow_up(case_id: str, body: FollowUpSet, request: Request, runtime: Runtime = Depends(get_runtime)):
    """Set (or clear) the day to see the patient again. It must be between today and the day the record is deleted."""
    load_case(runtime, case_id)
    audit_object(request, f"case:{case_id}")
    try:
        case = await anyio.to_thread.run_sync(runtime.follow_ups.set_date, case_id, body.follow_up_on)
    except FollowUpDateInvalid:
        raise ApiError("FOLLOW_UP_DATE_INVALID") from None
    return _state(runtime, case)


@router.put("/api/v2/cases/{case_id}/outcome", response_model=FollowUpState)
async def record_outcome(case_id: str, body: OutcomeSet, request: Request, runtime: Runtime = Depends(get_runtime)):
    """Say how it went. The outcome goes into the de-identified quality figures and the case leaves the due list."""
    load_case(runtime, case_id)
    # The audit entry outlives the case, so it names the case and the action only, never what the outcome was.
    audit_object(request, f"case:{case_id}")
    case = await anyio.to_thread.run_sync(runtime.follow_ups.record_outcome, case_id, body.outcome)
    return _state(runtime, case)


class FollowUpItem(BaseModel):
    case_id: str
    pseudonym: str | None
    age: int | None
    sex: str | None
    area: str | None
    urgency: Literal["high", "medium", "low"] | None = Field(
        description="The highest urgency any assessment gave; null when nobody rated the patient."
    )
    follow_up_on: date
    overdue: bool
    expires_at: datetime


class FollowUpList(BaseModel):
    today: date
    outcomes: list[str]
    items: list[FollowUpItem]


@router.get("/api/v2/follow-ups", response_model=FollowUpList)
async def list_follow_ups(request: Request, runtime: Runtime = Depends(get_runtime)):
    """The follow-ups waiting for an outcome that the caller may open, overdue first."""
    principal = current_principal(request)
    pending = await anyio.to_thread.run_sync(runtime.follow_ups.pending, principal)
    return FollowUpList(
        today=runtime.follow_ups.today(),
        outcomes=list(OUTCOMES),
        items=[FollowUpItem(**{k: getattr(item, k) for k in FollowUpItem.model_fields}) for item in pending],
    )
