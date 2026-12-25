"""Regression tests for the safety fixes. Each test covers a fault that was found by probing."""

import pytest
from fastapi.testclient import TestClient

import api
from emergency_triage import EmergencyClassifier, EmergencyTriageRequest, VitalSigns
from emergency_triage.offline_triage_engine import normalize_urgency, select_offline_first_triage
from emergency_triage.vitals import check_vital_signs, news2_points, parse_vital_signs, to_vital_signs
from voice_of_the_patient import TRANSCRIPTION_CORRECTIONS, improve_transcription


def _gemma(urgency, confidence=0.95):
    return {
        "urgency": urgency, "reasons": ["model reason"], "actions": ["Rest at home"],
        "specialist": "general", "confidence": confidence, "doctor_response": "MODEL TEXT",
    }


@pytest.fixture
def consult(monkeypatch):
    """Post a consultation with a stubbed model answer and no speech."""
    monkeypatch.setattr(api, "OFFLINE_MODE", True)

    def _post(text, model=None, **fields):
        monkeypatch.setattr(api, "_run_local_gemma_triage", lambda *a, **k: model)
        response = TestClient(api.app).post(
            "/api/get-doctor-response", json={"patient_text": text, "language": "en", **fields}
        )
        assert response.status_code == 200
        return response.json()

    return _post


# --- The more severe opinion wins -------------------------------------------

def test_model_cannot_lower_critical_vitals(consult):
    result = consult("Feeling a bit unwell", _gemma("low"), spo2=80, heart_rate=160)
    assert result["urgency"] == result["urgency_level"] == "high"
    assert result["triage_source"] == "safety_escalation"
    assert "MODEL TEXT" not in result["doctor_response"]
    assert "108" in result["doctor_response"]


@pytest.mark.parametrize("language", ["hi", "mr"])
def test_escalation_is_written_in_the_patients_language(consult, language):
    result = consult("थकवा", _gemma("low"), language=language, spo2=80)
    assert result["urgency"] == "high"
    assert "108" in result["doctor_response"]
    assert "MODEL TEXT" not in result["doctor_response"]


@pytest.mark.parametrize("model", ["low", "medium", "high"])
@pytest.mark.parametrize("rules", ["low", "medium", "high"])
def test_final_urgency_is_the_maximum(model, rules):
    rank = ["low", "medium", "high"]
    triage, _ = select_offline_first_triage(_gemma(model), _gemma(rules), 0.6)
    assert triage["urgency"] == max(model, rules, key=rank.index)


def test_no_rule_matched_does_not_overrule_a_mild_answer(consult):
    result = consult("Slight dry skin on my elbow", _gemma("low"))
    assert result["urgency"] == "low"
    assert result["triage_source"] == "local_gemma"


# --- Failure is never "low" --------------------------------------------------

@pytest.mark.parametrize("label", ["", None, "???", "unknown"])
def test_unreadable_urgency_is_not_low(label):
    assert normalize_urgency(label) != "low"


@pytest.mark.parametrize("label", ["HIGH | MEDIUM", "very high", "severe", "उच्च", "emergency"])
def test_severe_labels_are_understood(label):
    assert normalize_urgency(label) == "high"
    assert api._normalize_local_gemma_urgency(label) == "high"


def test_everything_failing_is_not_low():
    triage, _ = select_offline_first_triage(None, None, 0.6)
    assert triage["urgency"] == "medium"
    triage, _ = select_offline_first_triage(_gemma("low"), None, 0.6)
    assert triage["urgency"] == "medium"


@pytest.mark.parametrize("language", ["en", "hi", "mr"])
def test_crash_does_not_reassure(consult, monkeypatch, language):
    def _crash(*args, **kwargs):
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(api, "_evaluate_red_flag_guardrail", _crash)
    result = consult("Mild cough", _gemma("low"), language=language)
    assert result["triage_source"] == "error_fallback"
    assert result["urgency"] == "medium"
    assert "108" in result["doctor_response"]
    assert "secret internal detail" not in result["doctor_response"]


# --- Red flags ---------------------------------------------------------------

