"""Job status (RES-02, RES-06)."""

from __future__ import annotations

import json
import time

import anyio
from fastapi import APIRouter, Depends, Request
from sse_starlette.sse import EventSourceResponse

from healstation.api.errors import REASON_CODES, ApiError, localized, request_language
from healstation.api.v2.cases import ID_PATTERN
from healstation.jobs.queue import TERMINAL
from healstation.runtime import Runtime, get_runtime
from healstation.store.models import Job

router = APIRouter(prefix="/api/v2/jobs", tags=["jobs"])


def job_view(runtime: Runtime, job: Job, language: str) -> dict:
    view = {
        "job_id": job.id,
        "type": job.type,
        "status": job.status,
        "stage": job.stage,
        "progress": round(job.progress or 0.0, 3),
        "attempts": job.attempts,
        "created_at": job.created_at.isoformat(),
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
    }
    if job.error_code and job.error_code in REASON_CODES:
        view["error"] = {
            "code": job.error_code,
            "message_localized": localized(job.error_code, language),
            "retryable": REASON_CODES[job.error_code].retryable,
        }
    result = runtime.queue.result(job)
    if result is not None:
        view["result"] = result
    return view


def load_job(runtime: Runtime, job_id: str) -> Job:
    job = runtime.queue.get(job_id) if ID_PATTERN.fullmatch(job_id) else None
    if job is None or job.case_id is None:
        raise ApiError("NOT_FOUND")
    try:
        runtime.cases.get(job.case_id)
    except LookupError:
        raise ApiError("NOT_FOUND") from None
    return job


@router.get("/{job_id}")
def get_job(job_id: str, request: Request, runtime: Runtime = Depends(get_runtime)):
    return job_view(runtime, load_job(runtime, job_id), request_language(request))


POLL_SECONDS = 0.25
PING_SECONDS = 10
STREAM_MAX_SECONDS = 15 * 60


@router.get("/{job_id}/events")
async def job_events(job_id: str, request: Request, runtime: Runtime = Depends(get_runtime)):
    """Server-Sent Events for one job (RES-06).

    ``progress`` events carry ``{job_id, status, stage, progress}`` whenever one of them changes
    (the first one is sent at once); the stream ends with a single ``done`` event holding the same
    body as ``GET /api/v2/jobs/{id}``. The stream also ends, with ``timeout``, after 15 minutes. A
    client that cannot use SSE can poll ``GET /api/v2/jobs/{id}`` instead.
    """
    await anyio.to_thread.run_sync(load_job, runtime, job_id)
    language = request_language(request)

    async def stream():
        last = None
        deadline = time.monotonic() + STREAM_MAX_SECONDS
        while time.monotonic() < deadline:
            job = await anyio.to_thread.run_sync(runtime.queue.get, job_id)
            if job is None:
                yield {"event": "error", "data": json.dumps({"code": "NOT_FOUND"})}
                return
            if job.status in TERMINAL:
                view = await anyio.to_thread.run_sync(job_view, runtime, job, language)
                yield {"event": "done", "data": json.dumps(view, ensure_ascii=False)}
                return
            snapshot = (job.status, job.stage, round(job.progress or 0.0, 3))
            if snapshot != last:
                last = snapshot
                body = {"job_id": job.id, "status": snapshot[0], "stage": snapshot[1], "progress": snapshot[2]}
                yield {"event": "progress", "data": json.dumps(body)}
            await anyio.sleep(POLL_SECONDS)
        yield {"event": "timeout", "data": json.dumps({"job_id": job_id})}

    return EventSourceResponse(
        stream(), ping=PING_SECONDS, headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"}
    )
