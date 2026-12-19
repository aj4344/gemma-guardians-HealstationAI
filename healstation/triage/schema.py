"""The model's output contract (FUS-06): what must be there, what is tidied, what sends it back for one repair.

Required — a missing or unusable value here makes the output invalid: ``urgency`` (low/medium/high),
``reasons`` and ``actions`` (non-empty lists of text), ``doctor_response`` (non-empty text).
Tidied rather than rejected, because a wrong value is harmless to safety: ``specialist`` (unknown → general),
``confidence`` (clamped to 0-1). Invalid output after one repair attempt is discarded and the rules-based
classifier decides — never an invented "low" (INV-3).
"""

from __future__ import annotations

from typing import Any

SCHEMA_VERSION = "triage-output-v2"

SPECIALISTS = (
    "cardiologist",
    "dermatologist",
    "neurologist",
    "orthopedic",
    "pulmonologist",
    "urologist",
    "nephrologist",
    "psychiatrist",
    "ophthalmologist",
    "pediatrician",
    "gynecologist",
    "general",
)
MAX_ITEMS = 8
MAX_ITEM_CHARS = 600
MAX_RESPONSE_CHARS = 6000

# What each problem asks of the model, in words that contain nothing from the patient's case.
REPAIR_HINTS = {
    "urgency": 'urgency must be exactly "high", "medium" or "low"',
    "reasons": "reasons must be a non-empty list of short strings",
    "actions": "actions must be a non-empty list of short strings",
    "doctor_response": "doctor_response must be a non-empty string",
    "shape": "the reply must be one JSON object with the keys urgency, reasons, actions, specialist, confidence, doctor_response",
}


def _texts(value: Any) -> list[str] | None:
    if not isinstance(value, list) or not value:
        return None
    items = [str(item).strip() for item in value if isinstance(item, str | int | float) and str(item).strip()]
    return items[:MAX_ITEMS] if items else None


def check(payload: Any) -> tuple[dict[str, Any] | None, list[str]]:
    """``(tidied payload, problems)``. ``problems`` is empty exactly when the payload is usable."""
    if not isinstance(payload, dict):
        return None, ["shape"]
    problems: list[str] = []
    tidied = dict(payload)

    if payload.get("urgency") not in {"low", "medium", "high"}:
        problems.append("urgency")
    for key in ("reasons", "actions"):
        items = _texts(payload.get(key))
        if items is None:
            problems.append(key)
        else:
            tidied[key] = [item[:MAX_ITEM_CHARS] for item in items]
    response = payload.get("doctor_response")
    if not isinstance(response, str) or not response.strip():
        problems.append("doctor_response")
    else:
        tidied["doctor_response"] = response.strip()[:MAX_RESPONSE_CHARS]

    specialist = str(payload.get("specialist") or "").strip().lower()
    tidied["specialist"] = specialist if specialist in SPECIALISTS else "general"
    try:
        tidied["confidence"] = min(1.0, max(0.0, float(payload.get("confidence"))))
    except (TypeError, ValueError):
        tidied["confidence"] = 0.5
    return (None if problems else tidied), problems


def repair_message(problems: list[str]) -> str:
    wanted = "; ".join(REPAIR_HINTS[p] for p in problems if p in REPAIR_HINTS)
    return (
        f"Your previous reply could not be used: {wanted}. "
        "Reply again with only the corrected JSON object, in the same schema, with no other text."
    )
