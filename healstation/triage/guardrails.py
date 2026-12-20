"""Red-flag guardrail: rules-based detection of life-threatening presentations.

Runs before and independently of any model (INV-1); its HIGH result can only
be raised further, never lowered (INV-2).
"""

import bisect
import re
from typing import Any

from emergency_triage import EMERGENCY_NUMBERS
from emergency_triage.offline_triage_engine import normalize_triage
from healstation.triage.localization import (
    localize_guardrail_categories,
    localize_guardrail_reasons,
    localize_urgency_label,
    normalize_language,
)

# Version of the keyword and pattern tables below (QA-06).
RULES_VERSION = "red-flags-v4"


# ── Red-flag guardrail ────────────────────────────────────────────────────────
# Hard, rules-based detection of life-threatening presentations. Runs before the
# model so an unavailable or wrong model can never downgrade these cases.
# Latin-script phrases match on word boundaries; Devanagari phrases match as
# substrings (Hindi/Marathi inflect by suffix, e.g. छाती → छातीत).
RED_FLAG_KEYWORDS: dict[str, list[str]] = {
    "cardiac": [
        "heart attack",
        "chest pain",
        "chest tightness",
        "chest pressure",
        "chest heaviness",
        "crushing chest",
        "pain radiating to arm",
        "radiating to left arm",
        "radiating to jaw",
        "left arm pain",
        "arm pain with chest",
        "jaw pain with chest",
        "sweating with chest pain",
        # Hindi
        "दिल का दौरा",
        "हार्ट अटैक",
        "सीने में दर्द",
        "सीने में दबाव",
        "सीने में जकड़न",
        "सीने में भारीपन",
        "छाती में दर्द",
        "दिल में दर्द",
        "बाएं हाथ में दर्द",
        # Marathi
        "हृदयविकाराचा झटका",
        "हार्ट अटॅक",
        "छातीत दुखणे",
        "छातीत दुखत",
        "छातीत दडपण",
        "छातीवर दडपण",
        "छातीत घट्टपणा",
        "छातीत जडपणा",
        "छातीत वेदना",
        "हृदयात वेदना",
        "डाव्या हातात वेदना",
        # Romanized Hindi / Marathi (typed or transcribed code-mixed speech, AUD-06)
        "dil ka daura",
        "dil ka dora",
        "haart attack",
        "hart attack",
        "hridayvikaracha zatka",
    ],
    "stroke": [
        "stroke",
        "tia",
        "brain attack",
        "face droop",
        "face drooping",
        "facial droop",
        "facial drooping",
        "slurred speech",
        "speech is slurred",
        "sudden confusion",
        "trouble speaking",
        "can't speak",
        "cannot speak",
        "weakness on one side",
        "weakness one side",
        "one side weak",
        "one sided weakness",
        "one-sided weakness",
        "numbness on one side",
        "sudden numbness",
        "can't lift my arm",
        "can't lift my left arm",
        "can't lift my right arm",
        "paralysis",
        "paralyzed",
        "sudden vision loss",
        "worst headache of my life",
        # Hindi
        "लकवा",
        "चेहरा टेढ़ा",
        "चेहरा लटक",
        "बोली अस्पष्ट",
        "लड़खड़ाती बोली",
        "बोली लड़खड़ा",
        "मुंह टेढ़ा",
        "मुँह टेढ़ा",
        "बोलने में दिक्कत",
        "बोलने में तकलीफ",
        "बोल नहीं पा रहा",
        "बोल नहीं पा रही",
        "एक तरफ कमजोरी",
        "हाथ ऊपर नहीं उठ",
        # Marathi
        "अर्धांगवायू",
        "चेहरा वाकडा",
        "चेहरा लटक",
        "अस्पष्ट बोलणे",
        "बोलता येत नाही",
        "बोलू शकत नाही",
        "बोलणे अडखळ",
        "बोलण्यात अडचण",
        "तोंड वाकडे",
        "एक बाजू कमजोर",
        "हात वर उचलता येत नाही",
        # Romanized Hindi / Marathi (typed or transcribed code-mixed speech, AUD-06)
        "lakwa",
        "lakva",
        "lakhwa",
        "chehra tedha",
        "chehra tedhaa",
        "muh tedha",
        "munh tedha",
        "mooh tedha",
        "bolne mein dikkat",
        "bolne me dikkat",
        "bolne mein takleef",
        "bolne me takleef",
        "bol nahi pa",
        "bol nahin pa",
        "ek taraf kamzori",
        "ek taraf kamjori",
        "ek baju kamjor",
        "ek baju kamzor",
        "ardhangvayu",
        "ardhangwayu",
        "tond vakde",
        "tond vakda",
        "chehra vakda",
        "chehra vakde",
        "bolta yet nahi",
        "bolta yeta nahi",
        "haath upar nahi uth",
        "hath upar nahi uth",
        "पक्षाघात",  # Hindi and Marathi: stroke / paralysis
    ],
    "breathing_distress": [
        "can't breathe",
        "cannot breathe",
        "can not breathe",
        "unable to breathe",
        "difficulty breathing",
        "trouble breathing",
        "struggling to breathe",
        "hard to breathe",
        "shortness of breath",
        "short of breath",
        "breathless",
        "breathlessness",
        "gasping",
        "choking",
        "suffocating",
        "blue lips",
        "turning blue",
        "respiratory distress",
        "not breathing",
        "stopped breathing",
        # Hindi
        "सांस नहीं ले पा",
        "सांस लेने में तकलीफ",
        "सांस लेने में दिक्कत",
        "सांस फूल",
        "सांस की कमी",
        "दम घुट",
        "सांस रुक",
        "सांस बंद",
        "तेज सांस",
        "छाती अंदर धंस",
        "छाती अंदर खिंच",
        # Marathi
        "श्वास घेता येत नाही",
        "श्वास घेण्यास त्रास",
        "श्वास घेण्यास अडचण",
        "श्वास कोंड",
        "दम लागत",
        "श्वास बंद",
        "जलद श्वास",
        "छाती आत ओढ",
        # Romanized Hindi / Marathi (typed or transcribed code-mixed speech, AUD-06)
        "saans nahi aa",
        "saans nahin aa",
        "saans nahi le",
        "saans nahin le",
        "saans lene mein takleef",
        "saans lene me takleef",
        "saans lene mein dikkat",
        "saans lene me dikkat",
        "dam ghut",
        "dum ghut",
        "dam lagat",
        "dam lagto",
        "dam lagta",
        # Devanagari phrasings the first tables missed (FUS-05)
        "सांस नहीं आ",
        "साँस नहीं आ",
        "साँस नहीं ले",
        "सांस लेना मुश्किल",
        "सांस लेने में परेशानी",
        "साँस लेने में तकलीफ",
        "साँस लेने में दिक्कत",
        "साँस फूल",
        "सांस घेता येत नाही",
        "धाप लागत",
    ],
    "severe_bleeding": [
        "severe bleeding",
        "heavy bleeding",
        "bleeding heavily",
        "bleeding profusely",
        "won't stop bleeding",
        "wont stop bleeding",
        "bleeding won't stop",
        "bleeding wont stop",
        "massive blood loss",
        "hemorrhage",
        "haemorrhage",
        "vomiting blood",
        "coughing blood",
        "coughing up blood",
        "soaked in blood",
        "spurting blood",
        "blood spurting",
        "blood is spurting",
        "gushing blood",
        "blood gushing",
        "bleeding is not stopping",
        "bleeding does not stop",
        "bleeding doesn't stop",
        # Hindi
        "खून नहीं रुक रहा",
        "खून बंद नहीं",
        "बहुत खून",
        "अत्यधिक रक्तस्राव",
        "खून की उल्टी",
        "रक्तस्राव",
        "खून की धार",
        "खून का फव्वारा",
        # Marathi
        "खून थांबत नाही",
        "रक्त थांबत नाही",
        "खूप रक्त",
        "तीव्र रक्तस्राव",
        "रक्ताची उलटी",
        "रक्ताची धार",
        # Romanized Hindi / Marathi (typed or transcribed code-mixed speech, AUD-06)
        "bahut khoon",
        "khoon beh raha",
        "khoon bah raha",
        "khoon ki ulti",
        "raktastrav",
        "raktachi ulti",
        "khup rakta",
        # Devanagari phrasings the first tables missed (FUS-05)
        "खून बंद नहीं हो",
        "रक्त बंद नहीं हो",
        "खून रुक नहीं",
        "खून नहीं थम",
        "ब्लीडिंग बंद नहीं",
        "रक्तस्त्राव",
    ],
    "trauma": [
        "car accident",
        "road accident",
        "bike accident",
        "motorcycle accident",
        "hit by a car",
        "hit by a vehicle",
        "major fall",
        "fall from height",
        "fell from height",
        "head injury",
        "gunshot",
        "stab wound",
        "stabbed",
        "electrocuted",
        "electric shock",
        # Hindi
        "गंभीर चोट",
        "सड़क दुर्घटना",
        "कार एक्सीडेंट",
        "बाइक एक्सीडेंट",
        "गाड़ी दुर्घटना",
        "सिर में चोट",
        "ऊंचाई से गिर",
        "ऊँचाई से गिर",
        "करंट लग",
        # Marathi
        "गंभीर दुखापत",
        "रस्ता अपघात",
        "कार अपघात",
        "गाडी अपघात",
        "मोटरसायकल अपघात",
        "डोक्याला मार",
        "उंचीवरून पड",
        "शॉक लाग",
        # Romanized Hindi / Marathi (typed or transcribed code-mixed speech, AUD-06)
        "sadak durghatna",
        "sir me chot",
        "sar mein chot",
        "dokyala mar",
    ],
    "unconscious": [
        "unconscious",
        "unresponsive",
        "not responding",
        "won't wake up",
        "wont wake up",
        "collapsed",
        "not waking up",
        "can't wake",
        "cannot wake",
        "unable to wake",
        "not responsive",
        "doesn't respond",
        "does not respond",
        "won't respond",
        # Hindi
        "बेहोश",
        "होश नहीं",
        "जवाब नहीं दे",
        "जगा नहीं पा",
        "होश में नहीं",
        # Marathi
        "बेशुद्ध",
        "शुद्ध हरपली",
        "प्रतिसाद देत नाही",
        "उठवू शकत नाही",
        "शुद्धीवर नाही",
        "शुद्धीत नाही",
        # Romanized Hindi / Marathi (typed or transcribed code-mixed speech, AUD-06)
        "behosh",
        "behoshi",
        "beshuddh",
        "beshudh",
        "hosh nahi",
        "hosh nahin",
        "hosh me nahi",
        "hosh mein nahi",
        "shuddh harpali",
        "pratisad det nahi",
        "uthvu shakat nahi",
    ],
    "seizure": [
        "seizure",
        "seizures",
        "convulsion",
        "convulsions",
        "convulsing",
        "having fits",
        "having a fit",
        "had a fit",
        "foaming at the mouth",
        "whole body shaking",
        "shaking uncontrollably",
        # Hindi
        "मिर्गी",
        "झटके आ",
        "दौरे पड़",
        "दौरे आ",
        "मुंह से झाग",
        "मुँह से झाग",
        # Marathi
        "फेफरे",
        "झटके येत",
        "फिट आली",
        # Romanized Hindi / Marathi (typed or transcribed code-mixed speech, AUD-06)
        "mirgi",
        "daura pad",
        "daure pad",
        "jhatke aa",
        "muh se jhag",
        "munh se jhag",
        "phefre",
        "fit aali",
        # Devanagari phrasings the first tables missed (FUS-05)
        "दौरा नहीं रुक",
        "दौरे नहीं रुक",
    ],
    "anaphylaxis": [
        "anaphylaxis",
        "anaphylactic",
        "throat closing",
        "throat is closing",
        "throat swelling",
        "tongue swelling",
        "severe allergic reaction",
        # Hindi
        "गला बंद हो",
        # Marathi
        "घसा बंद होत",
        # Romanized Hindi / Marathi (typed or transcribed code-mixed speech, AUD-06)
        "gala band ho",
        "gala bandh ho",
        "ghasa band hot",
    ],
    "snakebite": [
        "snakebite",
        "snake bite",
        "snake bites",
        "snake bit",
        "bitten by a snake",
        "bitten by snake",
        "bitten by a cobra",
        "bitten by a viper",
        "bitten by a krait",
        # Hindi
        "सर्पदंश",
        "सांप ने काट",
        "सांप काट",
        "साँप ने काट",
        "साँप काट",
        # Marathi
        "साप चावला",
        "सापाने चावा",
        "सापाने दंश",
        # Romanized Hindi / Marathi (typed or transcribed code-mixed speech, AUD-06)
        "sarpdansh",
        "sarp dansh",
        "saap chavla",
        "saanp ne kaata",
        "saap ne kaata",
    ],
    "self_harm": [
        "suicide attempt",
        "attempted suicide",
        "suicidal",
        "kill myself",
        "end my life",
        "want to die",
        "self harm",
        "self-harm",
        "cut myself",
        # Hindi
        "आत्महत्या",
        "खुद को मार",
        "जान दे दूं",
        # Marathi
        "स्वतःला मार",
        "जीव द्यायचा",
        # Romanized Hindi / Marathi (typed or transcribed code-mixed speech, AUD-06)
        "aatmahatya",
        "khudkushi",
        "khud ko maar",
        "jeev dyaycha",
    ],
}


