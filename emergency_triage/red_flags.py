"""
Red-flag detector: the one place that decides whether a description contains a
life-threatening warning sign, in English, Hindi, Marathi and Hinglish.

Denied findings are removed first, then each sentence is matched on its own, so
"knee pain" and "heart" in different sentences are never combined. The phrase
lists are a safety net and are not complete: a miss here is not a reassurance.
"""

import re
import unicodedata
from typing import Any, Dict, List

from .text_rules import has_term, normalize_text, remove_negated_findings, split_sentences

UNCERTAINTY_MARKERS = (
    "maybe", "might", "not sure", "unclear", "possibly", "i think", "could be", "unsure",
    "शायद", "पता नहीं", "कदाचित", "नक्की माहीत नाही", "shayad", "pata nahi",
)

# Readings and organs named without a complaint. "heart rate 62" is not heart pain.
_NOT_A_COMPLAINT = re.compile(
    r"\b(?:resting\s+)?heart\s*rate\b|\bblood\s*pressure\b|\bheart\s*burn\b|"
    r"\b(?:heart|chest|breathing)\s+(?:is|are|feels|seems)\s+(?:fine|ok|okay|normal|clear|good)\b"
    r"(?=\s*(?:$|[,;]|and\b|but\b))"
)


def _near(left: str, right: str, words: int = 6) -> List[str]:
    """Both ideas in one sentence, in either order, at most `words` words apart."""
    gap = rf"\S*(?:\s+\S+){{0,{words}}}?\s+"
    return [rf"(?:{left}){gap}(?:{right})", rf"(?:{right}){gap}(?:{left})"]


# The lookahead after "दिल" keeps "दिल्ली" (Delhi) from reading as "heart".
_CHEST = (
    r"\b(?:chest|heart|breast\s*bone)\b|सीने|सीना|छाती|दिल(?!\u094d)|हृदय|"
    r"\b(?:seene|sine|seena|chh?aa?ti(?:t|et)?|dil)\b"
)
_CHEST_PAIN = (
    r"\b(?:pain\w*|ach(?:e|es|ing)|hurt\w*|pressure|tight\w*|heav(?:y|iness)|squeez\w*|tight\s+band|crushing|crushed|weight)\b|"
    r"दर्द|दबाव|जकड़|भारी|वजन|वेदना|दुख|दडपण|दाब|जलन.{0,30}पसीन|कळ|"
    r"\b(?:dard|dabav|dabaav|jakdan|bhari|bhaari|wajan|vajan|vedana|dukh\w*|dadpan)\b"
)
_CHILD = r"\b(?:baby|infant|newborn|toddler|bachch?a|bachch?e|baal)\b|शिशु|बच्च|नवजात|बाळ"