@pytest.mark.parametrize("text", [
    "I have no chest pain, just a mild cold",
    "My father has no pain and his heart is fine",
    "No shortness of breath, small rash on hand",
    "no head injury, slight cough",
    "I do not have chest pain or shortness of breath",
    "Mild knee pain after gym, resting heart rate 62",
    "Mild knee pain.\n\n[Vital Signs]: Heart Rate: 80, BP: 120/80",
    "सीने में दर्द नहीं है, हल्की खांसी है",
    "मुझे सांस लेने में तकलीफ नहीं है, सिर्फ जुकाम है",
    "छातीत दुखत नाही, थोडा खोकला आहे",
    "seene mein dard nahi hai, halka bukhar hai",
    "मैं दिल्ली में हूं, सिर में दर्द है",
    "बहुत पसीना आता है और सिर में दर्द है",
])
def test_absent_red_flags_do_not_trigger(text):
    assert api._evaluate_red_flag_guardrail(text)["apply_guardrail"] is False


@pytest.mark.parametrize("text", [
    # "no"/"not"/"नहीं" that does NOT deny the symptom
    "I can't breathe",
    "no fever but severe chest pain",
    "No relief, chest pain continues",
    "No chest pain until today, now it is crushing",
    "The chest pain is not going away",
    "Not only chest pain but also sweating",
    "सीने में दर्द नहीं रुक रहा",
    # Plain language
    "My mouth is hanging on one side and I am talking funny",
    "It feels like an elephant sitting on my chest",
    "He is drowsy with a stiff neck and high temperature",
    "A snake bit my leg one hour ago",
    "My baby has had no urine since yesterday and is floppy",
    "my dad suddenly can't lift his right arm",
    "I want to kill myself",
    # Hindi, Marathi, Hinglish
    "साँस नहीं आ रही है",
    "छाती में बहुत दर्द है",
    "सांप ने काटा है",
    "बच्चे को दौरे पड़ रहे हैं",
    "माझ्या छातीत दुखत आहे",
    "साप चावला आहे",
    "बोलता येत नाहीये आणि तोंड वाकडं झालंय",
    "mujhe seene mein dard ho raha hai",
    "saans nahi aa rahi",
])
def test_red_flags_trigger(text):
    assert api._evaluate_red_flag_guardrail(text)["apply_guardrail"] is True
    # The separate emergency screen uses the same rules
    assert EmergencyClassifier().quick_classify(text)["call_108"] is True


@pytest.mark.parametrize("text", [
    "no poisoning, just a headache",
    "I use perfumes daily and have a mild rash",
    "इस विषय में जानकारी चाहिए",
    "I took 2 tablets of paracetamol for a headache",
    "I took 500 mg tablets for a headache",
])
def test_toxin_lane_ignores_denied_and_lookalike_words(text):
    assert api._evaluate_toxin_fast_lane(text)["apply_fast_lane"] is False


@pytest.mark.parametrize("text", [
    "my son drank kerosene", "I took 30 sleeping tablets", "bachche ne phenyl pi liya",
])
def test_toxin_lane_catches_household_poisons(text):
    assert api._evaluate_toxin_fast_lane(text)["apply_fast_lane"] is True


def test_keywords_match_whole_words():
    result = EmergencyClassifier().quick_classify("I initially had a mild cold")  # contains "tia"
    assert result["triage_level"] == 4


def test_every_category_has_a_label_in_every_language():
    from emergency_triage.red_flags import _PATTERNS
    for category in _PATTERNS:
        for language in ("hi", "mr"):
            assert api._contains_devanagari(api._localize_guardrail_categories([category], language))


# --- Vital signs --------------------------------------------------------------

def test_vitals_are_read_from_the_forms_own_example():
    vitals = parse_vital_signs("BP: 140/90, Heart Rate: 85 bpm, Temp: 101°F, Oxygen: 96%")
    assert vitals == {
        "bp_systolic": 140, "bp_diastolic": 90, "heart_rate": 85,
        "spo2": 96, "temperature": 38.3, "respiratory_rate": None,
    }


def test_impossible_readings_are_rejected_and_reported(consult):
    usable, rejected = check_vital_signs({"spo2": 9, "bp_systolic": 80, "bp_diastolic": 120, "heart_rate": 28})
    assert set(rejected) == {"spo2", "bp_systolic", "bp_diastolic"}
    assert to_vital_signs(usable).heart_rate == 30  # clamped, still critical

    result = consult("Feeling tired", _gemma("low"), spo2=9)
    assert any("oxygen" in notice for notice in result["notices"])