# Phrases that alone justify maximum confidence.
EXPLICIT_CRITICAL_KEYWORDS = {
    "heart attack",
    "crushing chest",
    "stroke",
    "face droop",
    "face drooping",
    "slurred speech",
    "can't breathe",
    "cannot breathe",
    "not breathing",
    "stopped breathing",
    "severe bleeding",
    "won't stop bleeding",
    "unconscious",
    "unresponsive",
    "snakebite",
    "सर्पदंश",
    "anaphylaxis",
    "suicide attempt",
    "दिल का दौरा",
    "हृदयविकाराचा झटका",
    "बेहोश",
    "बेशुद्ध",
    "लकवा",
    "अर्धांगवायू",
}


# Separator between words that does not cross a clause boundary.
_SEP = r"[^\w.,;:!?\n।]+"


# Natural speech puts words between the body part and the symptom ("very severe and sudden pain
# in the middle of my chest", "सीने में बहुत तेज दर्द"). The gaps below allow up to five words (seven for "pain … chest" in English), but
# never across a clause boundary, so "knee pain, chest is clear" does not match.
_DEV = r"[^\s.,;:!?।|]"  # a Devanagari (or any) word character that is not clause punctuation
_DEV_GAP = rf"(?:{_DEV}+\s+){{0,5}}?"
_BODY_PART = r"(?:दिल|सीने|छाती|हृदय)"
_PAIN_WORD = r"(?:दर्द|दबाव|जकड़न|भारीपन|वेदना|दुख|दडपण)"

