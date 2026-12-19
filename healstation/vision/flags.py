"""From an image flag to an urgency (IMGX-08, INV-2).

A flag can only raise the urgency, and it counts at whatever confidence the model reports: an unfamiliar or
uncertain warning must not be easier to ignore than a confident one. The table is a **draft awaiting clinician
approval** (like ``labs/critical_labs.yaml``); change ``RULES_VERSION`` with it.
"""

from __future__ import annotations

from dataclasses import dataclass

RULES_VERSION = "image-flags-2026.12-draft"

URGENCY_OF_FLAG = {
    "possible_bleed": "high",
    "possible_pneumothorax": "high",
    "mass_effect": "high",
    "possible_fracture": "medium",
    "other": "medium",
}

LABEL = {
    "en": "AI observations — not a diagnosis — requires clinician/radiologist review",
    "hi": "एआई की टिप्पणियाँ — निदान नहीं — चिकित्सक/रेडियोलॉजिस्ट द्वारा समीक्षा आवश्यक",
    "mr": "एआयची निरीक्षणे — निदान नाही — वैद्यकीय अधिकारी/रेडिओलॉजिस्टकडून पुनरावलोकन आवश्यक",
}

FLAG_TEXT = {
    "possible_bleed": {
        "en": "possible bleeding",
        "hi": "रक्तस्राव की संभावना",
        "mr": "रक्तस्रावाची शक्यता",
    },
    "possible_fracture": {
        "en": "possible fracture",
        "hi": "हड्डी टूटने की संभावना",
        "mr": "हाड मोडल्याची शक्यता",
    },
    "possible_pneumothorax": {
        "en": "possible collapsed lung (pneumothorax)",
        "hi": "फेफड़े के सिकुड़ने (न्यूमोथोरैक्स) की संभावना",
        "mr": "फुफ्फुस आकुंचन पावण्याची (न्यूमोथोरॅक्स) शक्यता",
    },
    "mass_effect": {
        "en": "possible pressure from a mass or swelling (mass effect)",
        "hi": "किसी गांठ या सूजन के दबाव की संभावना",
        "mr": "गाठ किंवा सुजेमुळे दाब येण्याची शक्यता",
    },
    "other": {
        "en": "a finding the AI could not name that needs review",
        "hi": "एआई द्वारा बताई गई एक बात जिसकी समीक्षा ज़रूरी है",
        "mr": "एआयने सुचवलेली एक बाब जिचे पुनरावलोकन आवश्यक आहे",
    },
}


def label(language: str) -> str:
    return LABEL.get(language, LABEL["en"])


def flag_text(flag: str, language: str) -> str:
    return FLAG_TEXT.get(flag, FLAG_TEXT["other"]).get(language, FLAG_TEXT["other"]["en"])


@dataclass(frozen=True)
class Escalation:
    """One warning on a picture, in the form the safety rules take (like ``labs.critical.Finding``)."""

    flag: str
    source: str  # image:<attachment id> or dicom:<series id>

    @property
    def urgency(self) -> str:
        return URGENCY_OF_FLAG.get(self.flag, "medium")

    def reason(self, language: str) -> str:
        return f"{flag_text(self.flag, language)} ({label(language)})"
