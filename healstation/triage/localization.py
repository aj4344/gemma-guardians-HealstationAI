"""User-facing triage text in English, Hindi and Marathi."""

from typing import Any


def normalize_language(language: str | None) -> str:
    raw = str(language or "en").strip().lower()
    if "-" in raw:
        raw = raw.split("-", 1)[0]
    return raw if raw in {"en", "hi", "mr"} else "en"


UNASSESSED_MESSAGES = {
    "en": (
        "Automated triage could not be completed for these symptoms. Please arrange an "
        "in-person assessment today, and call 108 immediately if symptoms are severe or getting worse."
    ),
    "hi": (
        "इन लक्षणों के लिए स्वचालित ट्राइएज पूरा नहीं हो सका। कृपया आज ही किसी स्वास्थ्य कार्यकर्ता या डॉक्टर से "
        "जांच कराएं, और लक्षण गंभीर हों या बढ़ रहे हों तो तुरंत 108 पर कॉल करें।"
    ),
    "mr": (
        "या लक्षणांसाठी स्वयंचलित ट्रायएज पूर्ण होऊ शकले नाही. कृपया आजच आरोग्य कर्मचारी किंवा डॉक्टरांकडून "
        "तपासणी करून घ्या, आणि लक्षणे गंभीर असल्यास किंवा वाढत असल्यास त्वरित 108 वर कॉल करा."
    ),
}


LOW_CONFIDENCE_KEPT_NOTE = {
    "en": "The AI model was not sure of this result, but it rated the situation more urgent than the basic rules did, so the higher urgency is kept for safety.",
    "hi": "AI मॉडल को इस नतीजे पर पूरा भरोसा नहीं था, लेकिन उसने स्थिति को सामान्य नियमों से अधिक गंभीर माना, इसलिए सुरक्षा के लिए अधिक गंभीर स्तर रखा गया है।",
    "mr": "AI मॉडलला या निकालाबद्दल पूर्ण खात्री नव्हती, परंतु त्याने परिस्थिती साध्या नियमांपेक्षा अधिक गंभीर मानली, म्हणून सुरक्षिततेसाठी अधिक गंभीर पातळी ठेवली आहे.",
}


ASSESSMENT_FAILED_MESSAGES = {
    "en": "The assessment could not be completed due to a technical problem. Please try again. If symptoms are severe, call 108 now.",
    "hi": "तकनीकी समस्या के कारण आकलन पूरा नहीं हो सका। कृपया फिर से प्रयास करें। लक्षण गंभीर हों तो तुरंत 108 पर कॉल करें।",
    "mr": "तांत्रिक अडचणीमुळे मूल्यांकन पूर्ण होऊ शकले नाही. कृपया पुन्हा प्रयत्न करा. लक्षणे गंभीर असल्यास त्वरित 108 वर कॉल करा.",
}


STT_FAILED_MESSAGES = {
    "en": "Could not transcribe the recording. Please try again or type the symptoms instead.",
    "hi": "रिकॉर्डिंग को टेक्स्ट में नहीं बदला जा सका। कृपया फिर से प्रयास करें या लक्षण टाइप करें।",
    "mr": "रेकॉर्डिंगचे मजकुरात रूपांतर करता आले नाही. कृपया पुन्हा प्रयत्न करा किंवा लक्षणे टाइप करा.",
}


def localized_message(messages: dict[str, str], language: str | None) -> str:
    return messages.get(normalize_language(language), messages["en"])


def contains_devanagari(text: str) -> bool:
    return any("\u0900" <= char <= "\u097f" for char in text)


def enforce_doctor_response_language(doctor_response: str, language: str) -> str:
    lang = normalize_language(language)
    if not doctor_response or lang == "en":
        return doctor_response
    if contains_devanagari(doctor_response):
        return doctor_response

    prefix = "हिंदी में उत्तर: " if lang == "hi" else "मराठीमध्ये उत्तर: "
    return f"{prefix}{doctor_response}"


