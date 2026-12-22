"""Vital signs, LLM-output handling and failure modes: does the system fail SAFE?"""
import base64

import pytest

import api

STABLE = "Feeling tired and weak since morning"


# ---------------------------------------------------------------- vital signs
@pytest.mark.parametrize("vitals", [
    {"spo2": 45}, {"heart_rate": 28}, {"bp_systolic": 45, "bp_diastolic": 25}, {"temperature": 33.0},
], ids=["spo2_45", "pulse_28", "bp_45_25", "temp_33C"])
def test_dying_patient_vitals_are_high_urgency(consult, vitals):
    r = consult(STABLE, **vitals)          # LLM unavailable -> rule engine
    assert r["urgency"] == "high", f"{vitals} -> {r['urgency']} {r['reasons']}"


@pytest.mark.parametrize("vitals", [
    {"blood_pressure_systolic": 84, "blood_pressure_diastolic": 50},
    {"blood_pressure_systolic": 190, "blood_pressure_diastolic": 135},
    {"respiratory_rate": 29},
], ids=["shock_bp_84_50", "hypertensive_crisis_190_135", "resp_rate_29"])
def test_dangerous_vitals_are_not_called_normal(triage, vitals):
    r = triage(STABLE, vital_signs=vitals)
    assert r["scores"]["vitals_concern_level"] != "normal"


def test_healthy_newborn_vitals_are_not_critical(triage):
    r = triage("Routine newborn visit, feeding well", age=0,
               vital_signs={"heart_rate": 152, "respiratory_rate": 45, "oxygen_saturation": 98, "temperature_celsius": 36.9})
    assert r["scores"]["vitals_concern_level"] == "normal", "adult thresholds applied to a newborn"


def test_vitals_typed_in_the_format_the_ui_suggests_are_read():
    # Placeholder text shown in App.jsx: "BP: 140/90, Heart Rate: 85 bpm, Temp: 101°F, Oxygen: 96%"
    v = api._parse_vital_signs_from_text("x\n\n[Vital Signs]: BP: 70/40, Heart Rate: 130 bpm, Temp: 104°F, Oxygen: 78%")
    assert (v["bp_systolic"], v["heart_rate"], v["spo2"]) == (70, 130, 78), v
    assert v["temperature"] == pytest.approx(40.0, abs=0.1)


def test_fahrenheit_temperature_does_not_disable_the_rule_engine(consult):
    # "104" is out of the Celsius range: the whole fallback engine throws and is discarded.
    r = consult("He is unconscious. Temperature: 104")
    assert r["urgency"] == "high", (r["urgency"], r["reasons"])


def test_llm_cannot_downgrade_critical_vitals(consult, llm):
    llm(urgency="low")
    assert consult(STABLE, spo2=70, heart_rate=165)["urgency"] == "high"


# ------------------------------------------------------------ LLM output safety
@pytest.mark.parametrize("text", [
    "I think he is having a heart attack", "She is unconscious and not responding",
    "My wife had a stroke just now", "He has no pulse", "Snake bite on the foot",
    "छाती में बहुत दर्द हो रहा है", "वडील बेशुद्ध पडले आहेत",
])
def test_llm_cannot_downgrade_obvious_emergency(consult, llm, text):
    llm(urgency="low")
    r = consult(text)
    assert r["urgency"] == "high", f"'{text}' -> {r['urgency']} (source={r['triage_source']})"


@pytest.mark.parametrize("word", ["emergency", "HIGH URGENCY", "very high", "severe", "high - call 108", "emergent", "उच्च"])
def test_llm_urgency_synonyms_are_not_read_as_low(consult, llm, word):
    llm(urgency=word)
    assert consult(STABLE)["urgency"] != "low", f"LLM said '{word}', app shows LOW"


def test_internal_error_is_not_presented_as_low_urgency(consult, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("disk full")
    monkeypatch.setattr(api, "select_offline_first_triage", boom)
    assert consult("My father collapsed")["urgency"] != "low"


@pytest.mark.parametrize("text", ["மார்பு வலி மற்றும் மூச்சுத் திணறல்", "saans nahi aa rahi hai, seene mein bahut dard", "qwxz zzkk pplq"],
                         ids=["tamil_chest_pain", "romanised_hindi_cannot_breathe", "gibberish"])
def test_text_the_engine_cannot_understand_is_not_reassured(triage, text):
    r = triage(text)
    assert r["triage_level"] <= 3 or r["confidence"] < 0.5, \
        f"understood nothing, yet: '{r['primary_action']['action_text']}' at {r['confidence']:.0%} confidence"


# ---------------------------------------------------------- multi-input handling
def test_typed_danger_is_used_when_voice_is_mild(consult, llm):
    # App.jsx sends patient_text = transcription || textInput, so typed text only arrives as typed_text.
    llm(urgency="low")
    r = consult("mild cold", transcription_text="mild cold", typed_text="severe chest pain since one hour")
    assert "conservative triage selected" in r["consensus_explanation"]["resolution_reason"]
    assert r["urgency"] == "high", "claims conservative triage but ignored the typed chest pain"


def _pdf(text):
    stream = f"BT /F1 12 Tf 20 100 Td ({text}) Tj ET".encode()
    objs = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 600 200]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
            b"<</Length %d>>stream\n" % len(stream) + stream + b"\nendstream",
            b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj" % i + o + b"endobj\n"
    x = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % o for o in offs)
    return out + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % x


@pytest.mark.parametrize("kind", ["pdf", "image"])
def test_uploaded_report_is_analysed_or_user_is_told(monkeypatch, tmp_path, kind):
    from fastapi.testclient import TestClient
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(api, "text_to_speech_for_api", lambda *a, **k: None)
    sent = []

    class Resp:
        def raise_for_status(self): pass
        def json(self): return {"message": {"content": '{"urgency":"low","confidence":0.9,"reasons":["r"],"actions":["a"],"specialist":"general","doctor_response":"Fine."}'}}
    monkeypatch.setattr(api.requests, "post", lambda url, json=None, **k: sent.append(str(json)) or Resp())

    data = base64.b64encode(_pdf("TROPONIN 9.8 ng/mL CRITICAL") if kind == "pdf" else b"\x89PNG-xray").decode()
    body = {"patient_text": "Please check my report"}
    body.update({"pdf_data": [{"name": "lab.pdf", "data": data}]} if kind == "pdf" else {"image_data": [data]})
    r = TestClient(api.app).post("/api/get-doctor-response", json=body).json()
    used = ("TROPONIN" in sent[0]) if kind == "pdf" else (data in sent[0])
    told = any(w in r["doctor_response"].lower() for w in ("could not", "not analy", "unable"))
    assert used or told, f"{kind} silently discarded; app says: {r['consensus_explanation']['resolution_reason']}"
