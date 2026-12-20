"""Emergency fast path (RES-01, INV-1).

Deterministic safety rules only — no model, no queue — so the answer is back
in milliseconds whatever else the device is doing. The full assessment runs
afterwards as a job and can only raise this result (INV-2).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from healstation.triage import guardrails, toxin, vitals
from healstation.triage.localization import localize_history_reason, normalize_language

_NO_RULE_MESSAGE = {
    "en": "The safety rules found no emergency warning signs. The full assessment is still running — "
    "do not treat this as low urgency.",
    "hi": "सुरक्षा नियमों में कोई आपातकालीन चेतावनी संकेत नहीं मिला। पूरा आकलन अभी चल रहा है — इसे कम तात्कालिकता न समझें।",
    "mr": "सुरक्षा नियमांना कोणतेही आपत्कालीन धोक्याचे लक्षण आढळले नाही. पूर्ण मूल्यांकन अजून चालू आहे — याला कमी तातडीचे समजू नका.",
}

URGENCY_RANK = {None: -1, "low": 0, "medium": 1, "high": 2}


def max_urgency(*levels: str | None) -> str | None:
    """INV-2: the final urgency is the highest any source reported."""
    return max(levels, key=lambda level: URGENCY_RANK.get(level, -1)) if levels else None


def evaluate(
    symptoms: str,
    language: str,
    vital_signs: dict[str, Any] | None = None,
    lab_findings: list | None = None,
    symptom_sources: Sequence[str] = ("typed",),
    image_findings: list | None = None,
) -> dict[str, Any]:
    """The deterministic safety rules over everything known so far.

    ``lab_findings``: critical results already read from the case's reports (``labs.critical.Finding``).
    ``image_findings``: warnings the AI raised on a photo or scan (``vision.flags.Escalation``); only present when
    the imaging assist is on. Each can raise the result and is labelled as an AI observation (INV-2, INV-10).
    ``symptom_sources``: where the symptom text came from (``typed`` and/or ``transcript``); each reason
    cites the source it was derived from (FUS-03).
    """
    language = normalize_language(language)
    vital_signs = {k: v for k, v in (vital_signs or {}).items() if v is not None}
    sources = list(symptom_sources) or ["typed"]
    rules_fired: list[str] = []
    reasons: list[dict[str, Any]] = []
    block = None

    def cite(texts: Sequence[str], cited: Sequence[str]) -> None:
        reasons.extend({"text": text, "sources": list(cited)} for text in texts)

    toxin_flag = toxin.evaluate_toxin_fast_lane(symptoms)
    if toxin_flag["apply_fast_lane"]:
        rules_fired.append("toxin_fast_lane")
        cite(toxin.build_toxin_fast_lane_triage(toxin_flag, language)["reasons"], sources)
        block = toxin.build_toxin_emergency_action_block(toxin_flag, language)

    red_flag = guardrails.evaluate_red_flag_guardrail(symptoms)
    if red_flag["apply_guardrail"]:
        rules_fired.append("red_flag_guardrail")
        cite(guardrails.build_guardrail_triage(red_flag, language)["reasons"], sources)
        block = block or guardrails.build_emergency_action_block(red_flag, language)

    vital_findings = vitals.critical_vital_findings(**vital_signs, language=language)
    if vital_findings:
        rules_fired.append("critical_vitals")
        cite(vital_findings, ["vitals"])
        if block is None:
            flag = {"apply_guardrail": True, "matched_categories": ["critical_vitals"], "confidence": 0.95}
            block = guardrails.build_emergency_action_block(flag, language)
            block["type"] = "critical_vitals"

    urgency = "high" if rules_fired else None
    if red_flag.get("history_hit") and not red_flag["apply_guardrail"]:
        # FUS-05: only remote or family history was mentioned. Not an emergency now, never "low" (INV-3).
        rules_fired.append("red_flag_history")
        urgency = max_urgency(urgency, "medium")
        reason = localize_history_reason(red_flag, language)
        if reason:
            cite([reason], sources)
    if lab_findings:
        # PDF-04 / PDF-06: a critical value in a current report is HIGH; in an old report it is MEDIUM.
        current = [f for f in lab_findings if not f.old_result]
        rules_fired.append("critical_labs" if current else "old_critical_labs")
        urgency = max_urgency(urgency, "high" if current else "medium")
        for finding in current or lab_findings:
            cite([finding.reason(language)], [finding.source])
        if current and block is None:
            flag = {"apply_guardrail": True, "matched_categories": ["critical_labs"], "confidence": 0.95}
            block = guardrails.build_emergency_action_block(flag, language)
            block["type"] = "critical_labs"

    if image_findings:
        # IMGX-08: an AI warning on a picture raises the result (HIGH or MEDIUM by flag) and never lowers it.
        rules_fired.append("image_assist")
        urgency = max_urgency(urgency, *(f.urgency for f in image_findings))
        for finding in image_findings:
            cite([finding.reason(language)], [finding.source])
        if block is None and any(f.urgency == "high" for f in image_findings):
            flag = {"apply_guardrail": True, "matched_categories": ["image_assist"], "confidence": 0.7}
            block = guardrails.build_emergency_action_block(flag, language)
            block["type"] = "image_assist"

    result: dict[str, Any] = {
        "urgency": urgency,
        "rules_fired": rules_fired,
        "reasons": reasons,
        "emergency_action_block": block,
    }
    if not rules_fired:
        # INV-3: no rule fired is not an assessment, and is never shown as "low".
        result["status"] = "no_emergency_rule_triggered"
        result["message_localized"] = _NO_RULE_MESSAGE[language]
    return result
