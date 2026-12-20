"""The words on the referral slip, in English, Hindi and Marathi.

DRAFT: the Hindi and Marathi wording has not been reviewed by native-speaking clinicians (PRD §7, Localization).
Where the slip shows a label it shows the worker's language first and English after it, so the clinician who
receives the slip can read it whichever language they read.

The little words that describe where a reason came from match the chips in the web app on purpose
(``tests/test_referral.py`` compares them with the front-end locale files).
"""

from __future__ import annotations

LANGUAGES = ("en", "hi", "mr")

TEXT: dict[str, dict[str, str]] = {
    "en": {
        "title": "Referral slip",
        "product": "HealStation AI — decision support, not a diagnosis",
        "patient": "Patient",
        "case_id": "Case ID",
        "name_blank": "Name (write by hand)",
        "age": "Age",
        "years": "{n} years",
        "sex": "Sex",
        "sex_female": "Female",
        "sex_male": "Male",
        "sex_other": "Other",
        "sex_unknown": "Not recorded",
        "when": "Date and time",
        "urgency": "Urgency",
        "urgency_high": "HIGH — EMERGENCY",
        "urgency_medium": "MEDIUM",
        "urgency_low": "LOW",
        "call_108": "Emergency: call 108",
        "reasons": "Why",
        "vitals": "Vital signs",
        "pulse": "Pulse",
        "bp": "Blood pressure",
        "spo2": "Oxygen (SpO₂)",
        "temperature": "Temperature",
        "resp": "Breathing rate",
        "per_min": "/min",
        "labs": "Abnormal lab results",
        "lab_test": "Test",
        "lab_result": "Result",
        "lab_range": "Normal range",
        "lab_flag": "Flag",
        "lab_from": "From",
        "critical": "CRITICAL",
        "high": "high",
        "low": "low",
        "abnormal": "abnormal",
        "old_result": "old result ({days} days)",
        "report_page": "report p.{page}",
        "unclear": "check the number",
        "actions": "Advised actions",
        "given_blank": "Given before transfer (write by hand)",
        "images": "Scans",
        "deidentified": (
            "De-identified: patient identity and dates removed. For a clinician's review; not a diagnosis."
        ),
        "image_caption": "{modality}, series {series}, image {n} of {total}",
        "referred_by": "Referred by",
        "refer_to": "Refer to",
        "unfinished": (
            "The full AI assessment had not finished. This slip shows the result of the safety rules only "
            "and may be incomplete."
        ),
        "disclaimer": "Decision support only. A clinician decides.",
        "page": "Page {n} of {total}",
        "source_typed": "typed",
        "source_transcript": "voice",
        "source_vitals": "vitals",
        "source_report": "report p.{page}",
        "source_model": "AI assessment",
        "source_rules": "safety rules",
        "source_picture": "AI picture reading",
    },
    "hi": {
        "title": "रेफरल पर्ची",
        "product": "हीलस्टेशन एआई — निर्णय में सहायता, निदान नहीं",
        "patient": "मरीज़",
        "case_id": "केस आईडी",
        "name_blank": "नाम (हाथ से लिखें)",
        "age": "आयु",
        "years": "{n} वर्ष",
        "sex": "लिंग",
        "sex_female": "महिला",
        "sex_male": "पुरुष",
        "sex_other": "अन्य",
        "sex_unknown": "दर्ज नहीं",
        "when": "दिनांक और समय",
        "urgency": "तात्कालिकता",
        "urgency_high": "अत्यधिक — आपातकाल",
        "urgency_medium": "मध्यम",
        "urgency_low": "कम",
        "call_108": "आपातकाल: 108 पर कॉल करें",
        "reasons": "कारण",
        "vitals": "वाइटल साइन",
        "pulse": "नाड़ी",
        "bp": "रक्तचाप",
        "spo2": "ऑक्सीजन (SpO₂)",
        "temperature": "तापमान",
        "resp": "श्वसन दर",
        "per_min": "/मिनट",
        "labs": "असामान्य जांच परिणाम",
        "lab_test": "जांच",
        "lab_result": "परिणाम",
        "lab_range": "सामान्य सीमा",
        "lab_flag": "संकेत",
        "lab_from": "स्रोत",
        "critical": "गंभीर",
        "high": "अधिक",
        "low": "कम",
        "abnormal": "असामान्य",
        "old_result": "पुरानी रिपोर्ट ({days} दिन)",
        "report_page": "रिपोर्ट पृ.{page}",
        "unclear": "संख्या जांचें",
        "actions": "सुझाई गई कार्रवाई",
        "given_blank": "रेफर करने से पहले दिया गया (हाथ से लिखें)",
        "images": "स्कैन",
        "deidentified": ("पहचान हटाई गई: मरीज़ की पहचान और तारीखें हटा दी गई हैं। चिकित्सक की समीक्षा के लिए; निदान नहीं।"),
        "image_caption": "{modality}, श्रृंखला {series}, चित्र {n}/{total}",
        "referred_by": "रेफर करने वाले",
        "refer_to": "कहाँ रेफर किया",
        "unfinished": ("पूरा एआई आकलन खत्म नहीं हुआ था। यह पर्ची केवल सुरक्षा नियमों का नतीजा दिखाती है और अधूरी हो सकती है।"),
        "disclaimer": "केवल निर्णय में सहायता। निर्णय चिकित्सक का है।",
        "page": "पृष्ठ {n}/{total}",
        "source_typed": "टाइप किया",
        "source_transcript": "आवाज़",
        "source_vitals": "वाइटल साइन",
        "source_report": "रिपोर्ट पृ.{page}",
        "source_model": "एआई आकलन",
        "source_rules": "सुरक्षा नियम",
        "source_picture": "एआई द्वारा तस्वीर देखना",
    },
    "mr": {
        "title": "संदर्भ पावती",
        "product": "हीलस्टेशन एआय — निर्णयासाठी मदत, निदान नाही",
        "patient": "रुग्ण",
        "case_id": "केस आयडी",
        "name_blank": "नाव (हाताने लिहा)",
        "age": "वय",
        "years": "{n} वर्षे",
        "sex": "लिंग",
        "sex_female": "स्त्री",
        "sex_male": "पुरुष",
        "sex_other": "इतर",
        "sex_unknown": "नोंद नाही",
        "when": "दिनांक व वेळ",
        "urgency": "तातडी",
        "urgency_high": "अत्यंत तातडी — आपत्कालीन",
        "urgency_medium": "मध्यम",
        "urgency_low": "कमी",
        "call_108": "आपत्कालीन: 108 वर कॉल करा",
        "reasons": "कारण",
        "vitals": "जीवनावश्यक चिन्हे",
        "pulse": "नाडी",
        "bp": "रक्तदाब",
        "spo2": "ऑक्सिजन (SpO₂)",
        "temperature": "तापमान",
        "resp": "श्वसन दर",
        "per_min": "/मिनिट",
        "labs": "असामान्य तपासणी निकाल",
        "lab_test": "तपासणी",
        "lab_result": "निकाल",
        "lab_range": "सामान्य मर्यादा",
        "lab_flag": "चिन्ह",
        "lab_from": "स्रोत",
        "critical": "गंभीर",
        "high": "जास्त",
        "low": "कमी",
        "abnormal": "असामान्य",
        "old_result": "जुना अहवाल ({days} दिवस)",
        "report_page": "अहवाल पृ.{page}",
        "unclear": "संख्या तपासा",
        "actions": "सुचवलेली कृती",
        "given_blank": "संदर्भित करण्यापूर्वी दिलेले (हाताने लिहा)",
        "images": "स्कॅन",
        "deidentified": ("ओळख काढली: रुग्णाची ओळख आणि तारखा काढल्या आहेत. डॉक्टरांच्या पुनरावलोकनासाठी; निदान नाही."),
        "image_caption": "{modality}, मालिका {series}, चित्र {n}/{total}",
        "referred_by": "संदर्भित करणारे",
        "refer_to": "कोठे संदर्भित केले",
        "unfinished": ("संपूर्ण एआय मूल्यांकन पूर्ण झाले नव्हते. ही पावती फक्त सुरक्षा नियमांचा निकाल दाखवते आणि अपूर्ण असू शकते."),
        "disclaimer": "फक्त निर्णयासाठी मदत. निर्णय डॉक्टरांचा.",
        "page": "पृष्ठ {n}/{total}",
        "source_typed": "टाइप केले",
        "source_transcript": "आवाज",
        "source_vitals": "जीवनावश्यक चिन्हे",
        "source_report": "अहवाल पृ.{page}",
        "source_model": "एआय मूल्यांकन",
        "source_rules": "सुरक्षा नियम",
        "source_picture": "एआयने चित्र पाहिले",
    },
}


def words(language: str) -> dict[str, str]:
    return TEXT.get(language, TEXT["en"])


def both(key: str, language: str) -> str:
    """A label in the worker's language and then in English (just English when that is the language)."""
    native = words(language)[key]
    english = TEXT["en"][key]
    return native if language == "en" or native == english else f"{native} / {english}"


def source_label(source: str, language: str) -> str:
    """Where a reason came from — the same wording as the chips in the web app."""
    text = words(language)
    if source.startswith("report:"):
        page = source.rsplit(":p", 1)[-1] if ":p" in source else "?"
        return text["source_report"].format(page=page)
    if source.startswith(("image:", "dicom:")):
        return text["source_picture"]
    return text.get(f"source_{source}", source)
