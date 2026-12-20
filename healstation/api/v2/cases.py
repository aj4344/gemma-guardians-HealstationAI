"""Case records (CASE-01) and erasure (PRIV-03)."""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from typing import Literal

import anyio
from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from healstation import export as case_export
from healstation.api.deps import audit_object, current_principal
from healstation.api.errors import ApiError
from healstation.api.idempotency import Idempotent
from healstation.runtime import Runtime, get_runtime
from healstation.security.context import mark_sensitive
from healstation.store.cases import CaseNotFound, normalize_abha_number
from healstation.store.idempotency import fingerprint_of
from healstation.store.models import Case

router = APIRouter(prefix="/api/v2/cases", tags=["cases"])

ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")
Language = Literal["en", "hi", "mr"]
Sex = Literal["female", "male", "other", "unknown"]


def load_case(runtime: Runtime, case_id: str) -> Case:
    """The open case with this id, or NOT_FOUND (also for malformed and erased ids)."""
    if not ID_PATTERN.fullmatch(case_id):
        raise ApiError("NOT_FOUND")
    try:
        return runtime.cases.get(case_id)
    except CaseNotFound:
        raise ApiError("NOT_FOUND") from None


class CaseCreate(BaseModel):
    language: Language = "en"
    age: int | None = Field(None, ge=0, le=130)
    sex: Sex | None = None
    area: str | None = Field(None, max_length=120)
    abha_number: str | None = Field(None, max_length=20)

    @field_validator("abha_number")
    @classmethod
    def _abha(cls, value: str | None) -> str | None:
        return normalize_abha_number(value) if value else None


class CaseCreated(BaseModel):
    case_id: str
    pseudonym: str
    language: Language
    created_at: datetime
    expires_at: datetime


class CaseView(CaseCreated):
    age: int | None = None
    sex: Sex | None = None
    area: str | None = None
    abha_number: str | None = None
    follow_up_on: date | None = None
    outcome: str | None = None


@router.post("", status_code=201, response_model=CaseCreated)
async def create_case(request: Request, body: CaseCreate | None = None, runtime: Runtime = Depends(get_runtime)):
    body = body or CaseCreate()
    mark_sensitive(body.area)
    principal = current_principal(request)
    # Scoped to the caller: one person's retry key must never replay another person's response.
    idem = await Idempotent.begin(request, runtime, f"cases.create:{principal.id}", fingerprint_of(body.model_dump()))
    if idem.replay:
        return idem.replay
    try:
        case = await anyio.to_thread.run_sync(
            lambda: runtime.cases.create(
                language=body.language,
                age=body.age,
                sex=body.sex,
                area=body.area,
                abha_number=body.abha_number,
                created_by=principal.id,
                facility_id=principal.facility_id,
            )
        )
    except BaseException:
        await idem.abandon()
        raise
    audit_object(request, f"case:{case.id}")
    created = CaseCreated(
        case_id=case.id,
        pseudonym=case.pseudonym,
        language=case.language,
        created_at=case.created_at,
        expires_at=case.expires_at,
    )
    await idem.complete(201, json.loads(created.model_dump_json()))
    return created


@router.get("/{case_id}", response_model=CaseView)
def get_case(case_id: str, runtime: Runtime = Depends(get_runtime)):
    case = load_case(runtime, case_id)
    details = runtime.cases.details(case)
    return CaseView(
        case_id=case.id,
        pseudonym=case.pseudonym,
        language=case.language,
        created_at=case.created_at,
        expires_at=case.expires_at,
        age=case.age,
        sex=case.sex,
        follow_up_on=case.follow_up_on,
        outcome=case.outcome,
        **details,
    )


@router.delete("/{case_id}", status_code=204)
def erase_case(case_id: str, runtime: Runtime = Depends(get_runtime)):
    """End the visit and erase everything about this case (crypto-shred)."""
    load_case(runtime, case_id)
    runtime.cases.erase(case_id)
    return Response(status_code=204)


@router.get("/{case_id}/export/preview")
def preview_export(case_id: str, runtime: Runtime = Depends(get_runtime)):
    """What an export of this case would contain: counts only. Nothing leaves the device (INV-5)."""
    case = load_case(runtime, case_id)
    return case_export.preview(runtime, case)


class ExportRequest(BaseModel):
    confirm: Literal[True] = Field(..., description="The person saw the preview and wants the file.")


@router.post("/{case_id}/export")
async def export_case(case_id: str, body: ExportRequest, request: Request, runtime: Runtime = Depends(get_runtime)):
    """The patient's data as one JSON file (PRIV-06). An explicit, audited action, previewed first (INV-5);
    the file carries the case pseudonym and the time as a watermark (PRIV-08)."""
    case = await anyio.to_thread.run_sync(load_case, runtime, case_id)
    exported_at = runtime.cases.clock()
    content = await anyio.to_thread.run_sync(case_export.bundle, runtime, case, exported_at)
    audit_object(request, f"case:{case_id}")
    return JSONResponse(
        content,
        headers={"Content-Disposition": f'attachment; filename="healstation-{case.pseudonym}.json"'},
    )