_RED_FLAG_PATTERNS: dict[str, list["re.Pattern[str]"]] = {
    "cardiac": [
        # "pain in my heart", "pressure on the chest", "pain in the middle of my chest"
        re.compile(
            rf"\b(?:pain|ache|pressure|tightness|heaviness|discomfort)\b(?:{_SEP}\w+){{0,7}}?{_SEP}(?:heart|chest)\b"
        ),
        # "my chest hurts", "heart is aching", "chest has been hurting very badly"
        re.compile(
            rf"\b(?:heart|chest)\b(?:{_SEP}\w+){{0,4}}?{_SEP}(?:pain|pains|ache|aches|aching|pressure|tightness|heaviness|discomfort|hurts?|hurting|heavy|tight|squeezing|crushing)\b"
        ),
        re.compile(rf"{_BODY_PART}{_DEV}*\s+{_DEV_GAP}{_PAIN_WORD}"),
        re.compile(rf"(?:दर्द|वेदना|दडपण){_DEV}*\s+{_DEV_GAP}{_BODY_PART}"),
    ],
    "stroke": [
        # "face has gone crooked on one side" / "चेहरा एक तरफ टेढ़ा हो गया" / "चेहरा एका बाजूला वाकडा झाला"
        re.compile(rf"चेहरा{_DEV}*\s+{_DEV_GAP}(?:टेढ़ा|टेढा|वाकडा|वाकडे|लटक)"),
        # weakness or numbness on a named side: "दाएं हाथ और पैर में कमजोरी", "उजव्या हात-पायात अशक्तपणा"
        re.compile(
            rf"(?:दाएं|दायें|दाहिने|बाएं|बायें|बाईं|एक तरफ|उजव्या|डाव्या|एका बाजू){_DEV}*\s+{_DEV_GAP}(?:कमजोरी|कमज़ोरी|सुन्न|अशक्तपणा|कमजोर|बधिर)"
        ),
    ],
    "severe_bleeding": [
        # "खून ... नहीं रुक रहा" with words between; "रक्त ... थांबत नाही"
        re.compile(rf"(?:खून|रक्त){_DEV}*\s+{_DEV_GAP}(?:नहीं रुक|नहीं थम|थांबत नाही)"),
    ],
    "snakebite": [
        re.compile(rf"\bsnake\b(?:{_SEP}\w+){{0,4}}?{_SEP}(?:bit|bitten|bite|bites)\b"),
        # "सांप ने पैर में काट लिया"
        re.compile(rf"(?<!\S)(?:सांप|साँप|सर्प){_DEV}*\s+{_DEV_GAP}काट"),
        # "सापाने पायाला चावा घेतला"
        re.compile(rf"(?<!\S)(?:साप|सर्प){_DEV}*\s+{_DEV_GAP}(?:चावा|चावल|दंश)"),
    ],
    "breathing_distress": [
        re.compile(
            rf"\b(?:can'?t|cannot|unable to|hard to|difficult to|struggling to|trouble)\b(?:{_SEP}\w+){{0,3}}?{_SEP}(?:breathe|breathing)\b"
        ),
        re.compile(rf"सांस{_DEV}*\s+{_DEV_GAP}(?:तकलीफ|दिक्कत|फूल|नहीं ले|रुक)"),
        re.compile(rf"श्वास{_DEV}*\s+{_DEV_GAP}(?:त्रास|अडचण|येत नाही|कोंड|बंद)"),
    ],
}

