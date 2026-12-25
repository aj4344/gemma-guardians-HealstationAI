"""
The one place that decides what a description of symptoms means.

The emergency screen, the quick check and the consultation screen all call
`assess`, so the same words get the same answer everywhere. It combines the
warning signs, the poison detector and the keyword lists, and says when the
text was not understood at all.
"""

import re
from dataclasses import dataclass, field
from typing import Any, List

from .constants import CRITICAL_KEYWORDS, EMERGENCY_KEYWORDS, URGENT_KEYWORDS
from .red_flags import detect_red_flags
from .text_rules import NAMED_EVENT, SYMPTOM_WORDS, current_complaint, has_term, normalize_text
from .toxins import evaluate_toxins

NOTHING_MATCHED = 4
NOT_UNDERSTOOD_LEVEL = 3
NOT_UNDERSTOOD_TEXT = {
    "en": "We could not understand this. Please see a doctor in person today. If it is serious, call 108.",
    "hi": "हम इसे समझ नहीं पाए। कृपया आज ही डॉक्टर के पास जाकर दिखाएं। गंभीर लगे तो 108 पर कॉल करें।",
    "mr": "हे आम्हाला समजले नाही. कृपया आजच डॉक्टरांकडे जाऊन दाखवा. गंभीर वाटल्यास 108 वर कॉल करा.",
}

# Worry words that on their own mean "see a doctor today", not "call an ambulance".
# Together with chest, sweating or breathing words they are a warning sign.
_WORRY_ONLY = {"घबराहट"}

# Words that show the text is about health in a language the rules can read,
# even when no warning sign is in it.
_HEALTH_WORDS = re.compile(
    r"\b(?:head|eye|ear|nose|throat|mouth|tooth|teeth|neck|shoulder|arm|hand|finger|elbow|chest|heart|back|"
    r"stomach|belly|abdomen|hip|leg|knee|ankle|foot|feet|toe|skin|hair|nail|body|muscle|joint|bone|"
    r"cold|flu|cough|sneez\w*|runny|sore|fever|rash|itch\w*|allerg\w*|acne|pimple|blister|wound|cut|bruise|burn|bite|"
    r"tired|fatigue|sleep\w*|stress|anxi\w*|worr\w*|depress\w*|appetite|diet|weight|sugar|diabet\w*|bp|hypertension|"
    r"asthma|dementia|cancer|infection|injur\w*|fracture|sprain|period|pregnan\w*|baby|child|newborn|feeding|"
    r"constipat\w*|diarrh\w*|loose|motion|urine|gas|acidity|indigestion|breath|"
    r"medicine|tablet|dose|prescription|refill|doctor|checkup|check[\s-]?up|report|test|vaccin\w*|health|symptom\w*|"
    r"well|unwell|feel\w*|sick|ill|complaint\w*|visit|"
    r"sir|pet|gala|naak|kaan|aankh|dant|kamar|ghutna|pair|haath|khansi|khasi|zukam|jukam|sardi|bukhar|khujli|thakan|"
    r"neend|davai|dawai|dawa|tabiyat|khokla|thakwa|jhop|aushadh)\b|"
    r"सिर|डोके|डोक्|आंख|डोळ|कान|नाक|गला|घसा|दांत|दात|गर्दन|मान|कंधा|खांद|हाथ|हात|पैर|पाय|घुटन|गुडघ|कमर|कंबर|पेट|पोट|त्वचा|"
    r"बाल|केस|शरीर|अंग|सर्दी|जुकाम|खांसी|खोकला|बुखार|ताप|खुजली|खाज|दाने|पुरळ|घाव|जखम|थकान|थकवा|कमजोरी|अशक्त|नींद|झोप|"
    r"तनाव|चिंता|भूक|भूख|शुगर|साखर|मधुमेह|दवा|औषध|डॉक्टर|जांच|तपासणी|रिपोर्ट|अहवाल|सलाह|सल्ला|आहार|तबीयत|तब्येत|प्रकृती|"
    r"बच्च|बाळ|गर्भ|माहवारी|पाळी|दस्त|जुलाब|कब्ज|बद्धकोष्ठ|गैस|एसिडिटी|पेशाब|लघवी|दिक्कत|तकलीफ|त्रास|दुख|दर्द|बीमार|आजार"
)


@dataclass
class Assessment:
    level: int = NOTHING_MATCHED
    understood: bool = True
    categories: List[str] = field(default_factory=list)
    evidence: List[str] = field(default_factory=list)

    @property
    def urgent_only_for_caution(self) -> bool:
        """Level 3 because of worry words or unreadable text, not a finding."""
        return self.level == 3 and (not self.understood or set(self.evidence) <= _WORRY_ONLY)


def _understood(text: str) -> bool:
    return bool(SYMPTOM_WORDS.search(text) or _HEALTH_WORDS.search(text) or NAMED_EVENT.search(text))


def _assess_one(text: str) -> Assessment:
    current = current_complaint(text)
    result = Assessment()

    for level, keywords in ((1, CRITICAL_KEYWORDS), (2, EMERGENCY_KEYWORDS), (3, URGENT_KEYWORDS)):
        matches = [kw for kw in keywords if has_term(current, kw)]
        if matches:
            result.level, result.evidence = level, matches
            break

    red_flags = detect_red_flags(text)
    toxins = evaluate_toxins(text)
    found: List[str] = []
    if red_flags["guardrail_hit"]:
        result.categories = list(red_flags["matched_categories"])
        found += [words for matched in red_flags["matched_keywords"].values() for words in matched]
    if toxins["apply_fast_lane"]:
        if "poisoning" not in result.categories:
            result.categories.append("poisoning")
        found += [words for matched in toxins["matched_keywords"].values() for words in matched]

    sign_level = 1 if toxins["apply_fast_lane"] else red_flags["level"]
    if sign_level and sign_level <= result.level:
        result.level = sign_level
        result.evidence = list(dict.fromkeys(found + result.evidence))

    # A denied or old finding was still read and understood.
    result.understood = result.level < NOTHING_MATCHED or _understood(normalize_text(text))
    if not result.understood:
        result.level = NOT_UNDERSTOOD_LEVEL
    return result


def assess(*texts: Any) -> Assessment:
    """
    Assess one or more descriptions of the same patient (typed and spoken) and
    keep the most severe. Each is read on its own, so words from one are never
    combined with words from another.
    """
    given = list(dict.fromkeys(str(t).strip() for t in texts if str(t or "").strip()))
    if not given:
        return Assessment(level=NOT_UNDERSTOOD_LEVEL, understood=False)

    results = [_assess_one(text) for text in given]
    readable = [r for r in results if r.understood]
    pool = readable or results
    worst = min(pool, key=lambda r: r.level)
    return Assessment(
        level=worst.level,
        understood=bool(readable),
        categories=list(dict.fromkeys(c for r in pool for c in r.categories)),
        evidence=worst.evidence,
    )
