"""Scoring the picture-reading step against labelled studies (QA-05).

QA-05 requires, before ``ENABLE_IMAGING_ASSIST`` is turned on anywhere: at least 200 de-identified, labelled
studies for each supported finding, the sensitivity and specificity of every ``urgent_flag``, and a sign-off by the
product owner and a clinician. This module does the arithmetic and reports honestly how much evidence there is;
it sets no pass mark, because that is the clinicians' decision (it is recorded in the sign-off, not in code).
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from healstation.vision.schema import FLAGS

MIN_STUDIES_PER_FINDING = 200  # PRD QA-05
SIGNOFF = Path(__file__).resolve().parents[2] / "eval" / "imaging" / "signoff.json"
SIGNOFF_FIELDS = ("product_owner", "clinician", "report", "date")


def wilson(successes: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    """The 95 % Wilson interval for a proportion (none for an empty denominator)."""
    if n == 0:
        return None
    p = successes / n
    denominator = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denominator
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denominator
    return round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)


def _rate(successes: int, n: int) -> dict:
    return {"value": round(successes / n, 4) if n else None, "n": n, "ci95": wilson(successes, n)}


def score(rows: list[dict]) -> dict:
    """``rows``: ``{"study": id, "truth": [flags a clinician found], "predicted": [flags the model raised]}``.

    A study with no flags in ``truth`` and none predicted is a true negative for every finding, so negatives count.
    """
    report: dict = {"studies": len(rows), "findings": {}}
    for flag in FLAGS:
        positives = [r for r in rows if flag in r["truth"]]
        negatives = [r for r in rows if flag not in r["truth"]]
        caught = sum(1 for r in positives if flag in r["predicted"])
        clear = sum(1 for r in negatives if flag not in r["predicted"])
        report["findings"][flag] = {
            "positives": len(positives),
            "negatives": len(negatives),
            "sensitivity": _rate(caught, len(positives)),
            "specificity": _rate(clear, len(negatives)),
            "missed": sorted(r["study"] for r in positives if flag not in r["predicted"]),
            "enough_studies": len(rows) >= MIN_STUDIES_PER_FINDING and len(positives) > 0,
        }
    report["enough_evidence"] = all(item["enough_studies"] for item in report["findings"].values() if item["positives"])
    return report


def signoff_recorded(path: Path = SIGNOFF) -> bool:
    """True once the validation report has been signed off by the product owner and a clinician (QA-05)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and all(str(data.get(field, "")).strip() for field in SIGNOFF_FIELDS)