_PATTERNS: Dict[str, List[str]] = {
    "cardiac": _near(_CHEST, _CHEST_PAIN) + [
        r"\b(?:elephant|weight|stone|brick)\b.*\b(?:on|over)\s+(?:my|his|her|the)\s+chest\b",
        r"\bheart\s+attack\b|दिल\s+का\s+दौरा|हृदयविकार",
    ],
    "breathing_distress": [
        r"\b(?:can't|cannot|cant|can\s+not|unable\s+to|struggling\s+to|hard\s+to)\s+(?:\w+\s+)?(?:breathe|breath)\b",
        r"\b(?:not|no\s+longer)\s+(?:able\s+to\s+)?breath(?:e|ing)\b",
        r"\b(?:difficulty|trouble)\s+(?:in\s+|with\s+)?breathing\b|\bbreathing\s+(?:difficulty|trouble)\b",
        r"\bshort(?:ness)?\s+of\s+breath\b|\bbreathless|\bgasping\b|\bsuffocating\b|\bchoking\b",
        r"\b(?:blue\s+lips|lips\s+(?:are\s+)?(?:turning\s+)?blue|turning\s+blue)\b",
        r"सांस.{0,25}(?:तकलीफ|फूल|नहीं|रुक|कमी|दिक्कत)|दम\s*घुट",
        r"श्वास.{0,25}(?:त्रास|नाही|कोंड|अडचण|बंद)|दम\s*लाग",
        r"\b(?:saa?ns|shwas)\b.{0,25}\b(?:nahi|nahin|nhi|phool\w*|ful\w*|takleef|taklif|dikkat|ruk\w*|tras)\b|\bdam\s+(?:ghut|lag)",
    ],
    "stroke": [
        r"\b(?:face|mouth|smile)\b.{0,30}\b(?:droop\w*|lopsided|hanging|crooked|twisted|one\s+side)\b|\bfacial\s+droop",
        r"\bslurr(?:ed|ing|y)\b|\b(?:talking|speaking|speech)\s+(?:is\s+)?(?:funny|strange\w*|garbled|weird\w*)\b",
        r"\b(?:can't|cannot|unable\s+to)\s+(?:speak|talk|move\s+(?:my|his|her|one)\s+(?:\w+\s+)?(?:arm|leg|side))\b",
        r"\b(?:can't|cannot|unable\s+to)\s+(?:lift|raise|feel)\s+(?:my|his|her|one|the)\s+(?:\w+\s+)?(?:arm|leg|hand|side)\b",
        r"\bwords?\b.{0,20}\b(?:wrong|jumbled|mixed\s+up|garbled)\b|\b(?:weak\w*|numb)\b.{0,25}\bone\s+side\b|\bone\s+side\b.{0,25}\b(?:weak\w*|numb)\b",
        r"(?:हाथ|पैर|हात|पाय).{0,15}(?:नहीं\s+उठ|नहीं\s+हिल|उचलत\s+नाही|उचलता\s+येत\s+नाही|हलत\s+नाही)",
        r"(?:एक\s+तरफ|एका\s+बाजू).{0,25}(?:कमजोर|सुन्न|अशक्त|बधिर)",
        r"\bnumbness\b|\bparaly[sz]\w*|\bstroke\b",
        r"लकवा|अर्धांगवायू|पक्षाघात|मुंह.{0,15}टेढ़|चेहरा.{0,15}(?:टेढ़|लटक)|तोंड.{0,15}वाकड|चेहरा.{0,15}वाकड",
        r"बोल\s+नहीं\s+(?:पा|सक)|बोलता\s+येत\s+नाही|जुबान\s+लड़खड़ा|\b(?:lakwa|laqwa)\b",
    ],
    "severe_bleeding": [
        r"\b(?:heavy|severe|profuse|massive)\s+(?:bleeding|blood\s+loss)\b|\bbleeding\s+(?:heavily|profusely|a\s+lot|badly)\b",
        r"\b(?:won't|will\s+not|doesn't|does\s+not|not|can't)\s+stop\s+(?:the\s+)?bleeding\b|\bbleeding\b.{0,20}\b(?:won't|will\s+not|not|doesn't)\s+stop",
        r"\bblood\b.{0,15}\b(?:pouring|gushing|spurting)\b|\b(?:vomiting|coughing)\s+(?:up\s+)?blood\b|\bha?emorrhag",
        r"खून.{0,15}(?:निकल|बह|नहीं\s+रुक|बंद\s+नहीं)|\bkhoon\b.{0,12}\b(?:band\s+nahi|nahi\s+ruk\w*|beh)|रक्तस्राव|रक्त.{0,10}(?:थांबत\s+नाही|वाह)",
        r"खून.{0,8}उल्टी|उल्टी.{0,8}खून|रक्ताच्या\s+उल|उलटी.{0,8}रक्त|\bkhoon\b.{0,12}\bulti|\bulti\b.{0,12}\bkhoon",
    ],
    "trauma": [
        r"\bcar\s+accident\b|\bmajor\s+fall\b|\bhead\s+injury\b|गंभीर\s+चोट",
        r"\bfell\b.{0,20}\b(?:floor|roof|building|terrace|balcony|height|stairs)\b",
        r"\belectric(?:al)?\s+shock\b|\belectrocuted\b|करंट\s+लग|विजेचा\s+(?:धक्का|शॉक)|\bcurrent\s+lag\w*",
    ],
    "unconscious": [
        r"\bunconscious\b|\bnot\s+(?:responding|waking)\b|\bwon't\s+wake\b|\bunresponsive\b|\bseizures?\b|\bconvuls|\b(?:had|having)\s+(?:a\s+)?fits?\b|\bshaking\s+all\s+over\b",
        r"बेहोश|बेशुद्ध|होश\s+में\s+नहीं|\bmirgi\b|मिर्गी|दौरे?\s+(?:पड़|आ)|दौरा\s+(?:पड़|आ)|झटके\s+(?:येत|आले|आ\s+रहे)|फिट\s+(?:आली|येत)|शुद्धीवर\s+नाही|\bbehosh",
    ],
    "severe_infection": _near(
        r"\bstiff\s+neck\b|\bneck\s+(?:is\s+)?(?:very\s+)?stiff\w*|गर्दन.{0,10}अकड़|मान.{0,10}(?:आखड|ताठ)",
        r"\b(?:fever|temperature|drowsy|confus\w+|headache)\b|बुखार|ताप",
        words=12,
    ),
    "snake_bite": [
        r"\b(?:snake|cobra|viper|krait)\b.{0,20}\b(?:bit|bite|bites|bitten)\b|\bbitten\b.{0,20}\bsnake\b|\bsnakebite",
        r"सांप.{0,15}(?:काट|डस)|(?:साप|सर्प).{0,15}(?:चाव|दंश|काट)",
        r"\b(?:saa?np|saap|sap)\b.{0,12}\b(?:kaat\w*|kat[aeil]\w*|das\w*|chav\w*)",
    ],
    "allergic_reaction": [
        r"\bthroat\b.{0,15}\b(?:closing|swelling\s+up|swollen\s+shut)\b|\banaphyla|\b(?:tongue|lips)\b.{0,15}\bswelling\s+up\b",
        r"गला.{0,10}बंद\s+हो|घसा.{0,10}बंद\s+हो",
    ],
    "self_harm": [
        r"\b(?:kill|hurt|harm)(?:ing)?\s+myself\b|\bend\s+my\s+life\b|\b(?:want|going)\s+to\s+die\b|\bsuicid(?:e|al)\b",
        r"आत्महत्या|मरना\s+चाहत|जीव\s+द्यायचा|\bmarna\s+chaht\w*|\bkhudkushi\b",
    ],
    "infant_danger": _near(
        _CHILD,
        r"\b(?:floppy|limp|lethargic|not\s+feeding|not\s+crying|very\s+cold|won't\s+feed|no\s+(?:urine|wet\s+napp\w+)|not\s+(?:passed|passing)\s+urine|blue)\b|"
        r"सुस्त|दूध\s+नहीं\s+पी|दूध\s+पीत\s+नाही|निस्तेज",
        words=12,
    ),
}



