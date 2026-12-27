"""
Red-flag concepts: the life-threatening warning signs the rules look for, in
English, Hindi, Marathi and Hindi/Marathi typed in English letters.

Each warning sign is built from ideas (a body part and a problem, a poison and
"swallowed") rather than from whole sentences. Denied findings and clearly old
illness are removed first. The lists are a safety net and are not complete: a
miss here is not a reassurance.

Level 1 means an immediate threat to life; level 2 means emergency care now.
Both tell the patient to call an ambulance.
"""

import re
import unicodedata
from typing import Any, Dict, List

from .text_rules import current_complaint, has_term, normalize_text, split_sentences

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


def _compile(pattern: str) -> "re.Pattern[str]":
    # \b is unreliable in Devanagari, so every Devanagari word in a pattern is
    # anchored to a word start here. Otherwise "पसीना" (sweat) contains "सीना" (chest).
    pattern = unicodedata.normalize("NFC", pattern)
    return re.compile(re.sub(r"(?<![\u0900-\u097F])(?=[\u0900-\u097F])", "(?<![\u0900-\u097F])", pattern))


# ---------------------------------------------------------------------------
# Ideas. Each is every common way of saying one thing.
# ---------------------------------------------------------------------------

# The lookahead after "दिल" keeps "दिल्ली" (Delhi) from reading as "heart".
_CHEST = (
    r"\b(?:chest|heart|breast\s*bone)\b|सीने|सीना|छाती|दिल(?!\u094d)|हृदय|"
    r"\b(?:seene|sine|seena|chh?aa?ti(?:t|et)?|dil)\b"
)
_PAIN = (
    r"\b(?:pain\w*|ach(?:e|es|ing)|hurt\w*|pressure|tight\w*|heav(?:y|iness)|squeez\w*|tight\s+band|crushing|crushed|weight)\b|"
    r"दर्द|दबाव|जकड़|भारी|वजन|वेदना|दुख|दडपण|दाब|जडपणा|जड\s+वाट|जलन.{0,30}पसीन|कळ|"
    r"\b(?:dard|dabav|dabaav|jakdan|bhari|bhaari|wajan|vajan|vedana|dukh\w*|dadpan)\b"
)
_SEVERE = (
    r"\b(?:severe|crushing|unbearable|worst|excruciating|terrible|very\s+bad|bahut|khup)\b|"
    r"बहुत|खूप|तेज|असहनीय|असह्य|भयंकर|जोर"
)
_FACE = r"\b(?:face|mouth|smile|muh|munh|mooh|tond|cheh?a?ra)\b|मुंह|चेहरा|चेहरे|चेहऱ|तोंड"
_CROOKED = (
    r"\b(?:droop\w*|lopsided|hanging|crooked|twisted|sagg\w*|one\s+side|not\s+moving|(?:won't|will\s+not|cannot|can't|doesn't)\s+move|"
    r"tedh[aio]|vakd\w*|wakd\w*)\b|टेढ़|लटक|वाकड|हिल\s+नहीं|हलत\s+नाही"
)
_LIMB = r"\b(?:arms?|hands?|legs?|haa?th|pair|paay)\b|हाथ|पैर|हात|पाय|बांह"
_CANNOT_MOVE = (
    r"\b(?:not\s+moving|(?:won't|will\s+not|cannot|can't|unable\s+to)\s+(?:move|lift|raise|feel)|paraly[sz]\w*)\b|"
    r"नहीं\s+उठ|नहीं\s+हिल|उचलत\s+नाही|उचलता\s+येत\s+नाही|हलत\s+नाही"
)
_ONE_LIMB = (
    r"(?:बाएं|बायें|बायां|दाएं|दायें|दायां|दाहिने|दाहिना|डाव्या|डावा|उजव्या|उजवा)\s+(?:हाथ|पैर|हात|पाय)"
)
# "कमजोरी नहीं है" (no weakness) closes the clause and is a denial.
_WEAK_OR_NUMB = (
    r"(?:सुन्न|कमजोर|अशक्त|बधिर)(?!\S*\s+(?:नहीं|नाही)(?:\s+(?:है|आहे))?\s*(?:$|[,;]))|ताकत\s+नहीं|ताकद\s+नाही"
)
_CONFUSED = (
    r"\b(?:confus(?:ed(?!\s+(?:about|which|whether|regarding|by))|ion)|disoriented|delirious|"
    r"(?:talking|speaking)\s+nonsense|not\s+making\s+sense|not\s+recogni[sz]\w*|behaving\s+strangely|bahki|badbad\w*)\b|"
    r"बहकी|बहका|बड़बड़|भ्रमित|पहचान\s+नहीं|बरळ|ओळखत\s+नाही|गोंधळल"
)
_PASSED_OUT = (
    r"\b(?:unconscious|unresponsive|not\s+(?:responding|waking)|won't\s+wake|(?:hard|difficult|unable)\s+to\s+wake|"
    r"cannot\s+be\s+woken|passed\s+out|collapsed|behosh\w*|beshu?dd?h)\b|बेहोश|बेशुद्ध|होश\s+में\s+नहीं|शुद्धीवर\s+नाही|शुद्ध\s+हरप|होश\s+नहीं|"
    r"\b(?:can't|cannot|can\s+not|could\s+not|couldn't|unable\s+to)\s+wake\s+(?:him|her|them|(?:my|the|our)\s+\w+)\b|"
    # "does not respond to antibiotics" is about a treatment, not a person.
    r"\b(?:does\s+not|doesn't|did\s+not|didn't|won't)\s+respond\b(?!\s+to\s+(?!us\b|me\b|voice|touch|(?:his|her)\s+name))|"
    r"जगा\s+नहीं\s+पा|(?:बुलाने|पुकारने|हिलाने)\s+पर\s+(?:भी\s+)?(?:कोई\s+)?जवाब\s+नहीं|कोई\s+जवाब\s+नहीं\s+दे|"
    r"प्रतिसाद\s+देत\s+नाही|(?:त्याला|तिला|त्यांना)\s+(?:\S+\s+)?उठवू\s+शकत\s+नाही"
)
_DROWSY = r"\b(?:very\s+(?:drowsy|sleepy)|drowsy|lethargic)\b|बहुत\s+नींद|सुस्त|गुंगी"
# "blood pressure", "blood sugar", "blood test" and a shortage of blood are not bleeding.
_BLOOD = (
    r"\b(?:blood(?!\s*(?:pressure|sugar|test|report|group|count))|bleeding|khoo?n(?!\s+(?:ki|ka)\s+(?:kami|jaanch|test))|"
    r"rakta?(?!\s*(?:dab|chap|sharkara)))\b|"
    r"ब्लीडिंग|खून(?!\s+(?:की|का)\s+(?:कमी|जांच|टेस्ट|रिपोर्ट))|रक्त(?!\s*(?:दाब|चाप|शर्करा|गट|तपास|चाचणी))"
)
_A_LOT = (
    r"\b(?:heavy|heavily|a\s+lot|lots|too\s+much|profus\w*|severe|massive|spurt\w*|gush\w*|pour\w*|soak\w*|"
    r"not\s+stopping|(?:won't|will\s+not|doesn't)\s+stop|bahut|zyada|jyada|khup|jaa?st|beh|vahat|"
    r"nahi\s+(?:ruk\w*|tham\w*)|(?:ruk|band|thamb\w*)\s+nahi)\b|"
    r"बहुत|ज्यादा|जोरदार|भारी|अत्यधिक|खूप|जास्त|भरपूर|बह\s*रहा|बहता|बंद\s+नहीं|रुक\s+नहीं|नहीं\s+रुक|थांबत\s+नाही|"
    r"धार(?:\s|$)|वाहत|जात\s+आहे|येत\s+आहे|निकल"
)
_VOMIT = r"\b(?:vomit\w*|ulti)\b|उल्टी|उल्टियां|उलटी|उलट्या|ओकारी"
_PREGNANT = r"\b(?:pregnan\w*|garbhvati|garodar)\b|गर्भवती|गर्भ|गरोदर|प्रेगनेंट|प्रेग्नेंट"
_BIRTH = r"\b(?:deliver(?:y|ed)|childbirth|gave\s+birth|after\s+birth)\b|डिलीवरी|डिलिव्हरी|प्रसव|बच्चा\s+होने|बाळंत|प्रसूती"
_PREGNANCY_DANGER = (
    rf"{_BLOOD}|\b(?:fits?|seizures?|convulsion\w*|water\s+(?:broke|broken|leaking)|(?:severe|bad)\s+headache|"
    r"blurr(?:ed|y)\s+vision|(?:vision|sight)\s+(?:is\s+)?blurr\w*|swelling\s+of\s+(?:the\s+)?(?:hands?|face)|"
    r"(?:severe|bad)\s+(?:abdominal|stomach|belly)\s+pain|baby\s+(?:is\s+)?not\s+moving)\b|"
    r"पानी\s+की\s+थैली|पाणी\s+गेल|दौरा\s+पड़|झटके|तेज\s+(?:सिरदर्द|सिर\s+दर्द)|धुंधला|अंधुक|बच्चा\s+हिल\s+नहीं|बाळ\s+हलत\s+नाही|"
    r"पेट\s+में\s+(?:बहुत\s+)?तेज\s+दर्द|पोटात\s+(?:खूप|तीव्र)"
)
_MISSED_PERIOD = (
    r"\b(?:missed\s+(?:her\s+|my\s+|a\s+)?period|period\s+(?:is\s+)?(?:late|missed))\b|"
    r"माहवारी\s+(?:रुक|बंद|नहीं)|पीरियड\s+(?:नहीं|मिस)|पाळी\s+(?:चुक|आली\s+नाही)"
)
_BELLY = r"\b(?:belly|abdomen|abdominal|stomach|tummy|pelvi\w+)\b|पेट|पोट"
_HEAD = r"\bheadache\b|सिरदर्द|सिर\s+दर्द|सिर\s+में\s+(?:\S+\s+){0,2}?दर्द|डोकेदुखी|डोके\s+दुख|डोक्यात\s+(?:\S+\s+){0,2}?(?:दुख|वेदना)|\bsir\s*dard\b"
_POISON = (
    r"\b(?:pesticides?|insecticides?|poison\w*|weed\s*killer|herbicide|bleach|kerosene|petrol|diesel|acid|phenyl|"
    r"detergent|thinner|(?:floor|toilet|drain)\s*cleaner|sanitizer|naphthalene|mosquito\s+(?:liquid|repellent)|turpentine|rat\s*kill\w*|zeh?e?ar|zehar|ja?har|jeher|vish|kee?tnashak)\b|"
    r"ज़हर|जहर|विष(?!य|ाण)|कीटनाशक|कीटकनाशक|तणनाशक|फिनाइल|फिनाईल|तेजाब|रॉकेल|केरोसिन|उंदीर\s+मारायच"
)
_SWALLOWED = (
    r"\b(?:drank|drunk|drink\w*|swallow\w*|ate|eaten|consum\w*|took|taken|pi\s*liy\w*|pee\s*liy\w*|kha\s*liy\w*|"
    r"piy\w*|py?ay\w*)\b|पी\s*ली|पी\s*लिय|पिया|खा\s*लिय|खा\s*ली|खाल्ल|निगल|प्याय|पिले|गिळ|घेतल"
)
_MEDICINE = r"\b(?:pills?|tablets?|capsules?|medicines?|goli\w*|dawai|davai)\b|गोलियां|गोलियाँ|गोली|गोळ्या|दवाइयां|औषध"
_SLEEPING_PILL = r"\bsleep(?:ing)?[\s-]+(?:pills?|tablets?)\b|नींद\s+की\s+(?:\S+\s+){0,2}?(?:गोलियां|गोलियाँ|गोली|दवा)|झोपेच्या\s+(?:\S+\s+){0,2}?(?:गोळ्या|गोळी|औषध)|\bneend\s+ki\b"
_TOO_MANY = r"\b(?:many|a\s+lot\s+of|lots\s+of|whole|entire|all\s+(?:the|my|his|her|of)|handful|strip|bottle|too\s+many|bahut|saar[ei])\b|बहुत|सारी|सारे|पूरी|खूप|सगळ्या|सर्व|पूर्ण"
_SPRAY = r"\b(?:spray\w*|crops?|farm\w*|field)\b|छिड़काव|फवार|खेत|शेत"
_FROTH = r"\b(?:drool\w*|saliva|froth\w*|foam\w*)\b|लार|झाग|लाळ|फेस\s+येत"
_BURNS = r"\b(?:burns|burnt|burned|burn\s+injur\w*|fire|scald\w*)\b|जल\s+(?:गया|गई|गए)|झुलस|भाज(?:ला|ली|ले)|आग\s+(?:लग|लाग)"
_AIRWAY = rf"{_FACE}|\b(?:neck|throat|chest|lips|nose)\b|गला|गले|चेहर|घसा|सीने|छाती"
_HOARSE = r"\b(?:hoarse\w*|voice\s+(?:has\s+)?(?:changed|become)|soot|inhaled\s+smoke)\b|आवाज\s+(?:बैठ|बदल)|आवाज\s+घोग"
_SWELLING = r"\b(?:swoll\w*|swell\w*)\b|सूज|सुज|फूल\s+गय|फुगल"
_MOUTH_PARTS = r"\b(?:tongue|lips?|throat|face|jeebh)\b|जीभ|होंठ|ओठ|गला|घसा|चेहर"
_STING = r"\b(?:sting|stung|bee|wasp|allerg\w*)\b|मधुमक्खी|ततैया|मधमाशी|गांधील|एलर्जी|अॅलर्जी"
_WHOLE_BODY = (
    r"\bwhole\s+body\b|\ball\s+over\s+(?:the\s+)?body\b|\bvoice\s+(?:has\s+)?chang\w*|पूरे\s+शरीर|संपूर्ण\s+अंग|अंगभर"
)
_FLUID_LOSS = (
    r"\b(?:loose\s+motions?|diarrh?oea|diarrhea|vomit\w*|watery\s+stools?|dast|julab|ulti)\b|"
    r"दस्त|उल्टी|उल्टियां|जुलाब|हगवण|उलट्या|उलटी"
)
_DRIED_OUT = (
    r"\b(?:sunken\s+eyes|no\s+(?:urine|tears|wet\s+napp\w+)|not\s+(?:passed|passing)\s+urine|"
    r"not\s+drinking|unable\s+to\s+drink|cannot\s+drink|very\s+(?:drowsy|sleepy)|floppy)\b|"
    r"आंखें\s+धंस|धंसी\s+आंख|पेशाब\s+नहीं|पानी\s+नहीं\s+पी|डोळे\s+खोल|लघवी\s+(?:नाही|झाली\s+नाही)|पाणी\s+पीत\s+नाही"
)
_HOT_WEATHER = r"\b(?:heat|sun|sunstroke|hot\s+weather|loo|4\d\s*(?:degrees?|°))\b|गर्मी|धूप|लू\s+लग|उन्ह|ऊन|उष्णता|उष्मा"
_HOT_DRY = r"\bhot\s+and\s+dry\b|\b(?:not|stopped)\s+sweating\b|पसीना\s+नहीं|घाम\s+येत\s+नाही"
_SUGAR = r"\b(?:diabet\w*|insulin|sugar|madhumeh)\b|मधुमेह|डायबिटीज|डायबेटीस|शुगर|इंसुलिन|इन्सुलिन|साखर"
_SHAKY = r"\b(?:shak\w*|trembl\w*)\b|कांप|थरथर"
_SWEATY = r"\b(?:sweat\w*)\b|पसीन|घाम"
_SUGAR_CRISIS = rf"{_CONFUSED}|{_PASSED_OUT}|{_DROWSY}|\bfruity\b|\bbreathing\s+(?:very\s+)?deep"
_CHILD = r"\b(?:baby|infant|newborn|toddler|bachch?a|bachch?e|baal)\b|शिशु|बच्च|नवजात|बाळ"
_HURT_HEAD = (
    r"\b(?:head\s+injur\w*|hit\s+(?:his|her|my|the)\s+head|fell\b.{0,25}\b(?:roof|height|stairs|terrace|tree|building))\b|"
    r"सिर\s+(?:में\s+)?(?:चोट|लगी)|डोक्याला\s+(?:मार|दुखापत)|छत\s+से\s+गिर|छतावरून\s+पड"
)

