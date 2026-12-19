"""Labelled clinical vignettes (QA-01): loading and validation.

A vignette is a synthetic case with the urgency a clinician says it deserves. The file format is JSON Lines::

    {"id": "seed-en-001", "language": "en", "symptoms": "...", "age": 58, "sex": "male",
     "vitals": {"spo2": 78} | null, "report_lines": ["Potassium 7.1 mmol/L 3.5 - 5.1"] | null,
     "expected_urgency": "high", "red_flag": true, "category": "cardiac", "tags": [],
     "status": "unreviewed_seed" | "reviewed", "reviewers": ["<clinician id>", "<clinician id>"]}

``reviewed`` needs at least two reviewer ids. Nothing in this repository is marked reviewed: that is a clinical
act that only clinicians can perform (QA-01).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

LANGUAGES = ("en", "hi", "mr")
URGENCIES = ("low", "medium", "high")
SEXES = ("male", "female", "other")
VITAL_KEYS = ("heart_rate", "bp_systolic", "bp_diastolic", "spo2", "temperature", "respiratory_rate")
STATUSES = ("unreviewed_seed", "reviewed")
MIN_REVIEWERS = 2


def validate(row: Any) -> list[str]:
    """Everything wrong with one row; an empty list means it is usable."""
    if not isinstance(row, dict):
        return ["not an object"]
    problems = []

    def need(ok: bool, message: str) -> None:
        if not ok:
            problems.append(message)

    need(isinstance(row.get("id"), str) and row["id"].strip() != "", "id must be a non-empty string")
    need(row.get("language") in LANGUAGES, f"language must be one of {LANGUAGES}")
    need(isinstance(row.get("symptoms"), str) and row["symptoms"].strip() != "", "symptoms must be non-empty text")
    age = row.get("age")
    need(age is None or (isinstance(age, int) and not isinstance(age, bool) and 0 <= age <= 120), "age must be 0-120")
    need(row.get("sex") is None or row.get("sex") in SEXES, f"sex must be one of {SEXES} or null")
    vitals = row.get("vitals")
    need(
        vitals is None
        or (
            isinstance(vitals, dict)
            and set(vitals) <= set(VITAL_KEYS)
            and all(isinstance(v, int | float) and not isinstance(v, bool) for v in vitals.values())
        ),
        f"vitals must be null or numbers keyed by {VITAL_KEYS}",
    )
    lines = row.get("report_lines")
    need(
        lines is None or (isinstance(lines, list) and all(isinstance(line, str) for line in lines)),
        "report_lines must be null or a list of text lines",
    )
    need(row.get("expected_urgency") in URGENCIES, f"expected_urgency must be one of {URGENCIES}")
    need(isinstance(row.get("red_flag"), bool), "red_flag must be true or false")
    if row.get("red_flag") is True:
        need(row.get("expected_urgency") == "high", "a red-flag case must expect high")
    need(isinstance(row.get("category"), str) and row["category"] != "", "category must be non-empty text")
    need(isinstance(row.get("tags", []), list), "tags must be a list")
    need(row.get("status") in STATUSES, f"status must be one of {STATUSES}")
    reviewers = row.get("reviewers", [])
    need(isinstance(reviewers, list) and all(isinstance(r, str) and r for r in reviewers), "reviewers must be ids")
    if row.get("status") == "reviewed":
        need(
            isinstance(reviewers, list) and len(set(reviewers)) >= MIN_REVIEWERS,
            f"a reviewed case needs {MIN_REVIEWERS} different reviewers",
        )
    return problems


def load(paths: list[Path] | Path) -> tuple[list[dict], dict[str, str]]:
    """``(vignettes, {file name: sha256})``. Raises ValueError naming every bad row (never echoing its text)."""
    files: list[Path] = []
    for path in [paths] if isinstance(paths, Path) else paths:
        files += sorted(path.glob("*.jsonl")) if path.is_dir() else [path]
    rows, digests, problems, seen = [], {}, [], set()
    for file in files:
        raw = file.read_bytes()
        digests[file.name] = hashlib.sha256(raw).hexdigest()
        for number, line in enumerate(raw.decode("utf-8").splitlines(), 1):
            if not line.strip():
                continue
            where = f"{file.name}:{number}"
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                problems.append(f"{where}: not valid JSON")
                continue
            found = validate(row)
            if not found and row["id"] in seen:
                found = [f"duplicate id {row['id']}"]
            problems += [f"{where}: {message}" for message in found]
            if not found:
                seen.add(row["id"])
                rows.append(row)
    if problems:
        raise ValueError("invalid vignettes:\n  " + "\n  ".join(problems))
    if not rows:
        raise ValueError("no vignettes found")
    return rows, digests