# Romanized Hindi and Marathi, as typed or transcribed from code-mixed speech (AUD-06): "seene mein dard",
# "saans phool rahi hai", "chhatit dukhtay". Spelling varies a great deal, so these are patterns, not a list of
# sentences. They only ever add emergencies (INV-2); a worker's wording that none of them knows still reaches the model.
_LAT_BODY = r"(?:seene|seena|sine|sina|chhati|chhaati|chhatee|chaati|chati|dil|hriday|hridaya)\w*"
_LAT_PAIN = r"(?:dard|dardh|dukh\w*|bhaari|bhari|bharipan|dabav|dabaav|dabaaw|jakdan|jakad\w*|ghutan|vedna|vedana|dadpan|daadpan|jalan)"
_LAT_NO = r"(?:nahi|nahin|nahee|naahi)"
_ROMANIZED_PATTERNS: dict[str, list["re.Pattern[str]"]] = {
    "cardiac": [
        re.compile(rf"\b{_LAT_BODY}\b(?:{_SEP}\w+){{0,5}}?{_SEP}{_LAT_PAIN}\b"),
        re.compile(rf"\b{_LAT_PAIN}\b(?:{_SEP}\w+){{0,5}}?{_SEP}{_LAT_BODY}\b"),
    ],
    "breathing_distress": [
        re.compile(
            rf"\b(?:saans|saanse|sans|swas|shwas|shvas)\b(?:{_SEP}\w+){{0,3}}?{_SEP}"
            r"(?:phool\w*|phul\w*|takleef|taklif|dikkat|ghut\w*|ruk\w*|band|tras|trass|adchan|kond\w*)\b"
        ),
        re.compile(rf"\b(?:saans|sans|swas|shwas)\b{_SEP}{_LAT_NO}{_SEP}(?:aa|aati|aata|le|lia|li)\b"),
    ],
    "severe_bleeding": [
        re.compile(
            rf"\b(?:khoon|khun|rakt|rakta)\b(?:{_SEP}\w+){{0,4}}?{_SEP}{_LAT_NO}{_SEP}(?:ruk|thamb|thamn|band)\w*"
        ),
        re.compile(rf"\b(?:khoon|khun|rakt|rakta)\b{_SEP}(?:thamb|thaamb)\w*{_SEP}{_LAT_NO}"),
    ],
    "snakebite": [
        re.compile(
            rf"\b(?:saanp|sanp|saap|saapane|sapane|sarp)\w*\b(?:{_SEP}\w+){{0,4}}?{_SEP}(?:kaat\w*|kat\w*|chavl\w*|chaval\w*|chava|dansh\w*)\b"
        ),
    ],
}
# "दौरा पड़ा" is a fit, but "दिल का दौरा पड़ा" is a heart attack. The seizure phrase must not claim the heart attack.
_ROMANIZED_PATTERNS["seizure"] = [
    re.compile(r"(?<!दिल का )(?<!दिल के )(?<!हृदय का )(?<!हार्ट )दौरा\s+(?:पड़|आया|आने|आ\s+गया)"),
]
for _category, _compiled in _ROMANIZED_PATTERNS.items():
    _RED_FLAG_PATTERNS.setdefault(_category, []).extend(_compiled)

