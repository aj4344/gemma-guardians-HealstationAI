"""Assessment: emergency fast path inline, full assessment as a job (RES-01, RES-03)."""

from __future__ import annotations

import hashlib
import json
import re
import time
from typing import Literal

import anyio
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from healstation.api.deps import audit_object, current_principal
from healstation.api.errors import ApiError, envelope, request_language
from healstation.api.idempotency import Idempotent
from healstation.api.v2.cases import ID_PATTERN, Language, load_case
from healstation.consent.notice import NOTICE_VERSION
from healstation.jobs.queue import QueueFull
from healstation.runtime import Runtime, get_runtime
from healstation.security.context import mark_sensitive
from healstation.store.idempotency import fingerprint_of
from healstation.triage import fast_path
from healstation.triage.vitals import parse_vital_signs_from_text

router = APIRouter(prefix="/api/v2/cases", tags=["assessment"])


class Vitals(BaseModel):
    # Bounds reject impossible values only; critical readings stay accepted.
    heart_rate: int | None = Field(None, ge=0, le=400)
    bp_systolic: int | None = Field(None, ge=0, le=400)
    bp_diastolic: int | None = Field(None, ge=0, le=300)
    spo2: int | None = Field(None, ge=0, le=100)
    temperature: float | None = Field(None, ge=20, le=46, description="°C")
    respiratory_rate: int | None = Field(None, ge=0, le=120)


class AssessRequest(BaseModel):
    symptoms_confirmed: str = Field(..., min_length=1, max_length=20_000)
    vitals: Vitals | None = None
    language: Language | None = None
    symptom_sources: list[Literal["typed", "transcript"]] = Field(
        default_factory=lambda: ["typed"],
        max_length=2,
        description="Where the confirmed symptom text came from; reasons derived from it cite these (FUS-03).",
    )
    speech: Literal["server", "none"] = Field(
        "server",
        description=(
            "'none' when the device speaks the reply itself (browser speech synthesis, TTS-01): no server audio is "
            "made or kept. 'server' (default) makes an offline spoken reply, kept sealed for an hour (TTS-02)."
        ),
    )


def _merged_vitals(body: AssessRequest) -> dict:
    structured = (body.vitals or Vitals()).model_dump()
    parsed = parse_vital_signs_from_text(body.symptoms_confirmed)
    return {name: structured.get(name) if structured.get(name) is not None else parsed.get(name) for name in structured}


@router.post("/{case_id}/assess")
async def assess(case_id: str, body: AssessRequest, request: Request, runtime: Runtime = Depends(get_runtime)):
    """Run the safety rules now and queue the full assessment.

    The fast path never waits for the queue: when the queue is full the
    response is 429 with ``Retry-After`` and still carries the fast-path result.
    A retry with the same ``Idempotency-Key`` returns the first response instead of
    starting another assessment.
    """
    case = await anyio.to_thread.run_sync(load_case, runtime, case_id)
    mark_sensitive(body.symptoms_confirmed)
    language = body.language or case.language
    vitals = _merged_vitals(body)
    idem = await Idempotent.begin(
        request, runtime, f"{case_id}.assess", fingerprint_of(body.symptoms_confirmed, vitals, language), case_id
    )
    if idem.replay:
        return idem.replay
    principal = current_principal(request)
    try:
        status_code, content, headers = await anyio.to_thread.run_sync(
            _start_assessment, runtime, case, body, language, vitals, request_language(request), principal.id
        )
    except BaseException:
        await idem.abandon()
        raise
    if status_code in (409, 429):
        await idem.abandon()  # refused, and the retry must really run (after consent is recorded, or the queue drains)
    else:
        await idem.complete(status_code, content)
    if content.get("consent") == "emergency_exception":
        audit_object(request, f"case:{case_id}", {"consent": "emergency_exception"})
    return JSONResponse(status_code=status_code, content=content, headers=headers)


