"""
Faults found while repairing, beyond the original clinical suite.

Every check runs on both screens: the emergency screen (/api/emergency-triage)
and the consultation screen (/api/get-doctor-response). The model is off, so
these test the rules alone.
"""
import pytest

import api

from .vignettes import PARALLEL_EMERGENCIES, QUICK_BUTTONS

SHOULD_BE_EMERGENCY = [
    "half of her face is not moving",
    "she drank pesticide",
    "उसने ज़हर खा लिया है",
    "खूप रक्त येत आहे",
]

SHOULD_NOT_CALL_AMBULANCE = [
    "my father had a stroke in 2015, I need a diet plan",
    "I am worried about heart attacks, can you explain them",
    "पाच वर्षांपूर्वी हृदयविकाराचा झटका आला होता, आता तपासणी",
    "I had a heart attack five years ago, now a routine checkup",
    "he was bitten by a snake in 2012, asking about the old scar",
    "मेरी माँ को दो साल पहले दौरा पड़ा था, दवा लिखवानी है",
]

# Overdose, self-harm and snake bite in other words.
OTHER_WORDING = [
    "mum swallowed a whole strip of sleeping pills",
    "the toddler got into the cupboard and ate a lot of my tablets",
    "I am thinking of ending my life",
    "तिने झोपेच्या खूप गोळ्या खाल्ल्या",
    "उसने नींद की बहुत सारी गोलियां खा ली हैं",
    "त्याला साप डसला आहे",
    "grandpa suddenly cannot see from one eye",
    "she is wheezing badly and can barely talk",
    "someone stabbed him in the stomach",
    "he was pulled out of the pond, he had drowned",
    "her waters have broken and the baby is coming",
    "he drank a bottle of floor cleaner",
    "माझ्या वडिलांना अचानक एका डोळ्याने दिसत नाही",
    "उसे बिच्छू ने डंक मारा है",
    "gharat gas cha vaas yetoy ani chakkar yete",
    "usne phansi lagane ki koshish ki",
    "kaka la attack aala aahe",
]

# Past illness, relatives and questions must NOT hide a current problem.
STILL_URGENT = [
    "I had a heart attack five years ago and now the same pain is back",
    "last year I had a stroke, today my face is drooping",
    "my father had a stroke",
    "I had a stroke in 2019, it is happening again",
    "can you explain why my chest is hurting",
    "tell me about heart attack symptoms, my husband is sweating and his chest hurts",
    "दो साल पहले दिल का दौरा पड़ा था, आज फिर सीने में दर्द है",
    "my mother had a fit ten years ago and she is having one now",
    "पूर्वी झटका आला होता, आज पुन्हा तसेच होत आहे",
]

# Hindi and Marathi typed in English letters.
ROMANISED = [
    "usne zeher kha liya hai",
    "tyane vish pyayle aahe",
    "chhatit khup dukhtay ani gham yetoy",
    "shwas gheta yet nahi",
    "bahut khoon beh raha hai",
    "saap chavla aahe",
    "vah behosh ho gaya hai",
    "maa ka muh tedha ho gaya hai",
]


@pytest.mark.parametrize("text", SHOULD_BE_EMERGENCY + STILL_URGENT + ROMANISED + OTHER_WORDING)
def test_emergency_on_both_screens(triage, consult, text):
    assert triage(text)["triage_level"] <= 2
    assert consult(text)["urgency"] == "high"


@pytest.mark.parametrize("text", SHOULD_NOT_CALL_AMBULANCE)
def test_no_current_symptom_does_not_call_ambulance_on_either_screen(triage, consult, text):
    assert triage(text)["call_108"] is False
    answer = consult(text)
    assert answer["emergency_action_block"] is None
    assert answer["urgency"] != "high"


@pytest.mark.parametrize("case", PARALLEL_EMERGENCIES, ids=[c[0] for c in PARALLEL_EMERGENCIES])
def test_the_three_languages_get_the_identical_level(triage, case):
    levels = [triage(text, language=lang)["triage_level"] for text, lang in zip(case[1:], ("en", "hi", "mr"))]
    assert len(set(levels)) == 1, levels


@pytest.mark.parametrize("position", range(len(QUICK_BUTTONS["en"])), ids=QUICK_BUTTONS["en"])
def test_each_button_is_an_emergency_at_the_same_level_in_every_language(triage, position):
    levels = [triage(QUICK_BUTTONS[lang][position], language=lang)["triage_level"] for lang in ("en", "hi", "mr")]
    assert len(set(levels)) == 1 and levels[0] <= 2, levels


@pytest.mark.parametrize("language,phrase", [("en", "could not understand"), ("hi", "समझ नहीं"), ("mr", "समजले नाही")])
def test_not_understood_says_so_on_both_screens(triage, consult, language, phrase):
    screen = triage("qwxz zzkk pplq", language=language)
    field = {"en": "action_text", "hi": "action_text_hindi", "mr": "action_text_marathi"}[language]
    assert screen["triage_level"] <= 3
    assert phrase in screen["primary_action"][field]
    answer = consult("qwxz zzkk pplq", language=language)
    assert answer["urgency"] != "low"
    assert phrase in answer["doctor_response"]


def test_model_cannot_reassure_about_text_the_rules_could_not_read(consult, llm):
    llm(urgency="low")
    assert consult("qwxz zzkk pplq")["urgency"] != "low"


def test_emergency_screen_reads_vitals_typed_in_the_text(triage):
    r = triage("feeling tired\n[Vital Signs]: BP: 70/40, Oxygen: 78%")
    assert r["triage_level"] == 1


def test_fever_in_a_baby_under_one_year_is_an_emergency(triage):
    r = triage("baby feels warm", age=0, vital_signs={"temperature_celsius": 38.4})
    assert r["triage_level"] <= 2


@pytest.mark.parametrize("text", ["Crushing chest pain", "she drank pesticide", "He has a snake bite"])
def test_no_sub_score_says_low_risk_on_an_emergency(triage, text):
    r = triage(text)
    assert r["triage_level"] <= 2
    for name in ("heart_score", "befast_score", "trauma_score"):
        assert r["scores"][name]["risk_level"] != "LOW", name
        assert "monitor" not in r["scores"][name]["recommendation"].lower(), name
    assert r["scores"]["overall_risk_level"] not in ("LOW", "MINIMAL")


def test_voice_recording_is_transcribed(client, monkeypatch):
    monkeypatch.setattr(api, "transcribe_speech", lambda path, language_code="en": "chest pain")
    r = client.post("/api/transcribe-audio", files={"audio": ("a.wav", b"RIFF0000", "audio/wav")},
                    data={"language": "en"})
    assert r.status_code == 200, r.text
    assert r.json() == {"text": "chest pain", "language": "en"}


@pytest.mark.parametrize("text", [
    "I took my tablet this morning as usual",
    "can you explain what a stroke is",
    "I had a flu shot in my arm yesterday",
])
def test_ordinary_text_is_read_and_is_not_an_emergency(triage, text):
    r = triage(text)
    assert r["understood"] is True and r["triage_level"] >= 4