UNCERTAINTY_MARKERS = (
    "maybe",
    "might",
    "not sure",
    "unclear",
    "possibly",
    "i think",
    "could be",
    "unsure",
    "शायद",
    "पता नहीं",
    "कदाचित",
    "माहित नाही",
)


# A negation word followed by at most two words directly before the finding,
# within the same clause: "no chest pain", "denies any chest pain", "बिना दर्द के", "bina dard ke".
_NEGATION_RE = re.compile(
    r"\b(?:no|not|without|denies|denied|deny|negative for|no signs? of|free of|bina)\s+(?:\w+\s+){0,2}$"
    r"|(?<!\S)(?:बिना)\s+(?:\S+\s+){0,2}$"
)

# Hindi, Marathi and romanized negation comes AFTER the finding: "सीने में दर्द नहीं है", "छातीत दुखत नाही",
# "seene mein dard nahi hai". It is read narrowly on purpose. The negator must directly follow the finding (a word
# of its own suffix and a few emphatic words are allowed) and close the clause, so that
#   "दर्द नहीं रुक रहा" / "वेदना थांबत नाही" ("the pain is not stopping"), "दिल का दौरा तो नहीं" ("isn't it a heart
#   attack"), "pain nahi ruk raha"
# are NOT negations and stay emergencies. A question word earlier in the clause ("क्या ... नहीं है") cancels it too,
# and a "?" never closes a negation. Anything the pattern does not recognise is left as a finding: it can only
# over-triage, never miss (INV-2).
_NO_WORD = r"(?:नहीं|नही|नाही|नव्हता|नव्हती|नव्हते|nahi|nahin|nahee|naahi)"
_EMPHASIS = r"(?:(?:कोई|कुछ|बिल्कुल|बिलकुल|बिल्कुल भी|ज़रा भी|जरा भी|अजिबात|मुळीच|koi|bilkul|zara bhi|jara bhi|ajibat)\s+)?"
_BE_WORD = (
    r"(?:हो रहा|हो रही|हो रहे|होता|होती|होत|है|हैं|था|थी|थे|आहे|आहेत|"
    r"ho raha|ho rahi|hota|hoti|hai|hain|tha|thi|ahe|aahe|aahet)"
)
_POST_NEGATION_RE = re.compile(rf"^[^\s.,;:!?\n।|]*\s*{_EMPHASIS}{_NO_WORD}(?:\s+{_BE_WORD})*\s*(?:[.,;:!\n।|]|$)")
_QUESTION_WORD_RE = re.compile(r"(?<!\S)(?:क्या|काय|कहीं|कुठे|kya|kahin)(?!\S)")

