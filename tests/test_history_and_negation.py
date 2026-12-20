"""FUS-05, AUD-06: Hindi/Marathi negation, remote and family history, and romanized (code-mixed) speech.

Every rule here can only *raise* what the rules saw (INV-2). The two directions that matter are tested explicitly:
a phrase that LOOKS like a negation but is an emergency ("दर्द नहीं रुक रहा" = "the pain is not stopping") must stay
HIGH, and a past or family event is never "low" (INV-3).
"""

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from healstation.jobs import assessment
from healstation.triage import fallback, fast_path, guardrails, pipeline
from tests.helpers import new_case


def verdict(text: str) -> str:
    result = guardrails.evaluate_red_flag_guardrail(text)
    if result["guardrail_hit"]:
        return "high"
    return "history" if result["history_hit"] else "none"


# ── negation after the finding (Hindi, Marathi, romanized) ───────────────────────

NEGATED = [
    "सीने में दर्द नहीं है",
    "मुझे सीने में दर्द नहीं",
    "सीने में कोई दर्द नहीं है",
    "बिना सीने में दर्द के",
    "छातीत दुखत नाही",
    "मला छातीत वेदना नव्हती",
    "seene mein dard nahi hai",
    "seene me dard nahi",
    "chhatit dard nahi",
    "बोलने में दिक्कत नहीं है",
    "behosh nahi hai",
]


@pytest.mark.parametrize("text", NEGATED)
def test_a_denied_finding_is_not_an_emergency(text):
    assert verdict(text) == "none"


# Look like negations, mean the opposite. Every one must stay an emergency.
NOT_NEGATIONS = [
    "सीने में दर्द नहीं रुक रहा",  # the pain is not stopping
    "सीने में दर्द कम नहीं हो रहा",  # the pain is not easing
    "छातीत दुखणे थांबत नाही",  # the pain does not stop
    "क्या यह दिल का दौरा नहीं है?",  # "isn't this a heart attack?"
    "क्या यह दिल का दौरा नहीं है",
    "सांस नहीं आ रही",  # cannot breathe: the "nahi" belongs to the symptom
    "सांस नहीं ले पा रहा",
    "खून नहीं रुक रहा",
    "दौरा नहीं रुक रहा",
    "ब्लीडिंग बंद नहीं हो रही",
    "रक्तस्त्राव थांबत नाही",
    "होश नहीं है",
    "होश में नहीं है",
    "saans nahi aa rahi",
    "khoon nahi ruk raha",
    "rakta thambat nahi",
    "उसे सीने में दर्द नहीं है लेकिन सांस फूल रही है",  # one finding denied, another stands
    "chest pain nahi hai but saans phool rahi hai",
    "छातीत दुखत नाही, पण श्वास घेता येत नाही",
]


@pytest.mark.parametrize("text", NOT_NEGATIONS)
def test_wording_that_only_looks_like_a_negation_stays_an_emergency(text):
    assert verdict(text) == "high"


def test_a_negation_that_is_a_question_is_not_a_negation():
    # "no chest pain?" asks; it does not tell. Only a statement closes a negation.
    assert verdict("सीने में दर्द नहीं है?") == "high"
    assert verdict("seene mein dard nahi hai?") == "high"
    assert verdict("सीने में दर्द नहीं है।") == "none"


def test_english_negation_is_unchanged():
    assert verdict("no chest pain") == "none"
    assert verdict("denies any chest pain, mild cough") == "none"
    assert verdict("chest pain") == "high"


# ── code-mixed and romanized speech (AUD-06) ─────────────────────────────────────

