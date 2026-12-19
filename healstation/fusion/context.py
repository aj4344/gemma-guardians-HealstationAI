"""The clinical context of one assessment (FUS-01) and the budget that bounds what the model is shown (RES-08).

Every item is tagged with its source — ``typed``, ``transcript``, ``vitals``, ``report:<id>:p<n>`` — so a reason
can cite it. The deterministic rules see everything; the model only sees what fits its context window, and
what was left out is recorded rather than silently lost.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from healstation.labs.catalogue import name_in
from healstation.labs.summary import build_summary
from healstation.triage.localization import normalize_language

# Lowest number is dropped last. Symptoms, vitals and the safety findings are never dropped.
PRIORITY = {"safety": 0, "symptoms": 1, "vitals": 2, "labs_abnormal": 3, "documents": 4, "images": 5, "labs_normal": 6}
MAX_LAB_LINES = 40


def estimate_tokens(text: str) -> int:
    """A deliberately high estimate: Devanagari costs about a token per character, Latin about three characters."""
    devanagari = sum(1 for ch in text if "ऀ" <= ch <= "ॿ")
    return math.ceil((len(text) - devanagari) / 3 + devanagari)


@dataclass
class Item:
    kind: str
    text: str
    sources: list[str]
    required: bool = False

    @property
    def tokens(self) -> int:
        return estimate_tokens(self.text)


@dataclass
class ClinicalContext:
    language: str
    age: int | None = None
    sex: str | None = None
    items: list[Item] = field(default_factory=list)

    def add(self, kind: str, text: str, sources: list[str], required: bool = False) -> None:
        if text.strip():
            self.items.append(Item(kind, text.strip(), sources, required))

    def of(self, kind: str) -> list[Item]:
        return [item for item in self.items if item.kind == kind]

    def sources(self) -> list[str]:
        seen: dict[str, None] = {}
        for item in self.items:
            seen.update(dict.fromkeys(item.sources))
        return list(seen)

    def attachments(self) -> list[Item]:
        """What the model is told beyond the typed symptoms and vitals."""
        return [item for item in self.items if item.kind not in {"symptoms", "vitals"}]


def _lab_line(result: dict, language: str) -> str:
    text = f"{name_in(result['key'], language)} {result['value_text']}"
    if result.get("unit"):
        text += f" {result['unit']}"
    notes = [result["flag"]] if result.get("flag") in {"high", "low", "abnormal"} else []
    if result.get("ref_text"):
        notes.append(f"range {result['ref_text']}")
    if result.get("critical"):
        notes.insert(0, "CRITICAL")
    return f"{text} ({', '.join(notes)})" if notes else text


def picture_note(note: dict) -> str:
    """What the picture-reading step said about one picture, marked as an unverified AI observation (INV-10)."""
    parts = list(note.get("observations") or [])
    if note.get("urgent_flags"):
        parts.append("AI warning flags: " + ", ".join(note["urgent_flags"]))
    return "AI observation of a picture (unverified, not a diagnosis): " + "; ".join(parts) if parts else ""


def build_context(
    *,
    symptoms: str,
    symptom_sources: list[str],
    vitals_text: str,
    language: str,
    age: int | None,
    sex: str | None,
    fast_path: dict,
    reports: list[dict],
    max_age_days: int,
    picture_notes: list[dict] | None = None,
) -> ClinicalContext:
    language = normalize_language(language)
    context = ClinicalContext(language, age, sex)
    context.add("symptoms", symptoms, list(symptom_sources) or ["typed"], required=True)
    context.add("vitals", vitals_text, ["vitals"], required=True)
    for reason in fast_path.get("reasons") or []:
        context.add("safety", reason["text"], reason["sources"], required=True)

    abnormal, normal = [], []
    for report in reports:
        for result in report.get("results", []):
            row = (report["attachment_id"], result)
            flagged = result.get("critical") or result.get("flag") in {"high", "low", "abnormal"}
            (abnormal if flagged else normal).append(row)
    abnormal.sort(key=lambda row: not row[1].get("critical"))  # critical results first, then in report order
    for attachment_id, result in abnormal[:MAX_LAB_LINES]:
        context.add("labs_abnormal", _lab_line(result, language), [f"report:{attachment_id}:p{result['page']}"])
    for report in reports:
        summary = build_summary(report, language, max_age_days, pages=report.get("pages"))
        context.add("documents", summary["text"], [f"report:{report['attachment_id']}"])
    for note in picture_notes or []:
        context.add("images", picture_note(note), [note["source"]])
    if normal:
        lines = [_lab_line(result, language) for _id, result in normal[:MAX_LAB_LINES]]
        context.add("labs_normal", "Within range: " + "; ".join(lines), sorted({f"report:{i}" for i, _ in normal}))
    return context


def fit(context: ClinicalContext, budget_tokens: int) -> tuple[list[Item], list[dict[str, Any]]]:
    """The attachment items that fit ``budget_tokens``, and a record of those that did not.

    Items are taken in priority order; once one does not fit, it and everything of lower priority is left out
    (so an old document never displaces a safety finding, and a small low-priority item never jumps the queue).
    Required items are always kept, even over budget.
    """
    kept, dropped, used, full = [], [], 0, False
    for item in sorted(context.attachments(), key=lambda i: PRIORITY[i.kind]):
        if item.required or (not full and used + item.tokens <= budget_tokens):
            kept.append(item)
            used += item.tokens
        else:
            full = True
            dropped.append({"kind": item.kind, "sources": item.sources, "estimated_tokens": item.tokens})
    return kept, dropped


def render(items: list[Item]) -> str | None:
    """The block of text added to the model prompt, or None when there is nothing to add."""
    if not items:
        return None
    return "\n".join(f"- [{'; '.join(item.sources)}] {item.text}" for item in items)
