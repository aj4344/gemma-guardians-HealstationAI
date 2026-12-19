"""What the AI said about the pictures of a visit (IMGX-08, IMGX-09).

Always answers, so a client can tell "the assist is off" from "nothing was found". Every item carries the label of
INV-10: AI observations — not a diagnosis — requires clinician/radiologist review.
"""

from __future__ import annotations

import anyio
from fastapi import APIRouter, Depends, Request

from healstation.api.errors import request_language
from healstation.api.v2.cases import load_case
from healstation.runtime import Runtime, get_runtime

router = APIRouter(prefix="/api/v2/cases", tags=["imaging"])


@router.get("/{case_id}/assist")
async def get_assist(case_id: str, request: Request, runtime: Runtime = Depends(get_runtime)):
    def read() -> dict:
        load_case(runtime, case_id)
        return runtime.vision.describe(case_id, request_language(request))

    return await anyio.to_thread.run_sync(read)