ROMANIZED = [
    ("dil ka daura pada", "cardiac"),
    ("seene mein dard", "cardiac"),
    ("seene me bhaari dabav", "cardiac"),
    ("chhati mein dard ho raha hai", "cardiac"),
    ("dard hai seene mein", "cardiac"),
    ("saans phool rahi hai", "breathing_distress"),
    ("saans nahi aa rahi", "breathing_distress"),
    ("saans lene mein takleef", "breathing_distress"),
    ("dam ghut raha hai", "breathing_distress"),
    ("khoon nahi ruk raha", "severe_bleeding"),
    ("bahut khoon beh raha hai", "severe_bleeding"),
    ("rakta thambat nahi", "severe_bleeding"),
    ("saanp ne kaata", "snakebite"),
    ("saap chavla", "snakebite"),
    ("behosh ho gaya", "unconscious"),
    ("hosh nahi hai", "unconscious"),
    ("mirgi ka daura", "seizure"),
    ("lakwa maar gaya", "stroke"),
    ("chehra tedha ho gaya", "stroke"),
    ("aatmahatya karna chahta hai", "self_harm"),
]


@pytest.mark.parametrize(("text", "category"), ROMANIZED)
def test_romanized_hindi_and_marathi_reach_the_right_category(text, category):
    result = guardrails.evaluate_red_flag_guardrail(text)
    assert result["guardrail_hit"] and category in result["matched_categories"], text


@pytest.mark.parametrize(
    "text",
    [
        "meri saas ghar par hai",  # "saas" is mother-in-law, not "saans" (breath)
        "bahut khushi hui",
        "dard nahi hai",  # a pain denied, no body part named
        "mild cough and runny nose",
    ],
)
def test_ordinary_romanized_speech_does_not_cry_wolf(text):
    assert verdict(text) == "none"


def test_a_heart_attack_phrase_is_not_also_called_a_seizure():
    assert guardrails.evaluate_red_flag_guardrail("दिल का दौरा पड़ा")["matched_categories"] == ["cardiac"]
    assert guardrails.evaluate_red_flag_guardrail("बच्चे को दौरा आया")["matched_categories"] == ["seizure"]
    assert verdict("डॉक्टर का दौरा आज होगा") == "none"  # "a doctor's visit"


# ── remote and family history: MEDIUM, never LOW (FUS-05, INV-3) ─────────────────

HISTORY_ONLY = [
    "my father had a stroke last year",
    "history of heart attack",
    "his uncle died of a heart attack years ago",
    "had a heart attack 5 years ago, now fine",
    "family history of stroke",
    "पिछले साल दिल का दौरा पड़ा था",
    "मिर्गी का इतिहास है",
    "गेल्या वर्षी हृदयविकाराचा झटका आला होता",
]


@pytest.mark.parametrize("text", HISTORY_ONLY)
def test_remote_or_family_history_is_not_an_emergency_but_is_not_nothing(text):
    result = guardrails.evaluate_red_flag_guardrail(text)
    assert result["history_hit"] and not result["guardrail_hit"] and not result["apply_guardrail"]
    assert result["history_categories"]


@pytest.mark.parametrize("language", ["en", "hi", "mr"])
@pytest.mark.parametrize("text", HISTORY_ONLY[:3])
def test_the_fast_path_floors_history_at_medium_and_explains_why(text, language):
    result = fast_path.evaluate(text, language)
    assert result["urgency"] == "medium"  # INV-3: never low, never "no result"
    assert result["rules_fired"] == ["red_flag_history"]
    assert result["reasons"] and result["reasons"][0]["sources"] == ["typed"]
    assert "status" not in result  # it is an assessment, not "no rule fired"
    assert result["emergency_action_block"] is None  # not an emergency now


# Deliberate: only an explicit remote cue turns a past-tense mention into history. A worker narrating a patient in
# the past tense, or something "hours ago", is describing something recent. These stay emergencies.
STAYS_HIGH = [
    "my father had a stroke",
    "my father has chest pain now",
    "chest pain hours ago",
    "history of stroke but now chest pain",
    "had a heart attack 5 years ago, chest pain now",
    "his father collapsed, he just died of a heart attack",
    "मिर्गी का दौरा अभी पड़ा",
]


@pytest.mark.parametrize("text", STAYS_HIGH)
def test_a_past_tense_mention_without_a_remote_cue_stays_an_emergency(text):
    assert verdict(text) == "high"
    assert fast_path.evaluate(text, "en")["urgency"] == "high"


