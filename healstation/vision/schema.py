"""What the model may say about a picture, and what is kept of it (IMGX-08).

The reply is a fixed schema of *observations*, *flags* and *quality problems*. Anything outside it is dropped or
mapped to the safest reading; a reply that is not usable at all is no reply (the rules decide, nothing is invented).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

SCHEMA_VERSION = "imaging-observations-1"

FLAGS = ("possible_bleed", "possible_fracture", "possible_pneumothorax", "mass_effect", "other")
QUALITY_ISSUES = ("blurry", "too_dark", "too_bright", "low_resolution", "not_diagnostic", "partial_view")

MAX_OBSERVATIONS = 8
MAX_OBSERVATION_CHARS = 300


@dataclass
class Observation:
    observations: list[str] = field(default_factory=list)
    urgent_flags: list[str] = field(default_factory=list)
    quality_issues: list[str] = field(default_factory=list)
    confidence: float = 0.0

    def as_dict(self) -> dict[str, Any]:
        return {
            "observations": self.observations,
            "urgent_flags": self.urgent_flags,
            "quality_issues": self.quality_issues,
            "confidence": self.confidence,
        }


def _strings(value: Any) -> list[str]:
    items = value if isinstance(value, list) else ([] if value in (None, "") else [value])
    return [" ".join(str(item).split()) for item in items if str(item).strip()]


def check(payload: Any) -> tuple[Observation | None, list[str]]:
    """``(observation, [])`` for a usable reply, ``(None, problems)`` otherwise.

    A flag the schema does not know becomes ``other`` rather than being dropped: an unfamiliar warning is still a
    warning, and it can only raise the urgency.
    """
    if not isinstance(payload, dict):
        return None, ["not_an_object"]
    problems = [key for key in ("observations", "urgent_flags") if key not in payload]
    if problems:
        return None, [f"missing:{key}" for key in problems]
    if not isinstance(payload["observations"], list | str) or not isinstance(payload["urgent_flags"], list | str):
        return None, ["wrong_type"]

    flags: list[str] = []
    for flag in _strings(payload["urgent_flags"]):
        name = flag.strip().lower().replace(" ", "_").replace("-", "_")
        name = name if name in FLAGS else "other"
        if name not in flags:
            flags.append(name)
    texts = [text[:MAX_OBSERVATION_CHARS] for text in _strings(payload["observations"])][:MAX_OBSERVATIONS]
    quality = [q for q in dict.fromkeys(_strings(payload.get("quality_issues"))) if q in QUALITY_ISSUES]
    try:
        confidence = min(1.0, max(0.0, float(payload.get("confidence", 0.0))))
    except (TypeError, ValueError):
        confidence = 0.0
    return Observation(texts, flags, quality, round(confidence, 2)), []


def repair_message(problems: list[str]) -> str:
    return (
        "Your reply could not be used ("
        + ", ".join(problems)
        + "). Reply again with ONLY a JSON object with the keys observations (list of short strings), "
        f"urgent_flags (list, each one of {', '.join(FLAGS)}), quality_issues (list) and confidence (0 to 1)."
    )
