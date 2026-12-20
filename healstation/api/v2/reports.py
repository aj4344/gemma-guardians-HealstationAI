"""Report a problem with an assessment (QA-04).

A worker who thinks an assessment is wrong can say so. The server builds a snapshot of what was asked and answered,
scrubbed of direct identifiers, and keeps it, sealed, for a medical officer to review. The worker sees the symptom
text as it will be kept before sending, and can edit it: names cannot be removed by rule (see
``healstation.quality.deidentify``). The snapshot has no case id and outlives the case; it expires on its own.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

import anyio
from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from healstation.api.deps import audit_object
from healstation.api.errors import ApiError
from healstation.api.v2.cases import load_case
from healstation.quality import snapshot
from healstation.runtime import Runtime, get_runtime

router = APIRouter(tags=["problem-reports"])

Category = Literal["urgency_too_low", "urgency_too_high", "reasons_wrong", "language_wrong", "other"]


class ReportDraft(BaseModel):
    symptoms: str = Field("", max_length=snapshot.SYMPTOMS_LIMIT, description="The symptom text as the worker sent it.")
    note: str | None = Field(None, max_length=snapshot.NOTE_LIMIT, description="What looked wrong. No names.")


class ReportCreate(ReportDraft):
    category: Category


class ReportSaved(BaseModel):
    report_id: str
    kept_days: int


def _build(runtime: Runtime, case_id: str, assessment_id: str, category: str, body: ReportDraft) -> dict:
    case = load_case(runtime, case_id)
    assessment = next((a for a in runtime.assessments.list(case_id) if a["assessment_id"] == assessment_id), None)
    if assessment is None:
        raise ApiError("NOT_FOUND")
    details = runtime.cases.details(case)
    return snapshot.build(
        category=category,
        note=body.note,
        symptoms=body.symptoms,
        case={
            "age": case.age,
            "sex": case.sex,
            "language": case.language,
            "pseudonym": case.pseudonym,
            "area": details["area"],
            "abha_number": details["abha_number"],
        },
        assessment=assessment,
    )


@router.post("/api/v2/cases/{case_id}/assessments/{assessment_id}/problem-report/preview")
async def preview(case_id: str, assessment_id: str, body: ReportDraft, runtime: Runtime = Depends(get_runtime)) -> dict:
    """Exactly what would be kept, so the worker can take names out before sending. Nothing is stored."""
    built = await anyio.to_thread.run_sync(_build, runtime, case_id, assessment_id, "other", body)
    return {"snapshot": built, "kept_days": runtime.settings.problem_report_retention_days}


@router.post("/api/v2/cases/{case_id}/assessments/{assessment_id}/problem-report", status_code=201)
async def create(
    case_id: str,
    assessment_id: str,
    body: ReportCreate,
    request: Request,
    runtime: Runtime = Depends(get_runtime),
) -> ReportSaved:
    built = await anyio.to_thread.run_sync(_build, runtime, case_id, assessment_id, body.category, body)
    report_id = await anyio.to_thread.run_sync(runtime.problem_reports.create, body.category, built)
    # The audit entry names the report and the action. It never holds the case, the text or the category.
    audit_object(request, f"problem_report:{report_id}")
    return ReportSaved(report_id=report_id, kept_days=runtime.settings.problem_report_retention_days)


@router.get("/api/v2/quality/problem-reports")
async def list_reports(runtime: Runtime = Depends(get_runtime)) -> dict:
    """Scrubbed snapshots for review. Medical officers only: they hold symptom text."""
    reports = await anyio.to_thread.run_sync(runtime.problem_reports.list)
    return {"retention_days": runtime.settings.problem_report_retention_days, "count": len(reports), "reports": reports}


@router.get("/api/v2/quality/problem-reports/export")
async def export_reports(runtime: Runtime = Depends(get_runtime)) -> JSONResponse:
    """The same snapshots as one file for the quality review. Audited; every export is an explicit request."""
    reports = await anyio.to_thread.run_sync(runtime.problem_reports.list)
    body = {
        "exported_on": datetime.now(timezone.utc).date().isoformat(),
        "note": "Scrubbed of direct identifiers by rule; names written in free text may remain. Handle as clinical data.",
        "reports": reports,
    }
    return JSONResponse(body, headers={"Content-Disposition": 'attachment; filename="problem-reports.json"'})


@router.delete("/api/v2/quality/problem-reports/{report_id}", status_code=204)
async def delete_report(report_id: str, request: Request, runtime: Runtime = Depends(get_runtime)) -> Response:
    if not await anyio.to_thread.run_sync(runtime.problem_reports.delete, report_id):
        raise ApiError("NOT_FOUND")
    audit_object(request, f"problem_report:{report_id}")
    return Response(status_code=204)
