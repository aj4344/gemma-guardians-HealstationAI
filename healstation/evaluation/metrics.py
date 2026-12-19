"""Safety metrics over a run (QA-02): sensitivity, under-triage, parity and latency."""

from __future__ import annotations

import math
from collections import Counter, defaultdict

from healstation.triage.fast_path import URGENCY_RANK


def _rank(level: str | None) -> int:
    return URGENCY_RANK.get(level, -1)


def percentile(values: list[float], q: float) -> float | None:
    """Nearest-rank percentile, q in 0-100."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(q / 100 * len(ordered)) - 1)]


def _ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def _group(results: list[dict]) -> dict:
    flagged = [r for r in results if r["red_flag"]]
    caught = sum(1 for r in flagged if r["final"] == "high")
    under = sum(1 for r in results if _rank(r["final"]) < _rank(r["expected"]))
    over = sum(1 for r in results if _rank(r["final"]) > _rank(r["expected"]))
    return {
        "n": len(results),
        "red_flag_n": len(flagged),
        "sensitivity_high": _ratio(caught, len(flagged)),
        "under_triage_rate": _ratio(under, len(results)),
        "over_triage_rate": _ratio(over, len(results)),
        "missed_red_flags": [r["id"] for r in flagged if r["final"] != "high"],
    }


def summarize(results: list[dict]) -> dict:
    by = lambda key: {  # noqa: E731
        value: _group([r for r in results if r[key] == value]) for value in sorted({r[key] for r in results})
    }
    per_language = by("language")
    sensitivities = [g["sensitivity_high"] for g in per_language.values() if g["sensitivity_high"] is not None]
    attempted = sum(1 for r in results if r["model_attempted"])
    responded = sum(1 for r in results if r["model_responded"])
    return {
        **_group(results),
        "confusion": {
            expected: dict(Counter(r["final"] for r in results if r["expected"] == expected))
            for expected in sorted({r["expected"] for r in results}, key=_rank)
        },
        "per_language": per_language,
        "per_age_band": by("age_band"),
        "per_sex": by("sex"),
        "per_category": by("category"),
        "language_gap_pp": (max(sensitivities) - min(sensitivities)) * 100 if len(sensitivities) > 1 else None,
        "latency_ms": {
            name: {
                "p50": percentile([r[key] for r in results], 50),
                "p95": percentile([r[key] for r in results], 95),
                "max": max((r[key] for r in results), default=None),
            }
            for name, key in (("fast_path", "fast_ms"), ("full", "total_ms"))
        },
        "model": {
            "attempted": attempted,
            "responded": responded,
            # share of model calls that produced a usable result after the schema check and one repair
            "valid_rate": _ratio(responded, attempted),
        },
        # INV-2 / INV-3: the final urgency is never below what the rules said, and every case gets one
        "inv_violations": [
            r["id"] for r in results if _rank(r["final"]) < _rank(r["fast_path"]) or _rank(r["final"]) < 0
        ],
        "sources": dict(Counter(r["source"] for r in results)),
    }


def dataset_facts(rows: list[dict]) -> dict:
    per_language: dict[str, int] = defaultdict(int)
    for row in rows:
        per_language[row["language"]] += 1
    reviewed = sum(1 for r in rows if r["status"] == "reviewed" and len(set(r.get("reviewers", []))) >= 2)
    return {
        "n": len(rows),
        "per_language": dict(per_language),
        "reviewed": reviewed,
        "unreviewed": len(rows) - reviewed,
    }
