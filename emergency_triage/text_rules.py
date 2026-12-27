"""
Text matching shared by every rule-based safety check.

Three jobs:
1. Match keywords as words, so "tia" is not found inside "initially".
2. Remove findings the patient says they do NOT have ("no chest pain").
3. Set aside an illness that is only history or a general question
   ("my father had a stroke in 2015, I need a diet plan").

Negation is deliberately narrow. Wrongly removing a real symptom hides an
emergency, while wrongly keeping an absent one only over-triages. Anything
that does not clearly read as "this finding is absent" is therefore kept.
"""

import re
import unicodedata
from functools import lru_cache

_DEVANAGARI = "\u0900-\u097F"
# "विषय" (subject) and "विषाणू" (virus) must not count as "विष" (poison).
_NOT_FOLLOWED_BY = {"विष": "य|ाण"}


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


# ---------------------------------------------------------------------------
# Past illness and general questions
# ---------------------------------------------------------------------------
# Only the NAME of an illness is ever set aside, and only when the whole text
# shows no current symptom. Anything else in the text is assessed as usual.

NAMED_EVENT = re.compile(
    r"\b(?:heart\s+attacks?|cardiac\s+arrest|heat\s*strokes?|strokes?|seizures?|convulsions?|fits?|"
    r"head\s+injur(?:y|ies)|accidents?|snake\s*bites?)\b|"
    r"हार्ट\s*(?:अटैक|अटॅक)\S*|दिल\s+(?:का|के)\s+(?:दौर|दौरे)\S*|हृदयविकार\S*(?:\s+झटक\S*)?|"
    r"\bbitten\s+by\s+(?:a\s+)?snake\b|(?:दौरा|दौरे)\s+(?:पड़|आ)\S*|झटक\S*\s+(?:आला|आले|आली)|सांप\s+ने\s+(?:काटा|डसा)|साप\s+चावला|सर्पदंश\S*|"
    r"(?:अटैक|अटॅक)\s+(?:आला|आया)\S*|\battack\s+(?:aa?la|aa?ya)\b|स्ट्रोक\S*|लकवा|पक्षाघात|अर्धांगवायू\S*|अपघात\S*|दुर्घटना\S*|\bdil\s+ka\s+daura\b"
)
_PAST = re.compile(
    r"\bin\s+(?:19|20)\d\d\b|\b(?:years?|months?)\s+(?:ago|back)\b|\blast\s+year\b|\blong\s+ago\b|"
    r"\bas\s+a\s+child\b|\bpreviously\b|\bhistory\s+of\b|"
    r"(?:साल|महीने|वर्ष)\s*(?:पहले|पूर्व)|पिछले\s+साल|(?:वर्षां|महिन्यां)पूर्वी|(?:वर्ष|महिन)\S*\s+आधी|"
    r"गेल्या\s+वर्षी|पूर्वी|\b(?:saal|mahine)\s+pehle\b|\bvarsh\w*\s*(?:purvi|aadhi)\b"
)
_ASKS_FOR_INFORMATION = re.compile(
    r"\bexplain\b|\btell\s+me\s+about\b|\binformation\s+(?:about|on)\b|\b(?:learn|read)\s+about\b|"
    r"\bwhat\s+(?:is|are)\s+(?:a\s+|an\s+|the\s+)?(?:signs?|symptoms?|causes?)\b|\bhow\s+(?:can|do|to)\b.{0,20}\b(?:prevent|avoid)\b|"
    r"के\s+बारे\s+में\s+(?:जानकारी|बताइए|बताएं|बताओ)|बद्दल\s+(?:माहिती|सांगा)|से\s+बचने|टाळण्यासाठी"
)
_HAPPENING_NOW = re.compile(
    r"\b(?:now|today|tonight|since|currently|suddenly|just|still|having|started|this\s+(?:morning|evening)|"
    r"yesterday|i\s+have|he\s+has|she\s+has)\b|अभी|आज|अचानक|हो\s+रह|आत्ता|आता|सकाळ|होत\s+आहे|कल\s+से|कालपासून|\babhi\b"
)
_COMING_BACK = re.compile(
    r"\b(?:again|same|returned|happening|recurr\w*|another|(?:having|getting)\s+(?:one|it)|one\s+(?:now|today)|"
    r"it\s+(?:is|has|started))\b|फिर|दोबारा|वही|पुन्हा|तसाच|\b(?:phir|punha|parat)\b"
)
# A question that is about a particular person is not a general question.
_ABOUT_SOMEONE = re.compile(
    r"\b(?:he|she|his|her|my\s+(?:father|dad|mother|mum|mom|husband|wife|son|daughter|child|baby|brother|sister|"
    r"friend|grand\w+|face|arm|chest|head))\b"
)

SYMPTOM_WORDS = re.compile(
    r"\b(?:pain\w*|ache\w*|aching|hurt\w*|tight\w*|pressure|breath\w*|cough\w*|dizz\w*|faint\w*|vomit\w*|"
    r"nause\w*|bleed\w*|blood|fall\w*|fell|not\s+(?:talking|speaking|moving|waking|responding)|sweat\w*|weak\w*|numb\w*|droop\w*|crooked|slur\w*|confus\w*|drowsy|sleepy|"
    r"unconscious|swell\w*|swollen|fever|unwell|sick|collaps\w*|shak\w*|palpitation\w*|uneasy|tired|"
    r"dard|chakkar|saans|ulti|bukhar|behosh\w*)\b|"
    r"दर्द|दुख|वेदना|सांस|श्वास|चक्कर|उल्टी|उलटी|बेहोश|बेशुद्ध|पसीन|घाम|कमजोर|अशक्त|सुन्न|सूज|बुखार|ताप|घबराहट|थकान|थकवा"
)


def _without_old_or_general_mentions(value: str) -> str:
    """Drop illness names that are clearly history or a general question."""
    if SYMPTOM_WORDS.search(value) or _COMING_BACK.search(value):
        return value
    if _ASKS_FOR_INFORMATION.search(value) and not (_HAPPENING_NOW.search(value) or _ABOUT_SOMEONE.search(value)):
        return NAMED_EVENT.sub(" ", value)
    clauses = re.split(r"([.;,!?।\n]+)", value)
    return "".join(
        NAMED_EVENT.sub(" ", clause) if _PAST.search(clause) and not _HAPPENING_NOW.search(clause) else clause
        for clause in clauses
    )


def current_complaint(text) -> str:
    """What the patient is reporting now: normalized, without denied or old findings."""
    return _without_old_or_general_mentions(remove_negated_findings(text))


def split_sentences(normalized_text: str) -> list:
    """Split so that words from unrelated sentences are never combined."""
    parts = re.split(
        r"[.;!?।\n]+|\b(?:but|however)\b|\s(?:लेकिन|मगर|परंतु)\s", normalized_text
    )
    return [part.strip() for part in parts if part and part.strip()]
