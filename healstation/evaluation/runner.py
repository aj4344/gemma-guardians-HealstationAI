"""Run one vignette through the same decision the assessment job makes (QA-02)."""

from __future__ import annotations

import time
from datetime import date
from types import SimpleNamespace

from config import LAB_RESULT_MAX_AGE_DAYS
from healstation.labs import critical, parser
from healstation.triage import fast_path, pipeline

VITAL_NAMES = pipeline.VITAL_NAMES


def age_band(age: int | None) -> str:
    if age is None:
        return "unknown"
    return "child" if age < 12 else "adult" if age < 60 else "older"


def _lab_findings(lines: list[str] | None, today: date | None) -> list:
    if not lines:
        return []
    page = SimpleNamespace(number=1, text="\n".join(lines), source="text", confidence=None)
    report = critical.annotate(parser.parse_report([page], today=today).as_dict())
    return critical.find_critical(report, "vignette", LAB_RESULT_MAX_AGE_DAYS, today)


def run_case(row: dict, *, use_model: bool, today: date | None = None) -> dict:
    """What the pipeline concluded for one vignette. No symptom text is kept in the result."""
    vitals = {name: (row.get("vitals") or {}).get(name) for name in (*VITAL_NAMES, "respiratory_rate")}
    started = time.perf_counter()
    fast = fast_path.evaluate(
        row["symptoms"],
        row["language"],
        vitals,
        lab_findings=_lab_findings(row.get("report_lines"), today),
    )
    fast_ms = (time.perf_counter() - started) * 1000
    outcome = pipeline.assess_symptoms(
        row["symptoms"],
        row["language"],
        age=row.get("age"),
        gender=row.get("sex"),
        **vitals,
        use_model=use_model,
    )
    total_ms = (time.perf_counter() - started) * 1000
    return {
        "id": row["id"],
        "language": row["language"],
        "sex": row.get("sex") or "unknown",
        "age_band": age_band(row.get("age")),
        "category": row["category"],
        "red_flag": row["red_flag"],
        "expected": row["expected_urgency"],
        "fast_path": fast["urgency"],
        "assessment": outcome.triage_data["urgency"],
        # INV-2: the job's final urgency is the highest of the rules and the assessment
        "final": fast_path.max_urgency(fast["urgency"], outcome.triage_data["urgency"]),
        "source": outcome.triage_source,
        "model_attempted": outcome.model_attempted,
        "model_responded": outcome.model_responded,
        "fast_ms": round(fast_ms, 2),
        "total_ms": round(total_ms, 2),
    }