_GAS = r"\bgas\b|गैस|गॅस"
_LEAK = r"\bleak\w*\b|रिसाव|लीक|गळती"
_SMELL = r"\b(?:smell\w*|vaas|badbu)\b|बदबू|गंध|वास"

# ---------------------------------------------------------------------------
# Warning signs: (level, patterns found within one sentence)
# ---------------------------------------------------------------------------

_SENTENCE_SIGNS: Dict[str, tuple] = {
    "heart_attack": (1, [
        r"\battack\s+(?:aa?la|aa?ya)\b|(?:अटैक|अटॅक)\s+(?:आला|आया)",
        r"\bheart\s+attack\b|\bcardiac\s+arrest\b|\bno\s+pulse\b|दिल\s+का\s+दौरा|हृदयविकार|हार्ट\s+(?:अटैक|अटॅक)|हार्टअटैक|हार्टअटॅक|\bdil\s+ka\s+daura\b",
        r"\b(?:tearing|ripping|ripped)\b.{0,40}\b(?:pain|back|chest|shoulder)|\b(?:pain|back|shoulder\s+blades?)\b.{0,40}\b(?:tearing|ripping|ripped)\b",
    ]),
    "cardiac": (2, _near(_CHEST, _PAIN) + [
        r"\b(?:elephant|weight|stone|brick)\b.*\b(?:on|over)\s+(?:my|his|her|the)\s+chest\b",
        # A long description between the chest and the pain, without a break.
        r"(?:सीने|छाती)\S*(?:\s+[^\s,]+){0,11}?\s+(?:दर्द|दबाव|वेदना|दुख|दडपण)",
    ] + _near(rf"{_CHEST}|{_SWEATY}|सांस|श्वास", r"घबराहट|\bghabrahat\b")),
    "breathing_distress": (1, [
        r"\b(?:can't|cannot|cant|can\s+not|unable\s+to|struggling\s+to|hard\s+to)\s+(?:\w+\s+)?(?:breathe|breath)\b",
        r"\b(?:not|no\s+longer)\s+(?:able\s+to\s+)?breath(?:e|ing)\b",
        r"\b(?:barely|hardly)\s+(?:able\s+to\s+)?(?:talk|speak|breathe)\b|\bwheez\w*\s+(?:badly|severely)\b|\b(?:severe|bad)\s+wheez",
        r"\bdrown(?:ed|ing)\b|डूब\s+(?:गया|गई|गए)|पाण्यात\s+बुड|\bdoob\s+ga",
        r"\b(?:difficulty|trouble)\s+(?:in\s+|with\s+)?breathing\b|\bbreathing\s+(?:difficulty|trouble)\b",
        r"\bshort(?:ness)?\s+of\s+breath\b|\bbreathless|\bgasping\b|\bsuffocating\b|\bchoking\b|\bdrowning\b",
        r"\bbreathing\s+(?:is\s+)?(?:very\s+|so\s+)?(?:deep|fast|rapid|heavy|heavily|noisy)",
        r"\b(?:blue\s+lips|lips\s+(?:are\s+)?(?:turning\s+)?blue|turning\s+blue)\b",
        r"सांस.{0,25}(?:तकलीफ|फूल|नहीं|रुक|कमी|दिक्कत)|दम\s*घुट|गुदमर",
        r"श्वास.{0,25}(?:त्रास|नाही|कोंड|अडचण|बंद)|दम\s*लाग",
        r"(?:गले|घशा)\S*.{0,30}(?:फंस|अटक|अडक)",
        r"(?:तेज|तेजी\s+से|जल्दी\s+जल्दी)\s+सांस|सांस\s+(?:(?:बहुत|काफी|इतनी)\s+)?तेज",
        r"(?:जलद|जोरात|वेगाने)\s+श्वास|श्वास\s+(?:(?:खूप|फार)\s+)?(?:जलद|जोरात|वेगाने)",
        r"पसली\s+(?:\S+\s+)?चल|छाती\s+(?:आत\s+ओढ|अंदर\s+धंस)",
        r"\b(?:saa?ns|shwas)\b.{0,25}\b(?:nahi|nahin|nhi|phool\w*|ful\w*|takleef|taklif|dikkat|ruk\w*|tras)\b|\bdam\s+(?:ghut|lag)|"
        r"\b(?:tez|tej)\s+saa?ns\b|\bsaa?ns\s+(?:bahut\s+)?(?:tez|tej)\b",
    ]),
    "stroke": (1, _near(_FACE, _CROOKED) + _near(_LIMB, _CANNOT_MOVE, 4) + [
        r"\bfacial\s+droop",
        r"\bslurr(?:ed|ing|y)\b|\b(?:talking|speaking|speech)\s+(?:is\s+)?(?:funny|strange\w*|garbled|weird\w*)\b",
        r"\b(?:can't|cannot|unable\s+to)\s+(?:speak|talk|move\s+(?:my|his|her|one)\s+(?:\w+\s+)?side)\b",
        r"\bwords?\b.{0,20}\b(?:wrong|jumbled|mixed\s+up|garbled)\b|\b(?:weak\w*|numb\w*)\b.{0,25}\bone\s+side\b|\bone\s+side\b.{0,25}\b(?:weak\w*|numb\w*)\b",
        r"\bone\s+(?:arm|leg|hand)\s+(?:is\s+|has\s+gone\s+)?(?:weak|numb)",
        r"(?:एक\s+तरफ|एका\s+बाजू).{0,25}(?:कमजोर|सुन्न|अशक्त|बधिर)",
        r"\bnumbness\b|\bparaly[sz]\w*|\bstroke\b|स्ट्रोक",
        rf"(?:{_ONE_LIMB})\S*(?:\s+[^\s,]+){{0,4}}?\s+(?:{_WEAK_OR_NUMB})",
        r"^(?!.*लहानपणा).*बोलणे\s+(?:\S+\s+)?अडखळ",
        r"लकवा|अर्धांगवायू|पक्षाघात",
        r"\b(?:cannot|can't|unable\s+to)\s+see\b.{0,25}\beye\b|\b(?:sudden\w*)\b.{0,30}\b(?:vision\s+loss|lost\s+(?:his|her|my)?\s*(?:vision|sight)|blind)\b",
        r"(?:एक\s+आंख|एका\s+डोळ्या).{0,25}(?:नहीं\s+दिख|दिखाई\s+नहीं|दिसत\s+नाही)|अचानक.{0,25}(?:दिखाई\s+नहीं|दिसत\s+नाही|दिखना\s+बंद)",
        r"बोल\s+नहीं\s+(?:पा|सक)|बोलता\s+येत\s+नाही|जुबान\s+लड़खड़ा|\b(?:lakwa|laqwa)\b",
    ]),
    "severe_bleeding": (1, _near(_BLOOD, _A_LOT, 4) + _near(_BLOOD, _VOMIT, 2) + [
        r"\b(?:heavy|severe|profuse|massive)\s+(?:bleeding|blood\s+loss)\b|\bha?emorrhag",
        r"\b(?:vomiting|coughing|vomited|coughed)\s+(?:up\s+)?blood\b",
        r"\bbleeding\b.{0,20}\b(?:won't|will\s+not|not|doesn't)\s+stop",
        r"\b(?:soak\w*|chang\w+)\b.{0,30}\bpads?\b|\bpads?\b.{0,30}\b(?:every|soaked|an\s+hour)\b|(?:पैड|पॅड).{0,20}(?:भीग|भिज)",
        r"\b(?:black|tarry)\b.{0,15}\b(?:stools?|motions?|potty)\b|\b(?:stools?|motions?)\b.{0,20}\b(?:black|tarry)\b|\bcoffee[\s-]*ground\b",
        r"\bblood\b.{0,15}\b(?:stool|motion|vomit)\w*|टट्टी\s+में\s+खून|मल\s+में\s+खून|काली\s+(?:टट्टी|पॉटी)|शौचात\s+रक्त|संडासात\s+रक्त|काळी\s+(?:शौच|संडास)",
        r"रक्तस्राव|रक्तस्त्राव",
        r"\bstabbed\b|\bgun\s*shot|\bbullet\b|चाकू\s+(?:मार|घोंप)|गोली\s+लग|भोसक",
    ]),
    "poisoning": (1, _near(_POISON, _SWALLOWED) + [
        r"\bpinpoint\s+pupils?\b|\boverdos\w*",
    ] + _near(_SLEEPING_PILL, _SWALLOWED, 8) + _near(_GAS, _LEAK, 3)),
    "trauma": (2, [
        r"\bcar\s+accident\b|\bmajor\s+fall\b|\b(?:accident|trauma)\b|\bhit\s+by\s+(?:a\s+)?(?:car|bike|truck|bus|vehicle)\b",
        r"दुर्घटना|एक्सीडेंट|अपघात|आघात|गंभीर\s+चोट",
        r"\bfell\b.{0,20}\b(?:floor|roof|building|terrace|balcony|height|stairs|tree)\b",
        r"\belectric(?:al)?\s+shock\b|\belectrocuted\b|करंट\s+लग|विजेचा\s+(?:धक्का|शॉक)|\bcurrent\s+lag\w*",
    ]),
    "unconscious": (1, [
        _PASSED_OUT,
        r"\bseizures?\b|\bconvuls|\b(?:had|having)\s+(?:a\s+)?fits?\b|\bshaking\s+all\s+over\b|\bfits\s+continuously\b",
        r"\b(?:is|are|was|started|keeps|he|she|baby|child)\s+fitting\b(?!\s+(?:tight|well|properly|loose|fine|nicely|badly))",
        r"\bmirgi\b|मिर्गी|दौरे?\s+(?:पड़|आ)|दौरा\s+(?:पड़|आ)|झटके\s+(?:येत|आले|आ\s+रहे)|झटका\s+(?:आला|येत)|फिट\s+(?:आली|येत)",
        r"दौरा\s+(?:नहीं\s+रुक|रुक\s+नहीं|बंद\s+नहीं)",
        r"\b(?:foam\w*|froth\w*)\s+(?:at|from)\s+(?:the\s+|his\s+|her\s+)?mouth\b|(?:मुंह|तोंडा)\S*\s+(?:से\s+)?(?:\S+\s+)?(?:झाग|फेस)",
    ]),
    "severe_headache": (2, [
        rf"(?:{_SEVERE}|\b(?:sudden|thunderclap|splitting)\b|अचानक|तीव्र)\s+(?:\S+\s+){{0,2}}?(?:{_HEAD})",
        rf"(?:{_HEAD})\S*\s+(?:\S+\s+){{0,3}}?(?:{_SEVERE}|sudden|अचानक|तीव्र)",
    ]),
    "severe_abdominal_pain": (2, [
        rf"(?:\b(?:severe|unbearable|excruciating|worst)\b)\s+(?:\S+\s+){{0,3}}?(?:{_BELLY})",
        rf"(?:{_BELLY})\S*\s+(?:\S+\s+){{0,3}}?(?:तेज|असहनीय|तीव्र|असह्य|unbearable|severe)",
    ]),
    "severe_infection": (2, _near(
        r"\bstiff\s+neck\b|\bneck\s+stiffness\b|\bneck\s+(?:is\s+)?(?:very\s+)?stiff\w*|गर्दन.{0,10}अकड़|मान.{0,10}(?:आखड|ताठ)",
        r"\b(?:fever|temperature|drowsy|confus\w+|headache|vomit\w*)\b|बुखार|ताप",
        words=12,
    )),
    "snake_bite": (1, [
        r"\b(?:snake|cobra|viper|krait)\b.{0,20}\b(?:bit|bite|bites|bitten)\b|\bbitten\b.{0,20}\bsnake\b|\bsnakebite",
        r"सांप.{0,15}(?:काट|डस)|(?:साप|सर्प).{0,15}(?:चाव|दंश|काट|डस)|सर्पदंश",
        r"सांप\s+ने[^,]{0,35}(?:काट|डस)|(?:सापाने|सर्पाने)[^,]{0,35}(?:चाव|दंश|डस)",
        r"\b(?:saa?np|saap|sap)\b.{0,12}\b(?:kaat\w*|kat[aeil]\w*|das\w*|chav\w*)",
    ]),
    "scorpion_sting": (2, [r"\bscorpion\b|बिच्छू|विंचू|\b(?:bichh?oo?|vinchu)\b"]),
    "labour": (2, [
        r"\bwaters?\s+(?:has\s+|have\s+)?(?:broke|broken)\b|\bbaby\s+is\s+coming\b|\blabou?r\s+pains?\b|\bin\s+labou?r\b",
        r"प्रसव\s+पीड़ा|प्रसूती\s+(?:वेदना|कळा)|पानी\s+की\s+थैली\s+फट|डिलीवरी\s+का\s+दर्द",
    ]),
    "allergic_reaction": (1, _near(_MOUTH_PARTS, _SWELLING, 3) + [
        r"\bthroat\b.{0,15}\b(?:closing|swelling\s+up|swollen\s+shut)\b|\banaphyla",
        r"गला.{0,10}बंद\s+हो|घसा.{0,10}बंद\s+हो",
    ]),
    "airway_burn": (1, _near(_BURNS, _AIRWAY, 6) + [
        r"\bburns?\b.{0,30}\b(?:whole|entire|large\s+part\s+of)\b",
    ]),
    "self_harm": (1, [
        r"\b(?:kill|hurt|harm)(?:ing)?\s+myself\b|\b(?:end(?:ing)?|tak(?:e|ing))\s+(?:my|his|her)\s+(?:own\s+)?life\b|\b(?:want|wants|going)\s+to\s+die\b|\bsuicid(?:e|al)\b",
        r"\bhang(?:ed|ing)?\s+(?:himself|herself|myself)\b|फांसी|फाँसी|गळफास|\bphaa?nsi\b",
        r"\ba+tma?hat(?:ya|ye)\w*|आत्महत्य|खुदकुशी|मरना\s+चाहत|जीव\s+द्याय|मरायच\S*\s+आहे|\bmarna\s+chaht\w*|\bkhudkushi\b|\bjeev\s+dyay\w*",
    ]),
    "infant_danger": (1, _near(
        _CHILD,
        r"\b(?:floppy|limp|lethargic|not\s+feeding|not\s+crying|very\s+cold|cold\s+to\s+touch|won't\s+feed|very\s+sleepy|"
        r"no\s+(?:urine|wet\s+napp\w+)|not\s+(?:passed|passing)\s+urine|blue)\b|सुस्त|दूध\s+नहीं\s+पी|दूध\s+पीत\s+नाही|निस्तेज",
        words=12,
    )),
}

