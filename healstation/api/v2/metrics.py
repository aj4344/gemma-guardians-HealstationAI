"""Prometheus metrics (OPS-05). Counts, durations and states only: nothing here can contain patient data.

Access: an administrator, or a request made directly on this machine (a scraper on the loopback address).
A request that came through the reverse proxy carries ``X-Forwarded-*`` and is not "direct".
"""

from __future__ import annotations

import os
import time

import anyio
from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse

from healstation import __version__
from healstation.api.v2.health import readiness
from healstation.runtime import Runtime, get_runtime

router = APIRouter(prefix="/api/v2", tags=["health"])

PAGE = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096
MODEL_STATES = ("ready", "offline", "model_missing", "disabled")
READY_STATES = ("ok", "degraded", "unavailable")


def _resident_bytes() -> int | None:
    """Current resident memory of this process (RES-05 budget), where the OS says so cheaply."""
    try:
        with open("/proc/self/statm", encoding="ascii") as handle:
            return int(handle.read().split()[1]) * PAGE
    except (OSError, ValueError, IndexError):
        return None


def _one_hot(name: str, current: str, states: tuple[str, ...]):
    return [({name: state}, 1 if state == current else 0) for state in states]


def collect(runtime: Runtime) -> str:
    status, checks = readiness(runtime)
    model_state = checks["model"]["state"]
    queue, storage = checks["queue"], checks["storage"]
    gauges = [
        ("healstation_build_info", "The running version.", [({"version": __version__}, 1)]),
        ("healstation_ready", "Overall readiness, one series per state.", _one_hot("status", status, READY_STATES)),
        ("healstation_queue_depth", "Jobs waiting or running.", [({}, queue["depth"])]),
        ("healstation_queue_limit", "Queue depth at which new jobs are refused.", [({}, queue["limit"])]),
        (
            "healstation_model_state",
            "The local model, one series per state.",
            _one_hot("state", model_state if model_state in MODEL_STATES else "offline", MODEL_STATES),
        ),
        (
            "healstation_uptime_seconds",
            "Seconds since the process started.",
            [({}, int(time.monotonic() - runtime.metrics.started))],
        ),
    ]
    if "remaining_mb" in storage:
        gauges += [
            (
                "healstation_storage_remaining_bytes",
                "Room left under the case-storage quota.",
                [({}, storage["remaining_mb"] * 1024 * 1024)],
            ),
            (
                "healstation_disk_free_bytes",
                "Free space on the data disk.",
                [({}, storage["disk_free_mb"] * 1024 * 1024)],
            ),
        ]
    if runtime.backups.enabled:
        last = runtime.backups.last_success()
        gauges.append(
            (
                "healstation_last_backup_timestamp_seconds",
                "When the newest backup was made (Unix time); 0 if there is none.",
                [({}, int(last.timestamp()) if last else 0)],
            )
        )
    resident = _resident_bytes()
    if resident is not None:
        gauges.append(
            ("healstation_process_resident_memory_bytes", "Resident memory of the API process.", [({}, resident)])
        )
    return runtime.metrics.render(gauges)


@router.get("/metrics", response_class=PlainTextResponse)
async def metrics(runtime: Runtime = Depends(get_runtime)):
    text = await anyio.to_thread.run_sync(collect, runtime)
    return PlainTextResponse(text, media_type="text/plain; version=0.0.4; charset=utf-8")