# What the worker is told when the rules-based classifier decided (model offline, unsure or unusable). The
# classifier's own explanation is English-only, so in Hindi and Marathi these fixed texts stand in for it. They
# say plainly that the AI assessment is missing and never describe a result as reassuring (INV-3).
# NOTE: needs review by native-speaking clinicians before field use.
RULES_ONLY_CONTENT = {
    "hi": {
        "high": {
            "doctor_response": "सुरक्षा नियमों के आधार पर यह स्थिति उच्च तात्कालिकता की है। AI मॉडल से पूरा आकलन उपलब्ध नहीं है। "
            "तुरंत नज़दीकी अस्पताल जाएँ या 108 पर कॉल करें।",
            "actions": [
                "तुरंत 108 पर कॉल करें या नज़दीकी अस्पताल पहुँचें",
                "मरीज़ को अकेला न छोड़ें और उसकी साँस व होश पर नज़र रखें",
                "लक्षण बिगड़ने पर तुरंत चिकित्सक को बताएँ",
            ],
        },
        "medium": {
            "doctor_response": "सुरक्षा नियमों के आधार पर यह स्थिति मध्यम तात्कालिकता की है। AI मॉडल से पूरा आकलन उपलब्ध नहीं है। "
            "24–48 घंटों में किसी स्वास्थ्य कार्यकर्ता या डॉक्टर से जाँच कराएँ। साँस की तकलीफ़, सीने में दर्द, बेहोशी या तेज़ "
            "रक्तस्राव हो तो तुरंत 108 पर कॉल करें।",
            "actions": [
                "24–48 घंटों में किसी डॉक्टर या स्वास्थ्य केंद्र में जाँच कराएँ",
                "लक्षणों पर नज़र रखें, पर्याप्त तरल पदार्थ दें और आराम करने दें",
                "लक्षण बिगड़ें तो तुरंत 108 पर कॉल करें",
            ],
        },
        "low": {
            "doctor_response": "सुरक्षा नियमों को कोई आपातकालीन संकेत नहीं मिला, पर AI मॉडल से पूरा आकलन उपलब्ध नहीं है। इसे पूरी जाँच न "
            "समझें। लक्षण बने रहें या बढ़ें तो किसी स्वास्थ्य कार्यकर्ता या डॉक्टर को दिखाएँ, और गंभीर लक्षण हों तो तुरंत 108 पर कॉल करें।",
            "actions": [
                "लक्षणों पर नज़र रखें और आराम करें",
                "लक्षण बने रहें या बढ़ें तो किसी स्वास्थ्य कार्यकर्ता या डॉक्टर को दिखाएँ",
                "गंभीर लक्षण हों तो तुरंत 108 पर कॉल करें",
            ],
        },
        "reason": "सुरक्षा नियमों के आधार पर आकलन: {urgency}",
    },
    "mr": {
        "high": {
            "doctor_response": "सुरक्षा नियमांनुसार ही स्थिती उच्च तातडीची आहे. AI मॉडेलकडून पूर्ण मूल्यांकन उपलब्ध नाही. "
            "ताबडतोब जवळच्या रुग्णालयात जा किंवा 108 वर कॉल करा.",
            "actions": [
                "ताबडतोब 108 वर कॉल करा किंवा जवळच्या रुग्णालयात पोहोचा",
                "रुग्णाला एकटे सोडू नका आणि त्याचा श्वास व शुद्ध यावर लक्ष ठेवा",
                "लक्षणे वाढल्यास ताबडतोब डॉक्टरांना सांगा",
            ],
        },
        "medium": {
            "doctor_response": "सुरक्षा नियमांनुसार ही स्थिती मध्यम तातडीची आहे. AI मॉडेलकडून पूर्ण मूल्यांकन उपलब्ध नाही. "
            "24–48 तासांत आरोग्य कर्मचारी किंवा डॉक्टरांकडून तपासणी करून घ्या. श्वास घेण्यास त्रास, छातीत दुखणे, बेशुद्धी किंवा "
            "तीव्र रक्तस्राव झाल्यास ताबडतोब 108 वर कॉल करा.",
            "actions": [
                "24–48 तासांत डॉक्टर किंवा आरोग्य केंद्रात तपासणी करून घ्या",
                "लक्षणांवर लक्ष ठेवा, पुरेसे द्रव द्या आणि विश्रांती घेऊ द्या",
                "लक्षणे वाढल्यास ताबडतोब 108 वर कॉल करा",
            ],
        },
        "low": {
            "doctor_response": "सुरक्षा नियमांना कोणतेही आपत्कालीन चिन्ह आढळले नाही, पण AI मॉडेलकडून पूर्ण मूल्यांकन उपलब्ध नाही. "
            "याला पूर्ण तपासणी समजू नका. लक्षणे कायम राहिल्यास किंवा वाढल्यास आरोग्य कर्मचारी किंवा डॉक्टरांना दाखवा, आणि गंभीर "
            "लक्षणे असल्यास ताबडतोब 108 वर कॉल करा.",
            "actions": [
                "लक्षणांवर लक्ष ठेवा आणि विश्रांती घ्या",
                "लक्षणे कायम राहिल्यास किंवा वाढल्यास आरोग्य कर्मचारी किंवा डॉक्टरांना दाखवा",
                "गंभीर लक्षणे असल्यास ताबडतोब 108 वर कॉल करा",
            ],
        },
        "reason": "सुरक्षा नियमांनुसार मूल्यांकन: {urgency}",
    },
}


