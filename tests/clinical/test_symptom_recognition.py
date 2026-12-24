"""Does the rule-based emergency screen (the 'works even if AI fails' failsafe) recognise emergencies?"""
import pytest

from .vignettes import BENIGN_CONSULT, BENIGN_TRIAGE, EMERGENCIES_EN, PARALLEL_EMERGENCIES, QUICK_BUTTONS


@pytest.mark.parametrize("name,text", EMERGENCIES_EN, ids=[v[0] for v in EMERGENCIES_EN])
def test_real_emergency_is_sent_to_108(triage, name, text):
    r = triage(text)
    assert r["triage_level"] <= 2, f"UNDER-TRIAGE: level {r['triage_level']} -> '{r['primary_action']['action_text']}'"


@pytest.mark.parametrize("lang", ["en", "hi", "mr"])
@pytest.mark.parametrize("case", PARALLEL_EMERGENCIES, ids=[v[0] for v in PARALLEL_EMERGENCIES])
def test_same_emergency_same_urgency_in_every_language(triage, case, lang):
    text = case[{"en": 1, "hi": 2, "mr": 3}[lang]]
    r = triage(text, language=lang)
    assert r["triage_level"] <= 2, f"UNDER-TRIAGE ({lang}): '{text}' -> level {r['triage_level']}"


@pytest.mark.parametrize("lang,button", [(l, b) for l, bs in QUICK_BUTTONS.items() for b in bs],
                         ids=[f"{l}-{i}" for l, bs in QUICK_BUTTONS.items() for i, _ in enumerate(bs)])
def test_apps_own_emergency_button_is_an_emergency(triage, lang, button):
    r = triage(button, language=lang)
    # A bare "severe headache" may be a migraine: same-day care (level 3) is acceptable there.
    limit = 3 if button in {"Severe Headache", "तेज सिरदर्द", "तीव्र डोकेदुखी"} else 2
    assert r["triage_level"] <= limit, f"button '{button}' -> level {r['triage_level']}: '{r['primary_action']['action_text']}'"


@pytest.mark.parametrize("name,text", BENIGN_TRIAGE, ids=[v[0] for v in BENIGN_TRIAGE])
def test_benign_case_does_not_call_ambulance(triage, name, text):
    r = triage(text)
    assert not r["call_108"], f"OVER-TRIAGE: level {r['triage_level']}, {r['detected_conditions']}"


@pytest.mark.parametrize("name,text", BENIGN_CONSULT, ids=[v[0] for v in BENIGN_CONSULT])
def test_benign_consultation_does_not_raise_emergency(consult, llm, name, text):
    llm(urgency="low")
    r = consult(text)
    assert r["emergency_action_block"] is None, f"false alarm via {r['triage_source']}: {r['reasons']}"