_CLAUSE_END = ".,;:!?\n।"

# History context (FUS-05). A finding that sits in a clause which says it is remote in time or family history is
# not treated as happening now, but it is never dismissed: the result is MEDIUM at least, never LOW.
# Deliberately NOT a history cue: a bare "had" ("my father had chest pain") or "months/weeks ago". An ASHA worker
# narrates a patient in the past tense all the time, and a stroke three weeks ago is not remote. Only an explicit
# remote cue demotes a finding, and any sign that it is happening now keeps it a present emergency.
_HISTORY_RE = re.compile(
    r"\b(?:history of|family history|history is positive|runs in (?:the|my) family|(?:last|previous|prior) (?:year|decade)"
    r"|years? ago|decades? ago|long ago|many years|in (?:19|20)\d\d|as a (?:child|kid)|childhood|previously"
    r"|in the past|used to have|was treated for|recovered from|died of|died from|passed away (?:from|of|due to))\b"
    r"|पिछले (?:साल|वर्ष)|साल पहले|वर्ष पहले|बरसों पहले|सालों पहले|इतिहास|बचपन|मृत्यु हुई"
    r"|गेल्या वर्षी|मागच्या वर्षी|वर्षांपूर्वी|वर्षापूर्वी|लहानपणी|पूर्वी"
)
_ONGOING_RE = re.compile(
    r"\b(?:now|currently|right now|at the moment|today|tonight|this (?:morning|afternoon|evening|week)|last night"
    r"|yesterday|since|started|began|suddenly|just|still|again|having|keeps|ongoing|worse|worsening|hours?|minutes?"
    r"|days?|while|when|with)\b"
    r"|अभी|अब\b|आज|कल|अचानक|फिर से|रहा है|रही है|रहे हैं|घंटे|मिनट|सुबह से|रात से|इस समय"
    r"|आत्ता|आता\b|काल|पुन्हा|होत आहे|तासां|मिनिटां|सकाळपासून|रात्रीपासून"
)


def _keyword_regex(keyword: str) -> "re.Pattern[str]":
    escaped = re.escape(keyword)
    if keyword.isascii():
        return re.compile(rf"(?<![a-z]){escaped}(?![a-z])")
    return re.compile(escaped)


_RED_FLAG_KEYWORD_REGEXES: dict[str, list[tuple[str, "re.Pattern[str]"]]] = {
    category: [(kw, _keyword_regex(kw)) for kw in keywords] for category, keywords in RED_FLAG_KEYWORDS.items()
}


def _normalize_symptom_text(text: str | None) -> str:
    return str(text or "").lower().replace("’", "'").replace("‘", "'")


def _is_negated(text: str, start: int, end: int | None = None) -> bool:
    window = text[max(0, start - 40) : start]
    clause = re.split(r"[.,;:!?\n।]", window)[-1]
    if _NEGATION_RE.search(clause):
        return True
    if end is None or _QUESTION_WORD_RE.search(clause):
        return False
    # Negation that follows the finding (Hindi, Marathi, romanized): read in the clause tail, up to its end mark.
    # (The pattern's clause end does not include "?", so a question never closes a negation.)
    return bool(_POST_NEGATION_RE.match(text[end : end + 60]))


_CLAUSE_END_RE = re.compile(r"[.,;:!?\n।]")


def _clause_index(boundaries: list[int], position: int) -> int:
    return bisect.bisect_right(boundaries, position)


def _clause_text(text: str, boundaries: list[int], index: int) -> str:
    start = boundaries[index - 1] + 1 if index else 0
    end = boundaries[index] if index < len(boundaries) else len(text)
    return text[start:end]


def _distinct_spans(spans: list[tuple[int, int]]) -> int:
    """How many separate phrases: overlapping matches of the same words (two tables naming one phrase) count once."""
    count, reach = 0, -1
    for start, end in sorted(spans):
        if start >= reach:
            count += 1
        reach = max(reach, end)
    return count