def rules_only_content(language: str, urgency: str) -> dict | None:
    """Localized doctor text, actions and reason for a rules-classifier result; None for English."""
    lang = normalize_language(language)
    table = RULES_ONLY_CONTENT.get(lang)
    if table is None or urgency not in table:
        return None
    entry = table[urgency]
    return {
        "doctor_response": entry["doctor_response"],
        "actions": list(entry["actions"]),
        "reasons": [table["reason"].format(urgency=localize_urgency_label(lang, urgency))],
    }


def localize_urgency_label(language: str, urgency: str) -> str:
    mapping = {
        "en": {"high": "high", "medium": "medium", "low": "low"},
        "hi": {"high": "उच्च", "medium": "मध्यम", "low": "निम्न"},
        "mr": {"high": "उच्च", "medium": "मध्यम", "low": "कमी"},
    }
    return mapping.get(language, mapping["en"]).get(urgency, urgency)


GUARDRAIL_CATEGORY_LABELS = {
    "en": {
        "cardiac": "cardiac",
        "stroke": "stroke",
        "breathing_distress": "breathing distress",
        "severe_bleeding": "severe bleeding",
        "trauma": "major trauma",
        "unconscious": "unconsciousness",
        "seizure": "seizure",
        "anaphylaxis": "severe allergic reaction",
        "snakebite": "snakebite",
        "self_harm": "suicide or self-harm risk",
        "critical_vitals": "critical vital signs",
        "critical_labs": "critical lab results",
    },
    "hi": {
        "cardiac": "हृदय संबंधी",
        "stroke": "स्ट्रोक",
        "breathing_distress": "सांस लेने में कठिनाई",
        "severe_bleeding": "गंभीर रक्तस्राव",
        "trauma": "गंभीर चोट",
        "unconscious": "बेहोशी",
        "seizure": "दौरा (मिर्गी)",
        "anaphylaxis": "गंभीर एलर्जी प्रतिक्रिया",
        "snakebite": "सांप का काटना",
        "self_harm": "आत्महत्या या आत्म-क्षति का जोखिम",
        "critical_vitals": "गंभीर वाइटल साइन",
        "critical_labs": "गंभीर लैब परिणाम",
    },
    "mr": {
        "cardiac": "हृदय संबंधित",
        "stroke": "स्ट्रोक",
        "breathing_distress": "श्वासोच्छ्वास त्रास",
        "severe_bleeding": "तीव्र रक्तस्राव",
        "trauma": "गंभीर दुखापत",
        "unconscious": "बेशुद्धी",
        "seizure": "झटके (फिट)",
        "anaphylaxis": "तीव्र ॲलर्जी प्रतिक्रिया",
        "snakebite": "सर्पदंश",
        "self_harm": "आत्महत्या किंवा स्वतःला इजा होण्याचा धोका",
        "critical_vitals": "गंभीर जीवनावश्यक चिन्हे",
        "critical_labs": "गंभीर प्रयोगशाळा निकाल",
    },
}


def localize_guardrail_categories(categories: list[str], language: str) -> str:
    mapping = GUARDRAIL_CATEGORY_LABELS.get(language, GUARDRAIL_CATEGORY_LABELS["en"])
    localized = [mapping.get(category, category.replace("_", " ")) for category in categories]
    return ", ".join(localized) if localized else ""