def _compile(pattern: str) -> "re.Pattern[str]":
    # \b is unreliable in Devanagari, so every Devanagari word in a pattern is
    # anchored to a word start here. Otherwise "पसीना" (sweat) contains "सीना" (chest).
    pattern = unicodedata.normalize("NFC", pattern)
    return re.compile(re.sub(r"(?<![\u0900-\u097F])(?=[\u0900-\u097F])", "(?<![\u0900-\u097F])", pattern))


_COMPILED = {
    category: [_compile(p) for p in patterns]
    for category, patterns in _PATTERNS.items()
}


def detect_red_flags(patient_text: Any) -> Dict[str, Any]:
    """Find red flags. `matched_keywords` holds the patient's own words."""
    normalized = normalize_text(patient_text)
    cleaned = _NOT_A_COMPLAINT.sub(" ; ", remove_negated_findings(normalized))

    matches: Dict[str, List[str]] = {}
    for sentence in split_sentences(cleaned):
        for category, patterns in _COMPILED.items():
            for pattern in patterns:
                found = pattern.search(sentence)
                if found:
                    evidence = found.group(0).strip()
                    if evidence not in matches.setdefault(category, []):
                        matches[category].append(evidence)

    hit = bool(matches)
    ambiguous = hit and any(has_term(normalized, marker) for marker in UNCERTAINTY_MARKERS)
    return {
        "apply_guardrail": hit,
        "guardrail_hit": hit,
        "ambiguous": ambiguous,
        "confidence": 0.0 if not hit else 0.7 if ambiguous else 0.95,
        "matched_categories": list(matches),
        "matched_keywords": matches,
    }
