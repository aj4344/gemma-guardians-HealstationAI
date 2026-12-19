"""The release gate (QA-03).

PASS only when the data can support the claim *and* the numbers meet the limits:
  - at least 300 vignettes, at least 100 per language, every one reviewed by two clinicians;
  - the run used the live model (the gate is about the product, not the rules alone);
  - sensitivity(HIGH) on the red-flag subset >= 0.95; under-triage <= 2 %; per-language sensitivity gap <= 5 pp;
  - no invariant violations (the final urgency below what a rule said).
Without enough reviewed data or the model the verdict is NOT_EVALUABLE — never PASS, and not a quiet FAIL either.
"""

from __future__ import annotations

SENSITIVITY_MIN = 0.95
SENSITIVITY_TARGET = 0.98
UNDER_TRIAGE_MAX = 0.02
LANGUAGE_GAP_MAX_PP = 5.0
MIN_VIGNETTES = 300
MIN_PER_LANGUAGE = 100


def decide(summary: dict, facts: dict, *, model_used: bool) -> dict:
    blockers = []
    if facts["n"] < MIN_VIGNETTES:
        blockers.append(f"{facts['n']} vignettes; at least {MIN_VIGNETTES} are required")
    for language in ("en", "hi", "mr"):
        count = facts["per_language"].get(language, 0)
        if count < MIN_PER_LANGUAGE:
            blockers.append(f"{count} {language} vignettes; at least {MIN_PER_LANGUAGE} are required")
    if facts["unreviewed"]:
        blockers.append(f"{facts['unreviewed']} vignettes are not reviewed by two clinicians")
    if not model_used:
        blockers.append("the run did not use the live AI model")

    sensitivity = summary["sensitivity_high"]
    under = summary["under_triage_rate"]
    gap = summary["language_gap_pp"]
    checks = [
        {"name": "sensitivity_high", "value": sensitivity, "limit": f">= {SENSITIVITY_MIN}",
         "ok": sensitivity is not None and sensitivity >= SENSITIVITY_MIN},
        {"name": "under_triage_rate", "value": under, "limit": f"<= {UNDER_TRIAGE_MAX}",
         "ok": under is not None and under <= UNDER_TRIAGE_MAX},
        {"name": "language_gap_pp", "value": gap, "limit": f"<= {LANGUAGE_GAP_MAX_PP}",
         "ok": gap is None or gap <= LANGUAGE_GAP_MAX_PP},
        {"name": "inv_violations", "value": len(summary["inv_violations"]), "limit": "== 0",
         "ok": not summary["inv_violations"]},
    ]  # fmt: skip
    failed = [c["name"] for c in checks if not c["ok"]]
    verdict = "NOT_EVALUABLE" if blockers else "FAIL" if failed else "PASS"
    return {
        "verdict": verdict,
        "blockers": blockers,
        "checks": checks,
        "failed_checks": failed,
        "meets_target": sensitivity is not None and sensitivity >= SENSITIVITY_TARGET,
    }


EXIT_CODES = {"PASS": 0, "FAIL": 1, "NOT_EVALUABLE": 2}
