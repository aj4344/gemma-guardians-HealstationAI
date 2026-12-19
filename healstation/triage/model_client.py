"""Local Gemma 4 triage call through Ollama /api/chat, and output normalisation."""

import json
import logging
import time
from typing import Any

import requests

from config import (
    ENABLE_LOCAL_TRIAGE,
    LOCAL_GEMMA_MODEL,
    LOCAL_GEMMA_NUM_CTX,
    LOCAL_GEMMA_NUM_PREDICT,
    LOCAL_GEMMA_TIMEOUT_SECONDS,
    LOCAL_GEMMA_URL,
)
from healstation.triage import schema
from healstation.triage.prompts import GEMMA_SYSTEM_PROMPT, build_local_gemma_prompt

logger = logging.getLogger("healstation")

MIN_REPAIR_SECONDS = 5.0  # a repair is attempted only when at least this much of the time budget is left
MAX_ECHOED_CHARS = 4000


# Accept a legacy /api/generate URL from older .env files; triage uses /api/chat.
LOCAL_GEMMA_CHAT_URL = LOCAL_GEMMA_URL.replace("/api/generate", "/api/chat")


def extract_json_payload(text: str) -> dict[str, Any] | None:
    """Extract first JSON object from model text output."""
    if not text:
        return None

    text = text.strip()
    try:
        parsed = json.loads(text)
        return _normalize_local_gemma_payload(parsed) if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        pass

    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None

    candidate = text[start : end + 1]
    try:
        parsed = json.loads(candidate)
        return _normalize_local_gemma_payload(parsed) if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


def _normalize_local_gemma_urgency(value: Any) -> str | None:
    """Map the model's urgency label to low/medium/high.

    Unrecognised labels return None so the payload fails validation and the
    rules-based classifier is used, instead of silently defaulting to "low".
    """
    text = str(value or "").strip().lower()
    if text in {"low", "medium", "high"}:
        return text

    mapping = {
        "critical": "high",
        "emergency": "high",
        "immediate": "high",
        "severe": "high",
        "urgent": "medium",
        "moderate": "medium",
        "stable": "low",
        "minor": "low",
        "routine": "low",
    }
    return mapping.get(text)


def _normalize_local_gemma_list(value: Any) -> list[str]:
    if value is None:
        return []

    items = value if isinstance(value, list) else [value]
    normalized: list[str] = []
    for item in items:
        text = str(item).strip()
        if text:
            normalized.append(text)
    return normalized


def _normalize_local_gemma_confidence(value: Any) -> float:
    try:
        confidence = float(value)
    except (TypeError, ValueError):
        return 0.5

    if confidence < 0:
        return 0.0
    if confidence > 1:
        return 1.0
    return confidence


def _normalize_local_gemma_payload(payload: Any) -> dict[str, Any] | None:
    if not isinstance(payload, dict):
        return None

    normalized = dict(payload)
    normalized["urgency"] = _normalize_local_gemma_urgency(payload.get("urgency"))
    normalized["reasons"] = _normalize_local_gemma_list(payload.get("reasons"))
    normalized["actions"] = _normalize_local_gemma_list(payload.get("actions"))
    normalized["confidence"] = _normalize_local_gemma_confidence(payload.get("confidence"))
    return normalized


def _chat(messages: list[dict[str, str]], timeout: float) -> str:
    """One Ollama /api/chat call (the instruction-tuned endpoint); returns the model's text."""
    payload = {
        "model": LOCAL_GEMMA_MODEL,
        "messages": messages,
        "stream": False,
        "options": {
            "temperature": 0.15,
            "num_ctx": LOCAL_GEMMA_NUM_CTX,
            "num_predict": LOCAL_GEMMA_NUM_PREDICT,
        },
    }
    logger.info("Calling Ollama model=%s num_ctx=%d", LOCAL_GEMMA_MODEL, LOCAL_GEMMA_NUM_CTX)
    response = requests.post(LOCAL_GEMMA_CHAT_URL, json=payload, timeout=timeout)
    response.raise_for_status()
    raw = response.json()
    # /api/chat response is at raw["message"]["content"]
    if isinstance(raw, dict) and "message" in raw:
        return raw["message"].get("content", "")
    return raw.get("response", "") if isinstance(raw, dict) else ""


def run_local_gemma_triage(
    patient_text: str,
    language: str,
    heart_rate: int | None = None,
    bp_systolic: int | None = None,
    bp_diastolic: int | None = None,
    spo2: int | None = None,
    temperature: float | None = None,
    timeout: float | None = None,
    documents: str | None = None,
) -> dict[str, Any] | None:
    """Ask the local model for a triage decision and return it only if it is valid (FUS-06).

    ``timeout`` caps the whole exchange (a job passes its remaining deadline); ``documents`` is the block of
    report findings that fits the context window (RES-08). A reply that does not satisfy the output schema
    gets one repair request; if that fails too the result is None and the rules decide.
    """
    if not ENABLE_LOCAL_TRIAGE:
        return None
    started = time.monotonic()
    budget = timeout or LOCAL_GEMMA_TIMEOUT_SECONDS
    try:
        user_message = build_local_gemma_prompt(
            patient_text,
            language,
            heart_rate=heart_rate,
            bp_systolic=bp_systolic,
            bp_diastolic=bp_diastolic,
            spo2=spo2,
            temperature=temperature,
            documents=documents,
        )
        messages = [
            {"role": "system", "content": GEMMA_SYSTEM_PROMPT},
            {"role": "user", "content": user_message},
        ]
        model_text = _chat(messages, budget)
        logger.debug("Model output received (%d chars)", len(model_text))
        payload, problems = schema.check(extract_json_payload(model_text))

        if payload is None:
            remaining = budget - (time.monotonic() - started)
            if remaining < MIN_REPAIR_SECONDS:
                logger.warning("Model output invalid (%s); no time left to repair it", ",".join(problems))
                return None
            logger.warning("Model output invalid (%s); asking once for a corrected reply", ",".join(problems))
            messages += [
                {"role": "assistant", "content": model_text[:MAX_ECHOED_CHARS]},
                {"role": "user", "content": schema.repair_message(problems)},
            ]
            payload, problems = schema.check(extract_json_payload(_chat(messages, remaining)))
            if payload is None:
                logger.warning("Model output still invalid after repair (%s); using the rules", ",".join(problems))
                return None

        logger.info("Model triage parsed: urgency=%s specialist=%s", payload.get("urgency"), payload.get("specialist"))
        return payload
    except Exception as local_error:
        logger.warning("Local Gemma triage unavailable/failed: %s", local_error)
        return None
