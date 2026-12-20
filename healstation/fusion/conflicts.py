"""Conflicts between what was said and what was measured (FUS-04).

A worker who types "just a mild cold" while the pulse oximeter reads 78 %, or a report holds a critical potassium,
has given the assessment two stories. Neither is thrown away. The result is the higher urgency (INV-2), and this
module records *which* two sources disagreed so the clinician can see it and decide whom to believe.

A conflict is only raised against text that is *explicitly* mild or says nothing is wrong ("mild", "feeling fine",
"हल्का", "ठीक हूं"). Text that merely does not mention a problem is not a contradiction of a measurement, and
flagging every such case would teach people to ignore the notice.

Pure functions, no I/O. The Hindi and Marathi wording is a draft for native-speaking clinician review.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any

from healstation.triage import guardrails
from healstation.triage.localization import normalize_language

# "I am fine", "mild", "just a cold": the worker is saying nothing serious is going on. Whole words for Latin
# script; plain substrings for Devanagari, which has no word spaces to rely on.
_BENIGN_LATIN = re.compile(
    r"(?<![a-z])(?:mild|mildly|slight|slightly|minor|just a (?:cold|cough|headache|fever)|"
    r"(?:feel|feels|feeling|am|is|are|looks?) (?:fine|well|ok|okay|normal)|no (?:complaints?|problems?|issues?)|"
    r"nothing serious|not serious|"
    r"halka|halki|halkaa|thoda|theek hai|theek hu|thik hai|koi dikkat nahi|koi pareshani nahi|"
    r"theek aahe|kahi tras nahi)(?![a-z])"
)
_BENIGN_DEVANAGARI = (
    "हल्का",
    "हल्की",
    "थोड़ा",
    "थोड़ी",
    "ठीक हूं",
    "ठीक हूँ",
    "ठीक है",
    "कोई दिक्कत नहीं",
    "कोई समस्या नहीं",
    "कोई परेशानी नहीं",
    "हलका",
    "हलकी",
    "सौम्य",
    "थोडा",
    "थोडी",
    "ठीक आहे",
    "ठीक आहेत",
    "काही त्रास नाही",
    "काही अडचण नाही",
)

_SEVERE_MARKERS = (
    "chest pain",
    "shortness of breath",
    "cannot breathe",
    "can't breathe",
    "stroke",
    "severe bleeding",
    "poison",
    "overdose",
)


def text_severity(text: str | None) -> str:
    """``severe`` | ``benign`` | ``neutral``. Anything the rules call an emergency is severe, whatever else it says."""
    lowered = str(text or "").strip().lower()
    if not lowered:
        return "neutral"
    if (
        any(marker in lowered for marker in _SEVERE_MARKERS)
        or guardrails.evaluate_red_flag_guardrail(lowered)["guardrail_hit"]
    ):
        return "severe"
    if _BENIGN_LATIN.search(lowered) or any(word in lowered for word in _BENIGN_DEVANAGARI):
        return "benign"
    return "neutral"


@dataclass(frozen=True)
class Conflict:
    kind: str  # typed_vs_transcript | text_vs_vitals | text_vs_report | text_vs_image
    between: tuple[str, str]  # the two sources that disagree
    used_urgency: str | None  # what the result used: always the higher (INV-2)

    def public(self, language: str) -> dict[str, Any]:
        data = asdict(self)
        data["between"] = list(self.between)
        data["message"] = message(self, language)
        return data


_EVIDENCE = {
    "text_vs_vitals": {
        "en": "the vital signs are critical",
        "hi": "महत्वपूर्ण संकेत (वाइटल्स) गंभीर हैं",
        "mr": "महत्त्वाची चिन्हे (व्हायटल्स) गंभीर आहेत",
    },
    "text_vs_report": {
        "en": "a report has a critical value",
        "hi": "रिपोर्ट में एक गंभीर मान है",
        "mr": "अहवालात एक गंभीर मूल्य आहे",
    },
    "text_vs_image": {
        "en": "an AI observation on a picture or scan raised a warning (not a diagnosis)",
        "hi": "तस्वीर या स्कैन पर एआई की टिप्पणी में चेतावनी है (निदान नहीं)",
        "mr": "चित्र किंवा स्कॅनवरील एआयच्या टिप्पणीत इशारा आहे (निदान नाही)",
    },
}
_TYPED_VS_TRANSCRIPT = {
    "en": "The typed text and the recording do not agree about how serious this is. The more serious reading was used.",
    "hi": "टाइप किया गया पाठ और रिकॉर्डिंग गंभीरता पर एकमत नहीं हैं। अधिक गंभीर पाठ को माना गया है।",
    "mr": "टाइप केलेला मजकूर आणि रेकॉर्डिंग गांभीर्याबाबत जुळत नाहीत. अधिक गंभीर वाचन गृहीत धरले आहे.",
}
_TEXT_VS_EVIDENCE = {
    "en": "The description sounds mild, but {evidence}. The higher level of urgency was used. Please check which is right.",
    "hi": "विवरण हल्का लगता है, पर {evidence}। ऊँचा तात्कालिकता स्तर माना गया है। कृपया जाँच लें कि कौन सही है।",
    "mr": "वर्णन सौम्य वाटते, पण {evidence}. उच्च तातडीची पातळी गृहीत धरली आहे. कृपया कोणते बरोबर ते तपासा.",
}


def message(conflict: Conflict, language: str) -> str:
    lang = normalize_language(language)
    if conflict.kind == "typed_vs_transcript":
        return _TYPED_VS_TRANSCRIPT[lang]
    return _TEXT_VS_EVIDENCE[lang].format(evidence=_EVIDENCE[conflict.kind][lang])


def typed_vs_transcript(typed: str | None, transcript: str | None, used_urgency: str | None) -> Conflict | None:
    """The worker's typed text and the transcribed recording disagree about severity (one severe, the other not)."""
    if not (typed or "").strip() or not (transcript or "").strip():
        return None
    if (text_severity(typed) == "severe") == (text_severity(transcript) == "severe"):
        return None
    return Conflict("typed_vs_transcript", ("typed", "transcript"), used_urgency)


_KIND_OF_SOURCE = (
    ("vitals", "text_vs_vitals"),
    ("report:", "text_vs_report"),
    ("image:", "text_vs_image"),
    ("dicom:", "text_vs_image"),
)


def _evidence_kinds(fast_path: dict[str, Any]) -> list[tuple[str, str]]:
    """``(kind, source)`` for each non-text source the rules cited at MEDIUM or above."""
    if fast_path.get("urgency") not in {"medium", "high"}:
        return []
    found: dict[str, str] = {}
    # An old critical value only floors the result at MEDIUM and says so; it is not called "critical" here.
    current_labs = "critical_labs" in (fast_path.get("rules_fired") or [])
    for reason in fast_path.get("reasons") or []:
        for source in reason.get("sources") or []:
            for prefix, kind in _KIND_OF_SOURCE:
                if kind == "text_vs_report" and not current_labs:
                    continue
                if (source == prefix or source.startswith(prefix)) and kind not in found:
                    found[kind] = source
    return list(found.items())


def against_evidence(symptoms: str | None, fast_path: dict[str, Any]) -> list[Conflict]:
    """Explicitly mild symptom text against a critical measurement, report value or picture warning."""
    if text_severity(symptoms) != "benign":
        return []
    return [
        Conflict(kind, ("symptoms", source), fast_path.get("urgency")) for kind, source in _evidence_kinds(fast_path)
    ]