# Signs that depend on who the patient is or what happened: every idea in the
# tuple must appear somewhere in the text, not necessarily in one sentence.
_COMBINED_SIGNS = (
    ("pregnancy_danger", 1, (_PREGNANT, _PREGNANCY_DANGER)),
    ("severe_bleeding", 1, (_BIRTH, _BLOOD)),
    ("pregnancy_danger", 1, (_MISSED_PERIOD, rf"{_BELLY}|shoulder\s+tip")),
    ("poisoning", 1, (_SPRAY, _FROTH)),
    ("poisoning", 1, (_GAS, _SMELL, r"\b(?:dizz\w*|faint\w*|chakkar|vomit\w*|breath\w*)\b|चक्कर|बेहोश|बेशुद्ध|सांस|श्वास")),
    ("poisoning", 1, (_TOO_MANY, _MEDICINE, _SWALLOWED)),
    ("poisoning", 1, (rf"{_CHILD}|\btoddler\b", r"\b(?:ate|eaten|swallowed)\b|खा\s+ली|निगल|गिळ|खाल्ल", _MEDICINE)),
    ("severe_dehydration", 1, (_FLUID_LOSS, _DRIED_OUT)),
    ("heat_stroke", 1, (_HOT_WEATHER, rf"{_CONFUSED}|{_PASSED_OUT}|{_HOT_DRY}")),
    ("sugar_emergency", 1, (_SUGAR, _SUGAR_CRISIS)),
    ("sugar_emergency", 2, (_SUGAR, _SHAKY, rf"{_SWEATY}|{_CONFUSED}")),
    ("sugar_emergency", 2, (r"\blow\s+(?:blood\s+)?sugar\b|\bsugar\s+(?:is\s+|has\s+gone\s+)?(?:very\s+)?low\b|शुगर\s+(?:बहुत\s+)?(?:कम|लो)|साखर\s+(?:खूप\s+)?कमी",)),
    ("altered_mind", 2, (_CONFUSED,)),
    ("airway_burn", 1, (_BURNS, _HOARSE)),
    ("allergic_reaction", 1, (_STING, rf"{_WHOLE_BODY}|(?:{_SWELLING}).{{0,25}}(?:{_MOUTH_PARTS})|(?:{_MOUTH_PARTS}).{{0,25}}(?:{_SWELLING})")),
    ("head_injury", 1, (_HURT_HEAD, rf"{_VOMIT}|{_DROWSY}|{_PASSED_OUT}|{_CONFUSED}")),
)

