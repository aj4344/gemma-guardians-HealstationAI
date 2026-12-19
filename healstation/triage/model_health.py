"""Is the local model available? (RES-07)

Asks Ollama which models it has (``/api/tags``), not for a completion, so the check is
cheap and never loads the model. The answer is cached briefly: health checks are
polled by the UI and by container supervisors.
"""

from __future__ import annotations

import threading
import time

import requests

from config import ENABLE_LOCAL_TRIAGE, LOCAL_GEMMA_MODEL, OLLAMA_BASE_URL

CACHE_SECONDS = 15
TIMEOUT_SECONDS = 1.5

_lock = threading.Lock()
_cached: tuple[float, dict] | None = None


def _query() -> dict:
    if not ENABLE_LOCAL_TRIAGE:
        return {"state": "disabled", "model": LOCAL_GEMMA_MODEL}
    try:
        response = requests.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=TIMEOUT_SECONDS)
        response.raise_for_status()
        names = {str(entry.get("name", "")) for entry in response.json().get("models", [])}
    except (requests.RequestException, ValueError, AttributeError, TypeError):
        return {"state": "offline", "model": LOCAL_GEMMA_MODEL}
    available = LOCAL_GEMMA_MODEL in names or f"{LOCAL_GEMMA_MODEL}:latest" in names
    return {"state": "ready" if available else "model_missing", "model": LOCAL_GEMMA_MODEL}


def check(*, force: bool = False) -> dict:
    """{"state": ready | offline | model_missing | disabled, "model": name}"""
    global _cached
    with _lock:
        now = time.monotonic()
        if not force and _cached is not None and now - _cached[0] < CACHE_SECONDS:
            return _cached[1]
        result = _query()
        _cached = (now, result)
        return result


def reset() -> None:
    global _cached
    with _lock:
        _cached = None
