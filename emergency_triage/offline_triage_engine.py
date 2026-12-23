"""
Offline-first triage normalization and routing helpers.

This module provides a canonical triage schema:
urgency, reasons, actions, specialist, confidence
"""

import re
from typing import Any, Dict, List, Optional, Tuple


DEFAULT_SPECIALIST = "general"
DEFAULT_CONFIDENCE = 0.5


# Used when a label cannot be understood. Never "low": an unreadable answer is
# not evidence that the patient is fine.
UNKNOWN_URGENCY = "medium"

_URGENCY_RANK = {"low": 0, "medium": 1, "high": 2}

_URGENCY_LABELS = {
    "critical": "high",
    "emergency": "high",
    "emergent": "high",
    "urgent": "high",
    "high": "high",
    "severe": "high",
    "within_10_minutes": "high",
    "immediate": "high",
    "उच्च": "high",
    "गंभीर": "high",
    "moderate": "medium",
    "medium": "medium",
    "standard": "medium",
    "within_24_hours": "medium",
    "मध्यम": "medium",
    "low": "low",
    "minimal": "low",
    "mild": "low",
    "minor": "low",
    "stable": "low",
    "non-urgent": "low",
    "not urgent": "low",
    "self_care": "low",
    "scheduled": "low",
    "निम्न": "low",
    "कमी": "low",
}


def parse_urgency(value: Any) -> Optional[str]:
    """
    Read an urgency label, or return None when it is not understood.
    If several labels are present ("HIGH | MEDIUM"), the most severe one counts.
    """
    text = str(value or "").strip().lower()
    if text in _URGENCY_LABELS:
        return _URGENCY_LABELS[text]

    found = [_URGENCY_LABELS[word] for word in re.split(r"[^\w\u0900-\u097F]+", text) if word in _URGENCY_LABELS]
    return max(found, key=_URGENCY_RANK.get) if found else None


def normalize_urgency(value: Any) -> str:
    """Map arbitrary urgency labels to low/medium/high."""
    return parse_urgency(value) or UNKNOWN_URGENCY


def more_severe(first: str, second: str) -> str:
    """The higher of two normalized urgencies."""
    return first if _URGENCY_RANK[first] >= _URGENCY_RANK[second] else second


def ensure_list(value: Any) -> List[str]:
    """Always return a list of non-empty strings."""
    if value is None:
        return []

    if isinstance(value, list):
        items = value
    else:
        items = [value]

    normalized_items: List[str] = []
    for item in items:
        text = str(item).strip()
        if text:
            normalized_items.append(text)
    return normalized_items


def normalize_specialist(value: Any, default: str = DEFAULT_SPECIALIST) -> str:
    text = str(value or "").strip().lower()
    return text if text else default


def normalize_confidence(value: Any, default: float = DEFAULT_CONFIDENCE) -> float:
    try:
        confidence = float(value)
    except (TypeError, ValueError):
        return float(default)

    if confidence < 0:
        return 0.0
    if confidence > 1:
        return 1.0
    return confidence


def normalize_triage(payload: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Return canonical triage payload with safe defaults."""
    payload = payload or {}

    urgency = normalize_urgency(payload.get("urgency"))
    reasons = ensure_list(payload.get("reasons"))
    actions = ensure_list(payload.get("actions"))
    specialist = normalize_specialist(payload.get("specialist"))
    confidence = normalize_confidence(payload.get("confidence"))

    if not reasons:
        reasons = ["Clinical details were limited; conservative triage applied."]

    if not actions:
        actions = ["Seek in-person medical assessment if symptoms persist or worsen."]

    return {
        "urgency": urgency,
        "reasons": reasons,
        "actions": actions,
        "specialist": specialist,
        "confidence": confidence,
    }


def normalize_and_validate_local_triage(payload: Optional[Dict[str, Any]]) -> Tuple[Dict[str, Any], bool]:
    """
    Normalize local model output and determine if it is structurally valid.

    Valid local output requires all canonical fields to be explicitly present
    and parseable from the local payload.
    """
    normalized = normalize_triage(payload)

    if not isinstance(payload, dict):
        return normalized, False

    raw_urgency = payload.get("urgency")
    raw_reasons = payload.get("reasons")
    raw_actions = payload.get("actions")
    raw_specialist = payload.get("specialist")
    raw_confidence = payload.get("confidence")

    reasons_ok = len(ensure_list(raw_reasons)) > 0
    actions_ok = len(ensure_list(raw_actions)) > 0
    specialist_ok = bool(str(raw_specialist or "").strip())

    confidence_ok = True
    try:
        float(raw_confidence)
    except (TypeError, ValueError):
        confidence_ok = False

    urgency_ok = parse_urgency(raw_urgency) is not None

    is_valid = urgency_ok and reasons_ok and actions_ok and specialist_ok and confidence_ok
    return normalized, is_valid


def safety_floor(emergency_payload: Optional[Dict[str, Any]]) -> str:
    """
    The lowest urgency the rules and vital signs allow.

    `safety_floor` in the payload is used when present, because the rules call a
    patient "standard" simply when nothing matched, which is no evidence either
    way. If the rules could not run at all, "low" is not allowed.
    """
    if not emergency_payload:
        return UNKNOWN_URGENCY
    return normalize_urgency(emergency_payload.get("safety_floor") or emergency_payload.get("urgency"))


def select_offline_first_triage(
    local_payload: Optional[Dict[str, Any]],
    emergency_payload: Optional[Dict[str, Any]],
    confidence_threshold: float,
) -> Tuple[Dict[str, Any], str]:
    """
    Combine the local model with the rules: final = max(model, safety floor).

    1) "local_gemma": the model is valid and confident, and at least as severe
       as the rules require. The model may raise urgency.
    2) "safety_escalation": the rules or vital signs demand more than the model
       said. The model may never lower urgency, however confident it is.
    3) "emergency_fallback": the model is missing, invalid or unsure.
    """
    normalized_emergency = normalize_triage(emergency_payload)
    normalized_local, local_valid = normalize_and_validate_local_triage(local_payload)

    if not local_valid or normalized_local["confidence"] < confidence_threshold:
        return normalized_emergency, "emergency_fallback"

    floor = safety_floor(emergency_payload)
    if more_severe(normalized_local["urgency"], floor) == normalized_local["urgency"]:
        return normalized_local, "local_gemma"

    # The model's advice was written for a milder case, so it is not reused.
    escalated = dict(normalized_emergency)
    escalated["urgency"] = floor
    return escalated, "safety_escalation"
