"""Critical lab values raise urgency to HIGH (PDF-04).

A result at or beyond a limit in ``critical_labs.yaml`` is a safety finding like a red-flag symptom: it is
evaluated without a model, cites its report and page, and can only raise urgency (INV-2). A result from an
old report (``LAB_RESULT_MAX_AGE_DAYS``) raises to MEDIUM only and says so (PDF-06).
"""

from __future__ import annotations

import functools
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import yaml

from healstation.labs.catalogue import name_in
from healstation.labs.summary import age_days, is_old
from healstation.triage.localization import normalize_language

TABLE = Path(__file__).with_name("critical_labs.yaml")

_TEXT = {
    "en": {
        "critical": "{name} {value}{unit} (report p.{page}) — critical",
        "old": "{name} {value}{unit} (report p.{page}, {days} days old) — critical value in an old report; confirm with a current test",
        "assumed": "unit assumed",
        "verify": "scan unclear, check the report",
    },
    "hi": {
        "critical": "{name} {value}{unit} (रिपोर्ट पृ.{page}) — गंभीर",
        "old": "{name} {value}{unit} (रिपोर्ट पृ.{page}, {days} दिन पुरानी) — पुरानी रिपोर्ट में गंभीर मान; नई जांच से पुष्टि करें",
        "assumed": "इकाई अनुमानित",
        "verify": "स्कैन अस्पष्ट, रिपोर्ट देखें",
    },
    "mr": {
        "critical": "{name} {value}{unit} (अहवाल पृ.{page}) — गंभीर",
        "old": "{name} {value}{unit} (अहवाल पृ.{page}, {days} दिवस जुना) — जुन्या अहवालातील गंभीर मूल्य; नवीन तपासणीने खात्री करा",
        "assumed": "एकक गृहीत",
        "verify": "स्कॅन अस्पष्ट, अहवाल पाहा",
    },
}


@functools.cache
def table() -> dict:
    return yaml.safe_load(TABLE.read_text(encoding="utf-8"))


def table_version() -> dict[str, str | None]:
    loaded = table()
    return {"version": loaded["version"], "status": loaded["status"]}


@dataclass(frozen=True)
class Finding:
    key: str
    value_text: str
    unit: str
    direction: str  # "low" | "high"
    page: int
    attachment_id: str
    old_result: bool = False
    age_days: int | None = None
    unit_assumed: bool = False
    verify: bool = False

    @property
    def urgency(self) -> str:
        return "medium" if self.old_result else "high"

    @property
    def source(self) -> str:
        return f"report:{self.attachment_id}:p{self.page}"

    def reason(self, language: str) -> str:
        words = _TEXT[normalize_language(language)]
        text = words["old" if self.old_result else "critical"].format(
            name=name_in(self.key, normalize_language(language)),
            value=self.value_text,
            unit=f" {self.unit}" if self.unit else "",
            page=self.page,
            days=self.age_days,
        )
        notes = [words["assumed"]] if self.unit_assumed else []
        notes += [words["verify"]] if self.verify else []
        return f"{text} ({'; '.join(notes)})" if notes else text


def _direction(result: dict) -> str | None:
    """ "low" or "high" when the result is at or beyond a critical limit, else None."""
    rule = table()["tests"].get(result["key"])
    if not rule:
        return None
    if rule.get("above_report_limit"):
        limit, value = result.get("ref_high"), result.get("value")
        # "< 0.04" means the limit is the printed number; a "<" result is below something and says nothing here.
        if limit is not None and value is not None and result.get("qualifier") != "<" and value > limit:
            return "high"
        return None
    value = result.get("canonical_value")
    if value is None:
        return None
    qualifier = result.get("qualifier")
    low, high = rule.get("low"), rule.get("high")
    # ">500" is at least 500; "<40" is at most 40: only the side the qualifier points to can be concluded.
    if low is not None and value <= low and qualifier != ">":
        return "low"
    if high is not None and value >= high and qualifier != "<":
        return "high"
    return None


def find_critical(report: dict, attachment_id: str, max_age_days: int, today: date | None = None) -> list[Finding]:
    """Critical findings in one stored lab table. Results never get less critical by being repeated."""
    old = is_old(report.get("report_date"), max_age_days, today)
    days = age_days(report.get("report_date"), today)
    findings = []
    for result in report.get("results", []):
        direction = _direction(result)
        if direction:
            findings.append(
                Finding(
                    key=result["key"],
                    value_text=result["value_text"],
                    unit=result.get("unit", ""),
                    direction=direction,
                    page=result["page"],
                    attachment_id=attachment_id,
                    old_result=old,
                    age_days=days,
                    unit_assumed=bool(result.get("unit_assumed")),
                    verify=bool(result.get("verify")),
                )
            )
    return findings


def annotate(report: dict) -> dict:
    """The lab table with ``critical`` set on each result that is at or beyond a limit."""
    for result in report.get("results", []):
        direction = _direction(result)
        result["critical"] = direction is not None
        if direction:
            result["critical_direction"] = direction
    report["critical_labs"] = table_version()
    return report
