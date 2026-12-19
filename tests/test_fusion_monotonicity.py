"""FUS-02 / INV-2: whatever is added to an assessment, the urgency never goes down.

Final urgency is the maximum over every source, so each stage must be monotone. These property tests try
random combinations of what a worker can add to a case — more symptom text, vitals, report findings — and
random model answers, and assert nothing ever lowers what an earlier stage decided.
"""

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from healstation.jobs import assessment
from healstation.labs.critical import Finding
from healstation.triage import fast_path, pipeline
from healstation.triage.fast_path import URGENCY_RANK, max_urgency

LEVELS = [None, "low", "medium", "high"]
SETTINGS = settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow])

PHRASES = [
    "crushing chest pain with sweating",
    "cannot breathe",
    "she drank pesticide",
    "snake bite on the leg",
    "mild cough for two days",
    "sore throat",
    "no chest pain",
    "headache since morning",
    "बच्चे को तेज़ बुखार है",
    "छातीत दुखत आहे",
    "seene mein dard",
    "feeling tired",
]
text_fragments = st.lists(st.sampled_from(PHRASES) | st.text(max_size=40), min_size=0, max_size=4)

vitals_values = st.fixed_dictionaries(
    {},
    optional={
        "heart_rate": st.floats(0, 300, allow_nan=False),
        "bp_systolic": st.floats(0, 300, allow_nan=False),
        "bp_diastolic": st.floats(0, 200, allow_nan=False),
        "spo2": st.floats(0, 100, allow_nan=False),
        "temperature": st.floats(25, 45, allow_nan=False),
    },
)
findings = st.lists(
    st.builds(
        Finding,
        key=st.sampled_from(["potassium", "sodium", "glucose", "haemoglobin"]),
        value_text=st.sampled_from(["7.1", "2.1", "600", "4"]),
        unit=st.just("mmol/L"),
        direction=st.sampled_from(["low", "high"]),
        page=st.integers(1, 5),
        attachment_id=st.just("att"),
        old_result=st.booleans(),
    ),
    max_size=3,
)
languages = st.sampled_from(["en", "hi", "mr"])


def rank(result: dict) -> int:
    return URGENCY_RANK[result["urgency"]]


@SETTINGS
@given(levels=st.lists(st.sampled_from(LEVELS), min_size=1, max_size=6))
def test_max_urgency_is_at_least_every_input_and_one_of_them(levels):
    result = max_urgency(*levels)
    assert all(URGENCY_RANK[result] >= URGENCY_RANK[level] for level in levels)
    assert result in levels


@SETTINGS
@given(base=text_fragments, extra=text_fragments, language=languages)
def test_appending_symptom_text_never_lowers_the_rules(base, extra, language):
    """Appended text (a later sentence, a transcript added to typed text) cannot hide what was already said."""
    before = " ".join(base)
    after = before + ". " + " ".join(extra)
    assert rank(fast_path.evaluate(after, language)) >= rank(fast_path.evaluate(before, language))


@SETTINGS
@given(text=text_fragments, vitals=vitals_values, language=languages)
def test_adding_vitals_never_lowers_the_rules(text, vitals, language):
    symptoms = " ".join(text)
    assert rank(fast_path.evaluate(symptoms, language, vitals)) >= rank(fast_path.evaluate(symptoms, language))


@SETTINGS
@given(text=text_fragments, vitals=vitals_values, labs=findings, language=languages)
def test_adding_report_findings_never_lowers_the_rules(text, vitals, labs, language):
    symptoms = " ".join(text)
    before = fast_path.evaluate(symptoms, language, vitals)
    after = fast_path.evaluate(symptoms, language, vitals, lab_findings=labs)
    assert rank(after) >= rank(before)
    if any(not f.old_result for f in labs):
        assert after["urgency"] == "high"  # a current critical value is never softened by anything else


@SETTINGS
@given(text=text_fragments, vitals=vitals_values, labs=findings, language=languages)
def test_the_rules_never_return_low_and_say_so_when_nothing_fired(text, vitals, labs, language):
    """INV-3: the rules either escalate or decline to assess; they never call anyone 'low'."""
    result = fast_path.evaluate(" ".join(text), language, vitals, lab_findings=labs)
    assert result["urgency"] in {None, "medium", "high"}
    if result["urgency"] is None:
        assert result["status"] == "no_emergency_rule_triggered" and result["rules_fired"] == []


def _outcome(model_urgency: str) -> pipeline.TriageOutcome:
    data = {"urgency": model_urgency, "reasons": ["r"], "actions": ["a"], "specialist": "general", "confidence": 0.9}
    return pipeline.TriageOutcome(
        triage_data=data,
        triage_source="local_gemma",
        specialist_recommendation="general",
        urgency_level=model_urgency,
        doctor_text="text",
        model_attempted=True,
        model_responded=True,
    )


@SETTINGS
@given(rule=st.sampled_from(LEVELS), model=st.sampled_from(["low", "medium", "high"]))
def test_the_final_result_is_the_maximum_of_the_rules_and_the_model(rule, model):
    fast = {"urgency": rule, "reasons": [], "emergency_action_block": None}
    result = assessment.build_result(_outcome(model), fast, model_status="used")
    assert result["urgency"] == max_urgency(rule, model)
    assert rank(result) >= URGENCY_RANK[rule] and rank(result) >= URGENCY_RANK[model]
    assert result["fast_path_urgency"] == rule
