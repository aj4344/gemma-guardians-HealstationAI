"""Load the first-aid guides and choose which to suggest for an assessment (CASE-05).

The guides are fixed text in ``first_aid.yaml``; nothing here is generated, and nothing patient-specific is
stored or sent. Which guides to suggest comes only from the categories the safety rules matched (INV-1): a rule
that saw "snake" suggests the snakebite guide. Suggestions follow a HIGH result only. The text is a DRAFT until
a clinician is recorded in the file (see its header); every response says so while it is.
"""

from __future__ import annotations

import functools
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import yaml

from healstation.triage.localization import normalize_language

TABLE = Path(__file__).with_name("first_aid.yaml")
MAX_SUGGESTED = 3

# Safety-rule category -> guide. `self_harm` is deliberately absent: the emergency block already says not to leave
# the person alone and gives the helpline, and lay first aid for it is not a checklist.
CATEGORY_TO_GUIDE: dict[str, str] = {
    "cardiac": "cardiac",
    "stroke": "stroke",
    "breathing_distress": "breathing",
    "severe_bleeding": "bleeding",
    "trauma": "injury",
    "unconscious": "unconscious",
    "seizure": "seizure",
    "anaphylaxis": "anaphylaxis",
    "snakebite": "snakebite",
    "ingestion": "poisoning",
    "exposure": "poisoning",
    "inhalation": "poisoning",
}

# The emergency types the PRD names (CASE-05). Guides for the rest exist because the rules can name them.
PRD_TYPES = (
    "cardiac",
    "stroke",
    "bleeding",
    "burns",
    "poisoning",
    "snakebite",
    "seizure",
    "choking",
    "drowning",
    "heat_stroke",
    "childbirth",
)


@functools.cache
def table() -> dict[str, Any]:
    return yaml.safe_load(TABLE.read_text(encoding="utf-8"))


def meta() -> dict[str, Any]:
    loaded = table()
    return {
        "version": loaded["version"],
        "status": loaded["status"],
        "reviewed_by": loaded.get("reviewed_by"),
        "reviewed_on": str(loaded["reviewed_on"]) if loaded.get("reviewed_on") else None,
        "reviewed": loaded["status"] == "reviewed" and bool(loaded.get("reviewed_by")),
    }


def guide_ids() -> list[str]:
    return list(table()["types"])


def guide(guide_id: str, language: str | None) -> dict[str, Any]:
    """One guide in one language. Raises ``KeyError`` for an unknown id."""
    entry = table()["types"][guide_id]
    lang = normalize_language(language)
    return {
        "id": guide_id,
        "title": entry["title"][lang],
        "steps": list(entry["steps"][lang]),
        "avoid": list(entry["avoid"][lang]),
    }


def all_guides(language: str | None) -> list[dict[str, Any]]:
    return [guide(guide_id, language) for guide_id in guide_ids()]


def suggest(categories: Iterable[str]) -> list[str]:
    """Guide ids for the categories the safety rules matched, in the order matched, without repeats."""
    chosen: list[str] = []
    for category in categories:
        guide_id = CATEGORY_TO_GUIDE.get(category)
        if guide_id is not None and guide_id not in chosen:
            chosen.append(guide_id)
    return chosen[:MAX_SUGGESTED]


def categories_in(assessment: dict[str, Any]) -> list[str]:
    """The safety-rule categories an assessment record carries (fast path first, then the full result)."""
    found: list[str] = []
    for part in (assessment.get("fast_path"), assessment.get("result")):
        block = (part or {}).get("emergency_action_block") or {}
        for category in block.get("matched_categories") or []:
            if isinstance(category, str) and category not in found:
                found.append(category)
    return found


def suggestions_for(assessment: dict[str, Any]) -> tuple[str | None, list[str]]:
    """``(urgency, guide ids)``: guides are suggested only when the final urgency is HIGH."""
    from healstation.triage.fast_path import max_urgency

    fast = assessment.get("fast_path") or {}
    result = assessment.get("result") or {}
    urgency = max_urgency(assessment.get("urgency"), fast.get("urgency"), result.get("urgency"))
    if urgency != "high":
        return urgency, []
    return urgency, suggest(categories_in(assessment))
