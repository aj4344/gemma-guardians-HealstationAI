"""A short, plain statement of what a report says, for the clinician (PDF-05) and its age (PDF-06).

Deterministic: it only re-arranges values already extracted, in the printed spelling, so a number in the
summary is always a number in the report. Abnormal results come first. The text stays within WORD_LIMIT words.
"""

from __future__ import annotations

from datetime import date

from healstation.labs.catalogue import name_in
from healstation.triage.localization import normalize_language

WORD_LIMIT = 120

_TEXT = {
    "en": {
        "report": "Lab report",
        "dated": "dated {date}",
        "undated": "date not found",
        "abnormal": "Abnormal:",
        "normal": "Within range:",
        "unknown": "Not compared with a range:",
        "high": "high",
        "low": "low",
        "abnormal_flag": "abnormal",
        "ref": "range {range}",
        "check": "check the number, scan unclear",
        "assumed": "unit assumed",
        "more": "and {n} more",
        "none": "No known lab values could be read from this report.",
        "old": "Old result ({days} days) — confirm with a current test.",
        "skipped": "{n} line(s) could not be read reliably.",
    },
    "hi": {
        "report": "प्रयोगशाला रिपोर्ट",
        "dated": "दिनांक {date}",
        "undated": "दिनांक नहीं मिली",
        "abnormal": "असामान्य:",
        "normal": "सामान्य सीमा में:",
        "unknown": "सीमा से तुलना नहीं हुई:",
        "high": "अधिक",
        "low": "कम",
        "abnormal_flag": "असामान्य",
        "ref": "सीमा {range}",
        "check": "संख्या जांचें, स्कैन अस्पष्ट",
        "assumed": "इकाई अनुमानित",
        "more": "और {n} अन्य",
        "none": "इस रिपोर्ट से कोई ज्ञात लैब मान नहीं पढ़ा जा सका।",
        "old": "पुरानी रिपोर्ट ({days} दिन) — नई जांच से पुष्टि करें।",
        "skipped": "{n} पंक्ति(यां) भरोसे से नहीं पढ़ी जा सकीं।",
    },
    "mr": {
        "report": "प्रयोगशाळा अहवाल",
        "dated": "दिनांक {date}",
        "undated": "दिनांक सापडली नाही",
        "abnormal": "असामान्य:",
        "normal": "सामान्य मर्यादेत:",
        "unknown": "मर्यादेशी तुलना झाली नाही:",
        "high": "जास्त",
        "low": "कमी",
        "abnormal_flag": "असामान्य",
        "ref": "मर्यादा {range}",
        "check": "संख्या तपासा, स्कॅन अस्पष्ट",
        "assumed": "एकक गृहीत",
        "more": "आणखी {n}",
        "none": "या अहवालातून कोणतेही ज्ञात लॅब मूल्य वाचता आले नाही.",
        "old": "जुना अहवाल ({days} दिवस) — नवीन तपासणीने खात्री करा.",
        "skipped": "{n} ओळ(ी) विश्वासाने वाचता आल्या नाहीत.",
    },
}


def age_days(report_date: str | None, today: date | None = None) -> int | None:
    if not report_date:
        return None
    try:
        return ((today or date.today()) - date.fromisoformat(report_date)).days
    except ValueError:
        return None


def is_old(report_date: str | None, max_age_days: int, today: date | None = None) -> bool:
    """PDF-06: an old result is shown as such and cannot, on its own, force a HIGH."""
    days = age_days(report_date, today)
    return days is not None and days > max_age_days


def _entry(result: dict, language: str, words: dict[str, str]) -> str:
    name = name_in(result["key"], language)
    text = f"{name} {result['value_text']}"
    if result.get("qualifier"):
        text = f"{name} {result['qualifier']}{result['value_text']}"
    if result.get("unit"):
        text += f" {result['unit']}"
    notes = []
    flag = result.get("flag")
    if flag in {"high", "low"}:
        notes.append(words[flag])
    elif flag == "abnormal":
        notes.append(words["abnormal_flag"])
    if result.get("ref_text"):
        notes.append(words["ref"].format(range=result["ref_text"]))
    if result.get("critical"):
        notes.append("⚠")
    if result.get("verify"):
        notes.append(words["check"])
    if result.get("unit_assumed"):
        notes.append(words["assumed"])
    return f"{text} ({', '.join(notes)})" if notes else text


def build_summary(
    report: dict, language: str, max_age_days: int, *, pages: int | None = None, today: date | None = None
) -> dict:
    """``report`` is a stored lab table (``LabReport.as_dict()``); results may carry a ``critical`` flag."""
    language = normalize_language(language)
    words = _TEXT[language]
    results = report.get("results", [])
    days = age_days(report.get("report_date"), today)
    old = is_old(report.get("report_date"), max_age_days, today)

    head = (
        words["report"]
        + " "
        + (words["dated"].format(date=report["report_date"]) if report.get("report_date") else words["undated"])
    )
    if pages:
        head += f", {pages}p"
    parts = [head + "."]
    if not results:
        parts.append(words["none"])
    else:
        abnormal = [r for r in results if r.get("flag") in {"high", "low", "abnormal"} or r.get("critical")]
        unknown = [r for r in results if r not in abnormal and r.get("flag") is None]
        normal = [r for r in results if r not in abnormal and r not in unknown]
        abnormal.sort(key=lambda r: (not r.get("critical"), r["key"]))
        groups = [(words["abnormal"], abnormal), (words["unknown"], unknown), (words["normal"], normal)]
        budget = WORD_LIMIT - sum(len(p.split()) for p in parts) - 14  # room for the notes added below
        shown_total = listed = 0
        total = len(results)
        for label, group in groups:
            if not group:
                continue
            entries = []
            for result in group:
                text = _entry(result, language, words)
                cost = len(text.split()) + (len(label.split()) if not entries else 0)
                if cost > budget:
                    break
                entries.append(text)
                budget -= cost
            if entries:
                parts.append(label + " " + "; ".join(entries) + ".")
                shown_total += len(entries)
            listed += len(group)
            if len(entries) < len(group):
                break
        if shown_total < total:
            parts.append(words["more"].format(n=total - shown_total) + ".")
    if old:
        parts.append(words["old"].format(days=days))
    if report.get("skipped"):
        parts.append(words["skipped"].format(n=report["skipped"]))
    text = " ".join(parts)
    return {
        "text": text,
        "words": len(text.split()),
        "report_date": report.get("report_date"),
        "age_days": days,
        "old_result": old,
        "abnormal": sum(1 for r in results if r.get("flag") in {"high", "low", "abnormal"}),
        "values": len(results),
    }