def _remote_clauses(text: str, findings: list[tuple[str, str, int, int]]) -> set[int]:
    """The clauses whose findings are remote or family history (FUS-05).

    A clause qualifies only when it carries an explicit remote cue, nothing in it says "now", AND it holds exactly
    one finding. A second, different finding in the same clause might be the one happening now ("saans phool rahi
    hai, pichhle saal dil ka daura pada tha"), and a cue must never be allowed to lower it (INV-2).
    """
    boundaries = [m.start() for m in _CLAUSE_END_RE.finditer(text)]
    by_clause: dict[int, list[tuple[int, int]]] = {}
    for _, _, start, end in findings:
        by_clause.setdefault(_clause_index(boundaries, start), []).append((start, end))
    remote = set()
    for index, spans in by_clause.items():
        clause = _clause_text(text, boundaries, index)
        if _HISTORY_RE.search(clause) and not _ONGOING_RE.search(clause) and _distinct_spans(spans) == 1:
            remote.add(index)
    return remote


def _findings(text: str) -> list[tuple[str, str, int, int]]:
    """Every unnegated finding as ``(category, name, start, end)``, in table order."""
    found: list[tuple[str, str, int, int]] = []
    for category, keyword_regexes in _RED_FLAG_KEYWORD_REGEXES.items():
        candidates = [(kw, regex) for kw, regex in keyword_regexes]
        candidates += [(None, pattern) for pattern in _RED_FLAG_PATTERNS.get(category, [])]
        for keyword, regex in candidates:
            for match in regex.finditer(text):
                if not _is_negated(text, match.start(), match.end()):
                    found.append((category, keyword or match.group(0), match.start(), match.end()))
    return found


def evaluate_red_flag_guardrail(patient_text: str) -> dict[str, Any]:
    """Evaluate high-risk red flags before any model-based triage."""
    text = _normalize_symptom_text(patient_text)

    findings = _findings(text)
    boundaries = [m.start() for m in _CLAUSE_END_RE.finditer(text)]
    remote = _remote_clauses(text, findings)
    category_matches: dict[str, list[str]] = {}
    history_matches: dict[str, list[str]] = {}
    for category, name, start, _ in findings:
        bucket = history_matches if _clause_index(boundaries, start) in remote else category_matches
        names = bucket.setdefault(category, [])
        if name not in names:
            names.append(name)
    # A category with a standing finding anywhere is simply present; history only describes what is left.
    history_matches = {c: names for c, names in history_matches.items() if c not in category_matches}

    matched_categories = list(category_matches.keys())
    total_matches = sum(len(v) for v in category_matches.values())
    has_uncertainty = any(marker in text for marker in UNCERTAINTY_MARKERS)
    explicit_critical_hit = any(kw in EXPLICIT_CRITICAL_KEYWORDS for kws in category_matches.values() for kw in kws)

    confidence = 0.0
    if explicit_critical_hit:
        confidence = 0.95
    elif len(matched_categories) >= 2 or total_matches >= 3:
        confidence = 0.88
    elif total_matches >= 1:
        confidence = 0.8

    guardrail_hit = total_matches >= 1
    ambiguous = guardrail_hit and has_uncertainty
    if ambiguous:
        confidence = max(confidence, 0.7)

    reasons = []
    for category in matched_categories:
        sample = ", ".join(category_matches[category][:3])
        reasons.append(f"Red-flag {category.replace('_', ' ')} indicators detected: {sample}.")
    if ambiguous:
        reasons.append(
            "Symptoms are ambiguous but suggest possible emergency risk; conservative safety guidance applied."
        )

    # FUS-05: findings that are only remote or family history do not make an emergency, but never count as "nothing".
    history_hit = bool(history_matches) and not guardrail_hit
    return {
        "apply_guardrail": guardrail_hit,
        "guardrail_hit": guardrail_hit,
        "ambiguous": ambiguous,
        "confidence": confidence,
        "matched_categories": matched_categories,
        "matched_keywords": category_matches,
        "reasons": reasons,
        "history_hit": history_hit,
        "history_categories": list(history_matches) if history_hit else [],
    }


def build_guardrail_triage(red_flag: dict[str, Any], language: str | None = None) -> dict[str, Any]:
    lang = normalize_language(language)
    reasons = localize_guardrail_reasons(red_flag, lang)
    actions_map = {
        "en": [
            f"Call {EMERGENCY_NUMBERS.get('ambulance', '108')} immediately if severe symptoms are present.",
            "Proceed to the nearest emergency department now.",
            "Keep the patient under observation and avoid delays in transport.",
        ],
        "hi": [
            f"अगर गंभीर लक्षण हों तो तुरंत {EMERGENCY_NUMBERS.get('ambulance', '108')} पर कॉल करें।",
            "सबसे नजदीकी इमरजेंसी विभाग अभी जाएं।",
            "मरीज को निगरानी में रखें और परिवहन में देरी न करें।",
        ],
        "mr": [
            f"लक्षण गंभीर असतील तर त्वरित {EMERGENCY_NUMBERS.get('ambulance', '108')} वर कॉल करा.",
            "ताबडतोब जवळच्या इमर्जन्सी विभागात जा.",
            "रुग्णावर नजर ठेवा आणि वाहतुकीला उशीर करू नका.",
        ],
    }
    actions = actions_map.get(lang, actions_map["en"])
    return normalize_triage(
        {
            "urgency": "high",
            "reasons": reasons,
            "actions": actions,
            "specialist": "emergency medicine",
            "confidence": red_flag.get("confidence", 0.85),
        }
    )


