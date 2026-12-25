"""
What the patient gets back: vital signs are never dropped, and the advice holds
no internal scores or half-translated lines. The model is replaced by a stand-in.
"""
import re
import sys
from pathlib import Path

import pytest
from fastapi import BackgroundTasks

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import api  # noqa: E402


@pytest.fixture(autouse=True)
def no_speech(monkeypatch):
    monkeypatch.setattr(api, "TEXT_ONLY_MODE", True)
    monkeypatch.setattr(api, "_run_local_gemma_triage", lambda *a, **k: None)


def ask(text, language="en", **vitals):
    request = api.ConsultationRequest(patient_text=text, language=language, **vitals)
    return api.get_consultation(request, BackgroundTasks())


def model_says_low(monkeypatch):
    monkeypatch.setattr(api, "_run_local_gemma_triage", lambda *a, **k: {
        "urgency": "low", "reasons": ["r"], "actions": ["a"], "specialist": "general",
        "confidence": 0.95, "doctor_response": "You are fine.",
    })


@pytest.mark.parametrize("text", ["", " ", "ok", "hi"])
def test_dangerous_vitals_count_even_with_no_symptom_text(text):
    assert ask(text, spo2=80)["urgency_level"] == "high"


def test_vitals_alone_are_not_called_unreadable_text():
    assert api.NOT_UNDERSTOOD_TEXT["en"] not in ask("", spo2=80)["doctor_response"]
    # Text that really cannot be read still says so.
    assert api.NOT_UNDERSTOOD_TEXT["en"] in ask("xyzzy qwerty", spo2=80)["doctor_response"]


def test_the_model_cannot_lower_vitals_sent_without_text(monkeypatch):
    model_says_low(monkeypatch)
    assert ask("", spo2=80)["urgency_level"] == "high"


def test_normal_vitals_without_text_are_not_reassurance(monkeypatch):
    model_says_low(monkeypatch)
    assert ask("", heart_rate=75, spo2=98)["urgency_level"] != "low"


@pytest.mark.parametrize("language,text", [
    ("en", "mild cough for two days"),
    ("hi", "दो दिन से हल्की खांसी है"),
    ("mr", "दोन दिवसांपासून थोडा खोकला आहे"),
    ("hi", "मुझे घबराहट हो रही है"),
])
def test_advice_shows_no_internal_risk_score(language, text):
    answer = ask(text, language)["doctor_response"]
    assert not re.search(r"risk score|\d+/10|MINIMAL|MODERATE", answer, re.IGNORECASE), answer


@pytest.mark.parametrize("language,text,vitals", [
    ("hi", "दो दिन से हल्की खांसी है", {}),
    ("mr", "दोन दिवसांपासून थोडा खोकला आहे", {}),
    ("hi", "हल्की खांसी है", {"spo2": 80}),
    ("mr", "थोडा खोकला आहे", {"heart_rate": 150}),
])
def test_hindi_and_marathi_advice_has_no_english_sentences(language, text, vitals):
    answer = ask(text, language, **vitals)["doctor_response"]
    assert not re.search(r"[A-Za-z]{3,}\s+[A-Za-z]{2,}", answer), answer