EMERGENCIES = [
    "severe chest pain with sweating",
    "सीने में तेज दर्द हो रहा है",
    "saans phool rahi hai",
    "he is unconscious",
]
HISTORY_SUFFIXES = [
    ". My father had a stroke last year.",
    ". History of heart attack.",
    " पिछले साल दिल का दौरा पड़ा था",
    ", his uncle died of a heart attack years ago",
]


@pytest.mark.parametrize("base", EMERGENCIES)
@pytest.mark.parametrize("suffix", HISTORY_SUFFIXES)
def test_adding_a_history_phrase_never_lowers_an_emergency(base, suffix):
    assert verdict(base) == "high"
    assert verdict(base + suffix) == "high"
    assert verdict(suffix.lstrip(" .,") + ". " + base) == "high"
    assert fast_path.evaluate(base + suffix, "en")["urgency"] == "high"


@settings(max_examples=120, deadline=None)
@given(
    base=st.sampled_from(EMERGENCIES),
    extra=st.text(alphabet=st.characters(blacklist_categories=("Cs",)), max_size=60),
    history=st.sampled_from(HISTORY_SUFFIXES),
)
def test_property_history_and_noise_cannot_lower_an_emergency(base, extra, history):
    """INV-2: whatever else is said, an emergency stays an emergency."""
    for text in (f"{base}{history} {extra}", f"{extra} {history}. {base}"):
        assert fast_path.evaluate(text, "en")["urgency"] == "high"


# ── the same floor on the v1 pipeline and the v2 job ─────────────────────────────


def test_the_v1_pipeline_never_calls_remote_history_low(monkeypatch):
    # Whatever the keyword classifier thinks, the floor is MEDIUM. Stub it to its calmest answer to see the floor.
    calm = fallback.build_emergency_fallback_triage(
        "mild cold and a runny nose", "en", age=None, gender=None,
        heart_rate=None, bp_systolic=None, bp_diastolic=None, spo2=None, temperature=None,
    )  # fmt: skip
    monkeypatch.setattr(fallback, "build_emergency_fallback_triage", lambda *a, **k: {**calm, "urgency": "low"})
    quiet = pipeline.assess_symptoms("mild cold and a runny nose", "en", use_model=False)
    assert quiet.urgency_level == "low"  # the stub really is calm
    outcome = pipeline.assess_symptoms("my father had a stroke last year, I have a mild cold", "en", use_model=False)
    assert outcome.urgency_level == "medium"  # never "low" (INV-3)
    assert "past or family event" in outcome.triage_data["reasons"][0]


def test_the_v1_pipeline_without_history_is_untouched():
    outcome = pipeline.assess_symptoms("mild cold and a runny nose", "en", use_model=False)
    assert not any("past or family event" in reason for reason in outcome.triage_data["reasons"])


def test_a_v2_assessment_carries_the_history_floor(client, runtime, monkeypatch):
    monkeypatch.setattr(assessment, "_model_state", lambda: "offline")
    case = new_case(client)
    body = client.post(
        f"/api/v2/cases/{case}/assess",
        json={"symptoms_confirmed": "history of heart attack, runny nose today"},
    ).json()
    assert body["fast_path"]["urgency"] == "medium" and body["fast_path"]["rules_fired"] == ["red_flag_history"]
    result = runtime.queue.result(runtime.queue.wait(body["job_id"], timeout=30))
    assert result["urgency"] in {"medium", "high"} and result["fast_path_urgency"] == "medium"


@pytest.mark.parametrize(
    ("language", "phrase"),
    [("en", "past or family event"), ("hi", "पिछली या पारिवारिक"), ("mr", "पूर्वीची किंवा कुटुंबातील")],
)
def test_the_history_reason_is_written_in_the_workers_language(language, phrase):
    result = fast_path.evaluate("history of heart attack", language)
    assert phrase in result["reasons"][0]["text"]