def compose_guardrail_response_text(
    red_flag: dict[str, Any],
    triage_data: dict[str, Any],
    language: str | None = None,
) -> str:
    lang = normalize_language(language)
    category_text = localize_guardrail_categories(red_flag.get("matched_categories", []), lang)
    if not category_text:
        category_text = "high-risk symptoms" if lang == "en" else "उच्च जोखिम लक्षण" if lang == "hi" else "उच्च धोका लक्षणे"

    urgency_label = localize_urgency_label(lang, triage_data.get("urgency", "high"))
    ambulance = EMERGENCY_NUMBERS.get("ambulance", "108")
    if lang == "hi":
        return (
            f"आपातकालीन सुरक्षा चेतावनी: संभव {category_text}. "
            f"तात्कालिकता {urgency_label} है. "
            f"अभी {ambulance} पर कॉल करें या तुरंत नजदीकी इमरजेंसी रूम जाएं."
        )
    if lang == "mr":
        return (
            f"आपत्कालीन चेतावणी: शक्य {category_text}. "
            f"तातडी {urgency_label} आहे. "
            f"आत्ताच {ambulance} वर कॉल करा किंवा तात्काळ जवळच्या इमर्जन्सी कक्षात जा."
        )
    return (
        f"Emergency safety alert: possible {category_text}. "
        f"Urgency is {triage_data.get('urgency', 'high')}. "
        f"Call {ambulance} now or go to the nearest emergency room immediately."
    )


def build_emergency_action_block(red_flag: dict[str, Any], language: str | None = None) -> dict[str, Any]:
    lang = normalize_language(language)
    ambulance = EMERGENCY_NUMBERS.get("ambulance", "108")
    mental_health = EMERGENCY_NUMBERS.get("mental_health")
    categories = red_flag.get("matched_categories", [])

    immediate_actions_map = {
        "en": [
            f"Call {ambulance} immediately.",
            "Stay calm and wait for the emergency team.",
            "Do not drive yourself to the hospital.",
        ],
        "hi": [
            f"तुरंत {ambulance} पर कॉल करें।",
            "शांत रहें और आपातकालीन टीम का इंतज़ार करें।",
            "खुद अस्पताल वाहन न चलाएं।",
        ],
        "mr": [
            f"त्वरित {ambulance} वर कॉल करा.",
            "शांत राहा आणि आपत्कालीन पथकाची प्रतीक्षा करा.",
            "स्वतः वाहन चालवून हॉस्पिटलला जाऊ नका.",
        ],
    }
    immediate_actions = list(immediate_actions_map.get(lang, immediate_actions_map["en"]))

    if red_flag.get("ambiguous"):
        immediate_actions.insert(
            0,
            {
                "hi": "लक्षण स्पष्ट नहीं हैं; सुरक्षा के लिए आपातकालीन सलाह दी जा रही है।",
                "mr": "लक्षण स्पष्ट नाहीत; सुरक्षिततेसाठी आपत्कालीन मार्गदर्शन दिले आहे.",
            }.get(lang, "Symptoms are uncertain; using conservative emergency-first guidance for safety."),
        )

    emergency_numbers = {
        "ambulance": ambulance,
        "emergency": EMERGENCY_NUMBERS.get("emergency", "112"),
    }
    if "self_harm" in categories and mental_health:
        emergency_numbers["mental_health"] = mental_health
        immediate_actions.append(
            {
                "hi": f"व्यक्ति को अकेला न छोड़ें। मानसिक स्वास्थ्य हेल्पलाइन: {mental_health}।",
                "mr": f"व्यक्तीला एकटे सोडू नका. मानसिक आरोग्य हेल्पलाइन: {mental_health}.",
            }.get(lang, f"Do not leave the person alone. Mental health helpline: {mental_health}.")
        )

    return {
        "type": "emergency_guardrail",
        "triggered": bool(red_flag.get("apply_guardrail")),
        "confidence": float(red_flag.get("confidence", 0.9)),
        "matched_categories": categories,
        "matched_keywords": red_flag.get("matched_keywords", {}),
        "reasoning": localize_guardrail_reasons(red_flag, lang),
        "time_sensitivity": "immediate",
        "call_ambulance": True,
        "emergency_numbers": emergency_numbers,
        "immediate_actions": immediate_actions,
    }
