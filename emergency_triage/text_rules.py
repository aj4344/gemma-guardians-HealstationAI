"""
Text matching shared by every rule-based safety check.

Two jobs:
1. Match keywords as words, so "tia" is not found inside "initially".
2. Remove findings the patient says they do NOT have ("no chest pain").

Negation is deliberately narrow. Wrongly removing a real symptom hides an
emergency, while wrongly keeping an absent one only over-triages. Anything
that does not clearly read as "this finding is absent" is therefore kept.
"""

import re
import unicodedata
from functools import lru_cache

_DEVANAGARI = "\u0900-\u097F"
# "विषय" (subject) must not count as "विष" (poison).
_NOT_FOLLOWED_BY = {"विष": "य"}


def normalize_text(text) -> str:
    """Lowercase and unify spellings that look the same but differ in Unicode."""
    value = unicodedata.normalize("NFC", str(text or "")).lower()
    value = value.replace("\u2019", "'").replace("\u2018", "'")
    value = value.replace("\u200c", "").replace("\u200d", "")
    return value.replace("\u0901", "\u0902")  # साँस -> सांस


@lru_cache(maxsize=4096)
def _term_pattern(term: str) -> "re.Pattern[str]":
    kw = normalize_text(term).strip()
    body = r"\s+".join(re.escape(part) for part in kw.split())
    # Suffixes are allowed (fracture -> fractured, छाती -> छातीत), except on very
    # short Latin words, where they usually mean a different word altogether.
    right = ""
    if kw in _NOT_FOLLOWED_BY:
        right = f"(?!{_NOT_FOLLOWED_BY[kw]})"
    elif kw.isascii() and len(kw) <= 4:
        right = r"(?![a-z0-9])"
    return re.compile(rf"(?<![a-z0-9{_DEVANAGARI}]){body}{right}")


def has_term(normalized_text: str, term: str) -> bool:
    """True if the keyword occurs as a word in already-normalized text."""
    return bool(term) and bool(_term_pattern(term).search(normalized_text))


# ---------------------------------------------------------------------------
# Negation
# ---------------------------------------------------------------------------

_BODY = (
    r"(?:(?:left|right)\s+)?(?:chest|heart|head|stomach|abdominal|abdomen|tummy|back|neck|"
    r"arm|leg|knee|joint|jaw|throat|ear|eye|body|muscle)"
)
_FINDING = (
    r"(?:vomiting\s+blood|coughing\s+blood|blood\s+in\s+(?:the\s+)?(?:stool|urine|vomit)|"
    r"shortness\s+of\s+breath|breathlessness|(?:difficulty|trouble)\s+(?:in\s+)?breathing|"
    r"breathing\s+(?:difficulty|difficulties|problems?|trouble|issues?)|wheezing|gasping|choking|"
    rf"(?:{_BODY}\s+)?(?:pains?|aches?|tightness|pressure|discomfort|heaviness|injury|injuries)|"
    r"headaches?|bleeding|blood\s+loss|trauma|fractures?|broken\s+bones?|seizures?|convulsions?|fits|"
    r"numbness|paralysis|weakness|slurred\s+speech|(?:face|facial)\s+droop(?:ing)?|stroke|heart\s+attack|"
    r"loss\s+of\s+consciousness|fainting|confusion|dizziness|vertigo|vision\s+loss|double\s+vision|"
    r"palpitations|(?:high\s+)?fever|cough|cold|vomiting|nausea|sweating|rash|swelling|infection|"
    r"allergies|allergy|allergic\s+reaction|diabetes|hypertension|high\s+blood\s+pressure|smoking|"
    r"overdose|poisoning|poison|burns?|accident|snake\s*bites?|suicidal\s+thoughts|diarrhoea|diarrhea|dehydration)"
)
_FILLER = r"(?:(?:any|signs?|symptoms?|of|evidence|other)\s+)*"
_NEGATOR = (
    r"(?:no|without|den(?:y|ies|ied|ying)|negative\s+for|"
    r"(?:do|does)\s+not\s+have|(?:don't|doesn't|dont|doesnt)\s+have|not\s+(?:having|experiencing))"
)
# "no pain relief", "no chest pain until today" and "no chest pain like this
# before" all describe someone who HAS the symptom.
_STILL_PRESENT = (
    r"(?!\s+(?:relief|reliev\w*|killers?|medic\w*|tablets?|treatment|control|improv\w*|reduc\w*|"
    r"is|are|started|getting|until|till|before|like|this|so|yes)\b)"
)
_NEGATED_EN = re.compile(
    rf"(?<!\boh\s)(?<!\bnot\s)\b{_NEGATOR}\s+{_FILLER}{_FINDING}\b"
    rf"(?:\s*,?\s*\b(?:or|nor)\s+{_FILLER}{_FINDING}\b)*{_STILL_PRESENT}"
)

# Hindi and Marathi negate after the finding and close the clause: "दर्द नहीं है".
# "दर्द नहीं रुक रहा" (pain is not stopping) keeps going, so it does not match.
_NEGATED_DEVANAGARI = re.compile(
    rf"(?<![{_DEVANAGARI}])(?:दर्द|दबाव|जकड़न|तकलीफ|बुखार|चक्कर|उल्टी|सूजन|कमजोरी|चोट|बेहोश|"
    r"दुखत|दुखणे|दुखते|वेदना|दडपण|त्रास|ताप|उलटी|सूज|दुखापत|बेशुद्ध|रक्तस्राव)"
    r"(?:\s+(?:भी|ही|पण))?\s+(?:नहीं|नही|नाहीये|नाहीत|नाही)"
    r"(?:\s+(?:है|हैं|हो\s+रहा|हो\s+रही|हो\s+रहे|होत|आहे|था|थी|थे))*"
    r"(?=\s*(?:$|[।.,;!?\n]|(?:और|लेकिन|पर|मगर|आणि|पण|परंतु)\s))"
)
_NEGATED_ROMAN = re.compile(
    r"\b(?:dard|dabav|takleef|taklif|bukhar|chakkar|ulti|chot|vedana|tras|dukhat|behosh)"
    r"(?:\s+bhi)?\s+(?:nahi|nahin|nhi|nahee)"
    r"(?:\s+(?:hai|hain|ho\s+raha|ho\s+rahi|hot|aahe|ahe|tha|thi))*"
    r"(?=\s*(?:$|[.,;!?\n]|(?:aur|lekin|par|magar|ani|pan|but|and)\s))"
)


def remove_negated_findings(text) -> str:
    """Return normalized text with clearly denied findings removed."""
    value = normalize_text(text)
    for pattern in (_NEGATED_EN, _NEGATED_DEVANAGARI, _NEGATED_ROMAN):
        value = pattern.sub(" ; ", value)
    return value


def split_sentences(normalized_text: str) -> list:
    """Split so that words from unrelated sentences are never combined."""
    parts = re.split(
        r"[.;!?।\n]+|\b(?:but|however)\b|\s(?:लेकिन|मगर|परंतु)\s", normalized_text
    )
    return [part.strip() for part in parts if part and part.strip()]