def _start_assessment(runtime, case, body, language, vitals, response_language, recorded_by):
    case_id = case.id
    pending = runtime.labs.pending(case_id) + runtime.vision.pending(case_id)
    # Critical values already read from this case's reports count before any model runs (PDF-04, INV-1).
    started = time.perf_counter()
    fast = fast_path.evaluate(
        body.symptoms_confirmed,
        language,
        vitals,
        lab_findings=runtime.labs.critical_findings(case_id),
        symptom_sources=body.symptom_sources,
        image_findings=runtime.vision.escalations(case_id),
    )
    runtime.metrics.observe("healstation_fast_path_seconds", time.perf_counter() - started)

    # Consent comes before anything is kept (PRIV-05). The safety rules above ran in memory and stored nothing:
    # an emergency they found goes ahead on the patient's vital interest; anything else waits for consent, and
    # the worker still sees what the rules found.
    if not runtime.consents.has_consent(case_id):
        if fast.get("urgency") != "high":
            content = envelope("CONSENT_REQUIRED", response_language)
            content.update(fast_path=fast, job_id=None, assessment_id=None, pending_reports=pending)
            return 409, content, None
        runtime.consents.record_emergency_exception(
            case_id, notice_version=NOTICE_VERSION, language=language, recorded_by=recorded_by
        )
    consent = runtime.consents.status(case_id)

    digest = hashlib.sha256(
        json.dumps([body.symptoms_confirmed, vitals, language], ensure_ascii=False).encode()
    ).hexdigest()
    assessment_id = runtime.assessments.create(case_id, fast, digest, vitals)
    payload = {
        "assessment_id": assessment_id,
        "symptoms": body.symptoms_confirmed,
        "language": language,
        "vitals": vitals,
        "age": case.age,
        "sex": case.sex,
        "fast_path": fast,
        "symptom_sources": body.symptom_sources,
        "speech": body.speech,
    }
    try:
        job_id = runtime.queue.submit("assess", case_id, payload, ref_id=assessment_id)
    except QueueFull as full:
        content = envelope("QUEUE_FULL", response_language, full.retry_after_s)
        content.update(
            fast_path=fast, job_id=None, assessment_id=assessment_id, pending_reports=pending, consent=consent
        )
        return 429, content, {"Retry-After": str(full.retry_after_s)}
    runtime.assessments.attach_job(assessment_id, job_id)
    content = {
        "assessment_id": assessment_id,
        "fast_path": fast,
        "job_id": job_id,
        "pending_reports": pending,
        "consent": consent,
    }
    return 200, content, None


@router.get("/{case_id}/assessments")
def list_assessments(case_id: str, runtime: Runtime = Depends(get_runtime)):
    load_case(runtime, case_id)
    return {"assessments": runtime.assessments.list(case_id)}


_RANGE = re.compile(r"bytes=(\d*)-(\d*)")


def _byte_range(header: str | None, size: int) -> tuple[int, int] | None:
    """The (first, last) bytes asked for by a single-range header; None means "send all of it".

    A header we cannot serve in parts (several ranges, or one outside the reply) is ignored, which RFC 9110 allows.
    """
    match = _RANGE.fullmatch((header or "").strip())
    if match is None:
        return None  # no header, or a form we do not serve in parts (several ranges): send the whole reply
    start, end = match.groups()
    if start == "" and end == "":
        return None
    if start == "":  # the last N bytes
        first, last = max(0, size - int(end)), size - 1
    else:
        first, last = int(start), min(int(end) if end else size - 1, size - 1)
    if first >= size or first > last:
        return None
    return first, last


@router.get("/{case_id}/assessments/{assessment_id}/speech")
def spoken_response(
    case_id: str,
    assessment_id: str,
    request: Request,
    runtime: Runtime = Depends(get_runtime),
):
    """The spoken reply for an assessment, decrypted on the way out (TTS-02). Gone an hour after it was made."""
    load_case(runtime, case_id)
    if not ID_PATTERN.fullmatch(assessment_id):
        raise ApiError("NOT_FOUND")
    opened = runtime.spoken.open(case_id, assessment_id)
    if opened is None:
        raise ApiError("NOT_FOUND")
    reader, size = opened
    with reader:
        audio = reader.readall()  # a spoken reply is small (MAX_SPOKEN_BYTES); no browser seeks without ranges
    headers = {"Accept-Ranges": "bytes", "Content-Disposition": "inline"}
    span = _byte_range(request.headers.get("range"), len(audio))
    if span is None:
        return Response(audio, media_type="audio/wav", headers=headers)
    first, last = span
    headers["Content-Range"] = f"bytes {first}-{last}/{len(audio)}"
    return Response(audio[first : last + 1], status_code=206, media_type="audio/wav", headers=headers)