# A severe form of these is an immediate threat to life.
_SEVERE_MAKES_CRITICAL = ("cardiac",)

_COMPILED_SENTENCE = {name: (level, [_compile(p) for p in patterns]) for name, (level, patterns) in _SENTENCE_SIGNS.items()}
_COMPILED_COMBINED = [(name, level, [_compile(p) for p in ideas]) for name, level, ideas in _COMBINED_SIGNS]
_COMPILED_SEVERE = _compile(_SEVERE)

CATEGORIES = tuple(dict.fromkeys(list(_SENTENCE_SIGNS) + [name for name, _, _ in _COMBINED_SIGNS]))
# Every warning-sign name. Tests check that each one has Hindi and Marathi labels.
_PATTERNS = CATEGORIES


def detect_red_flags(patient_text: Any) -> Dict[str, Any]:
    """Find warning signs. `matched_keywords` holds the patient's own words."""
    normalized = normalize_text(patient_text)
    cleaned = _NOT_A_COMPLAINT.sub(" ; ", current_complaint(normalized))

    matches: Dict[str, List[str]] = {}
    levels: List[int] = []

    def _record(name: str, level: int, evidence: str) -> None:
        levels.append(level)
        found = matches.setdefault(name, [])
        if evidence.strip() not in found:
            found.append(evidence.strip())

    for sentence in split_sentences(cleaned):
        for name, (level, patterns) in _COMPILED_SENTENCE.items():
            for pattern in patterns:
                found = pattern.search(sentence)
                if found:
                    severe = name in _SEVERE_MAKES_CRITICAL and _COMPILED_SEVERE.search(sentence)
                    _record(name, 1 if severe else level, found.group(0))

    for name, level, ideas in _COMPILED_COMBINED:
        found = [idea.search(cleaned) for idea in ideas]
        if all(found):
            _record(name, level, " + ".join(match.group(0).strip() for match in found))

    hit = bool(matches)
    ambiguous = hit and any(has_term(normalized, marker) for marker in UNCERTAINTY_MARKERS)
    return {
        "apply_guardrail": hit,
        "guardrail_hit": hit,
        "ambiguous": ambiguous,
        "confidence": 0.0 if not hit else 0.7 if ambiguous else 0.95,
        "matched_categories": list(matches),
        "matched_keywords": matches,
        "level": min(levels) if levels else None,
    }