TOXIN_CATEGORY_LABELS = {
    "en": {
        "ingestion": "ingestion",
        "exposure": "exposure",
        "inhalation": "inhalation",
        "skin_contact": "skin contact",
        "eye_contact": "eye contact",
    },
    "hi": {
        "ingestion": "निगलना",
        "exposure": "संपर्क",
        "inhalation": "सांस लेना",
        "skin_contact": "त्वचा संपर्क",
        "eye_contact": "आंखों का संपर्क",
    },
    "mr": {
        "ingestion": "गिळणे",
        "exposure": "संपर्क",
        "inhalation": "श्वास घेणे",
        "skin_contact": "त्वचा संपर्क",
        "eye_contact": "डोळ्यांचा संपर्क",
    },
}


def localize_toxin_categories(categories: list[str], language: str) -> str:
    mapping = TOXIN_CATEGORY_LABELS.get(language, TOXIN_CATEGORY_LABELS["en"])
    localized = [mapping.get(cat, cat.replace("_", " ")) for cat in categories]
    return ", ".join(localized) if localized else ""


def localize_guardrail_reasons(red_flag: dict[str, Any], language: str) -> list[str]:
    reasons = []
    cat_text = localize_guardrail_categories(red_flag.get("matched_categories", []), language)
    if cat_text:
        if language == "hi":
            reasons.append(f"गंभीर लक्षण पाए गए: {cat_text}।")
        elif language == "mr":
            reasons.append(f"गंभीर लक्षणे आढळली: {cat_text}।")
        else:
            reasons.append(f"Critical indicators detected: {cat_text}.")

    if red_flag.get("ambiguous"):
        if language == "hi":
            reasons.append("लक्षण स्पष्ट नहीं हैं; सुरक्षा के लिए रूढ़िवादी आपातकालीन मार्गदर्शन लागू किया गया।")
        elif language == "mr":
            reasons.append("लक्षण स्पष्ट नाहीत; सुरक्षिततेसाठी आपत्कालीन मार्गदर्शन दिले आहे।")
        else:
            reasons.append("Symptoms are uncertain; using conservative emergency-first guidance for safety.")
    return reasons


def localize_history_reason(red_flag: dict[str, Any], language: str) -> str | None:
    """FUS-05: why a serious past or family event raised the care level without being called an emergency.

    The wording is a draft for native-speaking clinician review. It never says the patient is fine.
    """
    cat_text = localize_guardrail_categories(red_flag.get("history_categories", []), language)
    if not cat_text:
        return None
    if language == "hi":
        return (
            f"पिछली या पारिवारिक गंभीर घटना का उल्लेख है ({cat_text})। इसे अभी हो रही आपात स्थिति नहीं माना गया, "
            "पर देखभाल का स्तर कम से कम मध्यम रखा गया है। जाँच लें कि अभी कुछ हो तो नहीं रहा।"
        )
    if language == "mr":
        return (
            f"पूर्वीची किंवा कुटुंबातील गंभीर घटना नमूद आहे ({cat_text}). ही सध्या चालू असलेली आणीबाणी मानली नाही, "
            "पण काळजीची पातळी किमान मध्यम ठेवली आहे. आत्ता काही होत नाही ना ते तपासा."
        )
    return (
        f"A serious past or family event is mentioned ({cat_text}). It was not treated as happening now, but the care "
        "level is kept at MEDIUM or above. Check that nothing is happening now."
    )


def localize_toxin_reasons(toxin_flag: dict[str, Any], language: str) -> list[str]:
    reasons = []
    cat_text = localize_toxin_categories(toxin_flag.get("matched_categories", []), language)
    if cat_text:
        if language == "hi":
            reasons.append(f"विषाक्त संपर्क के संकेत पाए गए: {cat_text}।")
        elif language == "mr":
            reasons.append(f"विषारी संपर्काचे संकेत आढळले: {cat_text}।")
        else:
            reasons.append(f"Toxin exposure indicators detected: {cat_text}.")

    if toxin_flag.get("ambiguous"):
        if language == "hi":
            reasons.append("संपर्क स्पष्ट नहीं है, फिर भी इसे आपातकाल माना गया।")
        elif language == "mr":
            reasons.append("संपर्क स्पष्ट नाही, तरीही हे आपत्काल समजले गेले।")
        else:
            reasons.append("Exposure is uncertain but potentially toxic; treated as emergency.")
    return reasons
