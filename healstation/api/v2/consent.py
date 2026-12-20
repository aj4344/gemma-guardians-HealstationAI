"""The privacy notice and the record that it was read and agreed to (PRIV-05)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

import anyio
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from healstation.api.deps import audit_object, current_principal
from healstation.api.errors import ApiError, request_language
from healstation.api.v2.cases import Language, load_case
from healstation.consent.notice import NOTICE_VERSION, notice
from healstation.runtime import Runtime, get_runtime
from healstation.store.consents import ConsentView

router = APIRouter(tags=["consent"])


class NoticePoint(BaseModel):
    heading: str
    text: str


class NoticeView(BaseModel):
    version: str
    language: Language
    reviewed: bool = Field(description="False until counsel and native-speaking clinicians have approved the wording.")
    title: str
    points: list[NoticePoint]
    agreement: str


class ConsentCreate(BaseModel):
    method: Literal["verbal_recorded", "signed"]
    notice_version: str = Field(..., max_length=32, description="The version of the notice the patient was given.")
    language: Language | None = Field(None, description="The language the notice was read in.")


class ConsentRecord(BaseModel):
    method: str
    notice_version: str
    language: str
    at: datetime


class ConsentStatus(BaseModel):
    status: Literal["recorded", "emergency_exception", "missing"]
    current_notice_version: str
    consents: list[ConsentRecord]


def _record(view: ConsentView) -> ConsentRecord:
    return ConsentRecord(method=view.method, notice_version=view.notice_version, language=view.language, at=view.at)


@router.get("/api/v2/consent/notice", response_model=NoticeView)
def get_notice(request: Request, language: Language | None = None, runtime: Runtime = Depends(get_runtime)):
    """The notice to read to the patient, in their language, with this installation's retention period."""
    return notice(language or request_language(request), runtime.settings.case_retention_days)


@router.post("/api/v2/cases/{case_id}/consent", status_code=201, response_model=ConsentRecord)
async def record_consent(case_id: str, body: ConsentCreate, request: Request, runtime: Runtime = Depends(get_runtime)):
    """Record that the notice was read to the patient (or their guardian) and they agreed."""
    case = await anyio.to_thread.run_sync(load_case, runtime, case_id)
    if body.notice_version != NOTICE_VERSION:
        raise ApiError("NOTICE_OUTDATED")
    principal = current_principal(request)
    view = await anyio.to_thread.run_sync(
        lambda: runtime.consents.record(
            case_id,
            method=body.method,
            notice_version=body.notice_version,
            language=body.language or case.language,
            recorded_by=principal.id,
        )
    )
    audit_object(request, f"case:{case_id}", {"method": body.method, "notice": body.notice_version})
    return _record(view)


@router.get("/api/v2/cases/{case_id}/consent", response_model=ConsentStatus)
def get_consent(case_id: str, runtime: Runtime = Depends(get_runtime)):
    load_case(runtime, case_id)
    views = runtime.consents.list(case_id)
    return ConsentStatus(
        status=runtime.consents.status(case_id),
        current_notice_version=NOTICE_VERSION,
        consents=[_record(v) for v in views],
    )