def test_extreme_reading_no_longer_disables_the_rules(consult):
    assert consult("Feeling tired", _gemma("low"), heart_rate=28)["urgency"] == "high"


@pytest.mark.parametrize("vitals,points", [
    (dict(respiratory_rate=8, oxygen_saturation=91, blood_pressure_systolic=90, heart_rate=40, temperature_celsius=35.0), [3, 3, 3, 3, 3]),
    (dict(respiratory_rate=9, oxygen_saturation=92, blood_pressure_systolic=91, heart_rate=41, temperature_celsius=35.1), [1, 2, 2, 1, 1]),
    (dict(respiratory_rate=12, oxygen_saturation=96, blood_pressure_systolic=111, heart_rate=51, temperature_celsius=36.1), [0, 0, 0, 0, 0]),
    (dict(respiratory_rate=20, oxygen_saturation=95, blood_pressure_systolic=219, heart_rate=90, temperature_celsius=38.0), [0, 1, 0, 0, 0]),
    (dict(respiratory_rate=21, oxygen_saturation=94, blood_pressure_systolic=220, heart_rate=91, temperature_celsius=38.1), [2, 1, 3, 1, 1]),
    (dict(respiratory_rate=25, oxygen_saturation=93, blood_pressure_systolic=110, heart_rate=131, temperature_celsius=39.1), [3, 2, 1, 3, 2]),
])
def test_news2_boundaries(vitals, points):
    assert list(news2_points(VitalSigns(**vitals)).values()) == points


@pytest.mark.parametrize("vitals,max_level", [
    # No single reading is critical, but NEWS2 is 10
    (dict(respiratory_rate=26, oxygen_saturation=93, blood_pressure_systolic=95, heart_rate=115, temperature_celsius=38.8), 2),
    (dict(blood_pressure_systolic=88), 2),
    (dict(blood_pressure_systolic=190, blood_pressure_diastolic=130), 2),
    (dict(respiratory_rate=28), 3),
])
def test_sick_patients_are_not_standard(vitals, max_level):
    result = EmergencyClassifier().classify(
        EmergencyTriageRequest(symptoms="feeling unwell", vital_signs=VitalSigns(**vitals))
    )
    assert result.triage_level <= max_level


def test_normal_vitals_are_not_escalated():
    result = EmergencyClassifier().classify(EmergencyTriageRequest(
        symptoms="slight cough",
        vital_signs=VitalSigns(heart_rate=72, blood_pressure_systolic=118, blood_pressure_diastolic=76,
                               oxygen_saturation=98, temperature_celsius=36.8, respiratory_rate=14),
    ))
    assert result.triage_level == 4


# --- Files, speech and context -----------------------------------------------

@pytest.mark.parametrize("language,phrase", [("en", "NOT read"), ("hi", "पढ़ी नहीं"), ("mr", "वाचल्या गेल्या नाहीत")])
def test_patient_is_told_that_files_were_not_read(consult, language, phrase):
    phrase = api.normalize_text(phrase)
    result = consult("Mild cough", _gemma("low"), language=language, pdf_data=[{"name": "report.pdf"}], pdf_count=1)
    assert phrase in api.normalize_text(result["doctor_response"])
    assert len(result["notices"]) == 1


def test_no_notice_without_files(consult):
    assert consult("Mild cough", _gemma("low"))["notices"] == []


@pytest.mark.parametrize("language,text", [
    ("hi", "मुझे छाती में दर्द है"), ("hi", "मुझसे चला नहीं जाता"), ("hi", "मेरी सास को बुखार है"),
    ("mr", "माझ्या छातीत दुखत आहे"), ("mr", "छाती दुखते, वैद्य कुठे आहेत"),
])
def test_correct_speech_is_left_alone(language, text):
    assert improve_transcription(text, language) == text


def test_spelling_slips_are_still_corrected():
    assert improve_transcription("मेरी छाति में दरद है", "hi") == "मेरी छाती में दर्द है"


def test_corrections_never_rewrite_a_correct_word():
    for corrections in TRANSCRIPTION_CORRECTIONS.values():
        for variations in corrections.values():
            assert not set(variations) & set(corrections)


def test_context_window_holds_the_reply():
    prompt_tokens = len(api._GEMMA_SYSTEM_PROMPT) / 3  # rough upper estimate
    assert api.LOCAL_GEMMA_NUM_CTX > api.LOCAL_GEMMA_NUM_PREDICT + prompt_tokens
