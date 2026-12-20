"""Liveness and readiness (PRD §6.11, RES-07). Nothing here can contain patient data."""

from __future__ import annotations

import shutil

import anyio
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text

from config import ENABLE_LOCAL_STT
from healstation import __version__
from healstation.runtime import Runtime, get_runtime
from healstation.speech import stt
from healstation.triage import model_health

router = APIRouter(prefix="/api/v2/health", tags=["health"])

BUSY_FRACTION = 0.8
MB = 1024 * 1024


@router.get("/live")
def live():
    """The process is up and answering. For container supervisors; never touches the database."""
    return {"status": "ok", "version": __version__}


def readiness(runtime: Runtime) -> tuple[str, dict]:
    """(overall status, checks). ``degraded`` still triages: the safety rules need no model."""
    checks: dict[str, dict] = {}
    status = "ok"

    try:
        with runtime.db.engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        checks["database"] = {"state": "ok"}
    except Exception:
        checks["database"] = {"state": "unavailable"}
        status = "unavailable"

    depth, limit = runtime.queue.depth(), runtime.queue.max_depth
    busy = limit == 0 or depth / limit >= BUSY_FRACTION
    checks["queue"] = {"state": "busy" if busy else "ok", "depth": depth, "limit": limit}

    try:
        model = model_health.check()
    except Exception:
        model = {"state": "offline", "model": "unknown"}
    checks["model"] = model
    model_ok = model["state"] in ("ready", "disabled")

    if not ENABLE_LOCAL_STT:
        checks["speech_to_text"] = {"state": "disabled"}
    else:
        try:
            loaded = stt._get_local_stt_model.cache_info().currsize > 0
            checks["speech_to_text"] = {"state": "loaded" if loaded else "not_loaded"}
        except Exception:  # a probe must answer even when one check cannot
            checks["speech_to_text"] = {"state": "unknown"}

    try:
        remaining = runtime.storage.remaining_bytes()
        free = shutil.disk_usage(runtime.settings.data_dir).free
        checks["storage"] = {
            "state": "ok" if remaining > 0 else "full",
            "remaining_mb": max(0, remaining // MB),
            "disk_free_mb": free // MB,
        }
    except Exception:
        checks["storage"] = {"state": "unavailable"}

    scanner_ok = True
    if runtime.malware_scanner is not None:
        scanner_ok = runtime.malware_scanner.ping()
        checks["malware_scanner"] = {"state": "ok" if scanner_ok else "unavailable"}

    if status != "unavailable" and (busy or not model_ok or not scanner_ok or checks["storage"]["state"] != "ok"):
        status = "degraded"
    return status, checks


@router.get("/ready")
async def ready(runtime: Runtime = Depends(get_runtime)):
    status, checks = await anyio.to_thread.run_sync(readiness, runtime)
    body = {
        "status": status,
        "version": __version__,
        "checks": checks,
        # What still works when something is down: lets the UI say so plainly (INV-3).
        "emergency_rules": "available",
        "ai_model": {"ready": "available", "disabled": "disabled"}.get(checks["model"]["state"], "offline"),
    }
    return JSONResponse(status_code=503 if status == "unavailable" else 200, content=body)
