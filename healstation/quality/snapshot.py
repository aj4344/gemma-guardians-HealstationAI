"""What a problem report keeps (QA-04): the inputs and the outputs, with nothing that names a person.

The snapshot is built from a whitelist, so a field added to an assessment later is not stored by accident. It has
no case id, assessment id, pseudonym, exact age, area, ABHA number, file name, facility or user. Sources such as
``report:<id>:p1`` are reduced to ``report:p1`` so a reference cannot be followed back to a stored attachment.
"""

from __future__ import annotations

from typing import Any

from healstation.quality.deidentify import scrub
from healstation.store.followups import age_band

CATEGORIES = ("urgency_too_low", "urgency_too_high", "reasons_wrong", "language_wrong", "other")
SNAPSHOT_VERSION = 1
NOTE_LIMIT = 500
SYMPTOMS_LIMIT = 4000


def generic_source(source: str) -> str:
    """``report:<id>:p3`` -> ``report:p3``; ``image:<id>`` -> ``image``; ``dicom:<series>`` -> ``scan``."""
    kind, _, rest = source.partition(":")
    if kind == "report":
        page = rest.rpartition(":")[2]
        return f"report:{page}" if page.startswith("p") else "report"
    if kind == "image":
        return "image"
    if kind == "dicom":
        return "scan"
    return source


def _reasons(reasons: list | None, known: list[str | None]) -> list[dict[str, Any]]:
    cleaned = []
    for reason in reasons or []:
        item = {"text": reason} if isinstance(reason, str) else reason
        cleaned.append(
            {
                "text": scrub(item.get("text"), known, 500),
                "sources": [generic_source(str(s)) for s in item.get("sources") or []],
            }
        )
    return cleaned


def build(
    *,
    category: str,
    note: str | None,
    symptoms: str,
    case: dict[str, Any],
    assessment: dict[str, Any],
) -> dict[str, Any]:
    """``case``: age, sex, language and the identifiers to strip (pseudonym, area, abha_number).
    ``assessment``: one entry of ``AssessmentStore.list`` (fast_path, result, vitals)."""
    known = [case.get("pseudonym"), case.get("area"), case.get("abha_number")]
    result = assessment.get("result") or {}
    fast = assessment.get("fast_path") or {}
    return {
        "version": SNAPSHOT_VERSION,
        "category": category,
        "note": scrub(note, known, NOTE_LIMIT),
        "inputs": {
            "symptoms": scrub(symptoms, known, SYMPTOMS_LIMIT),
            "language": case.get("language"),
            "age_band": age_band(case.get("age")),
            "sex": case.get("sex") or "unknown",
            "vitals": {k: v for k, v in (assessment.get("vitals") or {}).items() if isinstance(v, (int, float))},
        },
        "outputs": {
            "urgency": result.get("urgency") or assessment.get("urgency"),
            "fast_path": {"urgency": fast.get("urgency"), "rules_fired": list(fast.get("rules_fired") or [])},
            "fast_path_urgency": result.get("fast_path_urgency"),
            "triage_source": result.get("triage_source"),
            "model_status": result.get("model_status"),
            "model_state": result.get("model_state"),
            "confidence": result.get("confidence"),
            "specialist": result.get("specialist"),
            "reasons": _reasons(result.get("reasons") or fast.get("reasons"), known),
            "actions": [scrub(a, known, 300) for a in result.get("actions") or []],
            "conflicts": [
                {
                    "kind": c.get("kind"),
                    "between": [generic_source(str(s)) for s in c.get("between") or []],
                    "used_urgency": c.get("used_urgency"),
                }
                for c in result.get("conflicts") or []
            ],
            "doctor_response": scrub(result.get("doctor_response"), known, 3000),
            "context_truncated": list(result.get("context_truncated") or []),
            "ended": result.get("ended"),
        },
        "versions": result.get("versions") or {},
    }
