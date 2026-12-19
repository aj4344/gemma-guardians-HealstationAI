"""Voice input on v2 (AUD-01..AUD-05): upload a recording, get a transcript to confirm."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from config import ENABLE_LOCAL_STT
from healstation.api.errors import ApiError
from healstation.api.v2.attachments import idempotent_upload
from healstation.runtime import Runtime, get_runtime
from healstation.triage.localization import normalize_language

router = APIRouter(prefix="/api/v2/cases", tags=["transcriptions"])


@router.post("/{case_id}/transcriptions", status_code=202)
async def transcribe(case_id: str, request: Request, runtime: Runtime = Depends(get_runtime)):
    """Multipart: optional field `language` (en|hi|mr) then the recording as field `audio`.

    The job result holds the transcript, its confidence, a language-mismatch
    warning and the red-flag check on the transcript. The recording itself is
    deleted as soon as it has been transcribed.
    """
    if not ENABLE_LOCAL_STT:
        raise ApiError("STT_UNAVAILABLE")
    return await idempotent_upload(
        request,
        runtime,
        case_id,
        "transcription",
        options_from=lambda fields: {"language": normalize_language(fields.get("language"))},
    )
