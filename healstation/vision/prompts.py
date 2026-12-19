"""Prompts for the picture-reading step (IMGX-08, IMGX-09).

The model is asked to describe and to flag, never to diagnose or to say a picture is normal. The replies are
checked against ``schema`` and shown with the label of INV-10; these prompts are the first line of defence, not
the only one.
"""

from __future__ import annotations

from healstation.vision.schema import FLAGS, QUALITY_ISSUES

PROMPT_VERSION = "imaging-assist-2026.12-1"

_RULES = f"""You help a frontline health worker in India. You are shown ONE picture.
Describe only what is visible. Do not give a diagnosis, a disease name as a fact, a treatment or a prognosis.
Never say the picture is normal, healthy or "no abnormality": you cannot rule things out from one picture.
If you are unsure, say so and give a low confidence. If the picture is unclear, name the quality problem.

Reply with ONLY one JSON object:
{{"observations": ["short plain sentence", ...],
 "urgent_flags": [zero or more of: {", ".join(FLAGS)}],
 "quality_issues": [zero or more of: {", ".join(QUALITY_ISSUES)}],
 "confidence": number from 0 to 1}}
Use an urgent flag only for a finding that, if real, would need a clinician at once. "other" means something
worrying that fits none of the others. Keep every observation under 25 words; give at most six."""

SCAN_SYSTEM_PROMPT = (
    "The picture is one image from a CT or X-ray study that has already had patient identity removed. "
    "Look for: bleeding or blood collections, a fracture, air outside the lung (collapsed lung), and signs that "
    "a mass or swelling is pressing on its surroundings. Say which part of the image you mean.\n\n" + _RULES
)

PHOTO_SYSTEM_PROMPT = (
    "The picture is a photograph of a patient taken on a phone: a wound, burn, rash, swelling, eye or similar. "
    "Describe its size and place if you can, the colour, any discharge, spreading redness, exposed deep tissue or "
    "heavy bleeding, and anything that suggests infection or a deep injury. Mention if the photo does not show "
    "the area well.\n\n" + _RULES
)


def system_prompt(kind: str) -> str:
    return SCAN_SYSTEM_PROMPT if kind == "scan" else PHOTO_SYSTEM_PROMPT


def user_prompt(kind: str, facts: dict) -> str:
    """The question for one picture. ``facts`` holds only technical attributes (modality, body part)."""
    if kind == "scan":
        parts = [f"{name}: {facts[name]}" for name in ("modality", "body_part") if facts.get(name)]
        header = "Study details — " + "; ".join(parts) + "." if parts else "Study details are not available."
        return f"{header} Describe this image."
    return "Describe what this photograph shows."
