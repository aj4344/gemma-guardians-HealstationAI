"""FUS-04: which two sources disagreed, recorded without ever changing the urgency (INV-2)."""

from datetime import date

import pytest

from healstation.fusion import conflicts
from healstation.jobs import assessment
from healstation.triage import consensus, model_client
from tests.helpers import new_case, text_pdf, upload

# ── how serious does the text say it is? ─────────────────────────────────────────


@pytest.mark.parametrize(
    "text",
    [
        "just a mild cold, feeling fine",
        "slight cough",
        "हल्की सर्दी है, ठीक हूं",
        "हलका ताप आहे",
        "halka bukhar hai, theek hai",
    ],
)
def test_text_that_says_nothing_serious_is_benign(text):
    assert conflicts.text_severity(text) == "benign"


@pytest.mark.parametrize(
    "text",
    ["mild fever but severe chest pain", "हल्की खांसी पर सीने में दर्द है", "feeling fine but saans phool rahi hai"],
)
def test_a_mild_word_never_hides_a_severe_one(text):
    assert conflicts.text_severity(text) == "severe"


@pytest.mark.parametrize("text", ["fever", "cough for two days", "", None])
def test_text_that_does_not_say_either_way_is_neutral(text):
    assert conflicts.text_severity(text) == "neutral"


# ── text against measurements ────────────────────────────────────────────────────

FAST = {
    "urgency": "high",
    "rules_fired": ["critical_vitals", "critical_labs", "image_assist"],
    "reasons": [
        {"text": "SpO2 78", "sources": ["vitals"]},
        {"text": "Potassium 7.1", "sources": ["report:abc:p1"]},
        {"text": "AI observation", "sources": ["image:def"]},
        {"text": "from the text", "sources": ["typed"]},
    ],
}


def test_mild_text_against_each_kind_of_evidence_names_the_pair():
    found = conflicts.against_evidence("just a mild cold", FAST)
    assert [(c.kind, c.between) for c in found] == [
        ("text_vs_vitals", ("symptoms", "vitals")),
        ("text_vs_report", ("symptoms", "report:abc:p1")),
        ("text_vs_image", ("symptoms", "image:def")),
    ]
    assert all(c.used_urgency == "high" for c in found)


def test_neutral_or_severe_text_is_not_a_contradiction():
    assert conflicts.against_evidence("fever", FAST) == []  # says nothing either way
    assert conflicts.against_evidence("mild fever, severe chest pain", FAST) == []  # already severe
    assert conflicts.against_evidence("just a mild cold", {"urgency": None, "reasons": []}) == []
    quiet = {"urgency": None, "rules_fired": ["critical_vitals"], "reasons": [{"text": "x", "sources": ["vitals"]}]}
    assert conflicts.against_evidence("just a mild cold", quiet) == []  # no urgency was raised, nothing to contradict


def test_an_old_report_value_is_not_called_critical():
    fast = {
        "urgency": "medium",
        "rules_fired": ["old_critical_labs"],
        "reasons": [{"text": "x", "sources": ["report:a:p1"]}],
    }
    assert conflicts.against_evidence("just a mild cold", fast) == []


@pytest.mark.parametrize("language", ["en", "hi", "mr"])
def test_each_conflict_has_a_message_in_the_workers_language(language):
    for conflict in conflicts.against_evidence("just a mild cold", FAST):
        message = conflict.public(language)["message"]
        assert message and (language == "en") == message.isascii()


# ── typed text against the recording (v1 consensus block) ────────────────────────


def _consensus(typed, transcript):
    return consensus.build_consensus_explanation("x", typed, transcript, [], [], "high")


def test_typed_and_transcript_disagreeing_names_the_pair():
    result = _consensus("mild headache", "severe chest pain and shortness of breath")
    assert result["conflict"] is True
    assert result["conflicts"][0]["between"] == ["typed", "transcript"]
    assert "more serious reading" in result["conflicts"][0]["message"]


def test_typed_and_transcript_that_agree_are_not_a_conflict():
    assert _consensus("mild headache", "mild headache")["conflicts"] == []
    assert _consensus("chest pain", "severe chest pain")["conflicts"] == []
    assert _consensus("mild headache", None)["conflicts"] == []


# ── end to end: the result says so, and the urgency does not change ──────────────


def test_a_v2_result_names_vitals_against_mild_text(client, runtime, monkeypatch):
    monkeypatch.setattr(assessment, "_model_state", lambda: "offline")
    body = client.post(
        f"/api/v2/cases/{new_case(client)}/assess",
        json={"symptoms_confirmed": "just a mild cold, feeling fine", "vitals": {"spo2": 78}},
    ).json()
    result = runtime.queue.result(runtime.queue.wait(body["job_id"], timeout=30))
    assert result["urgency"] == "high"  # INV-2: the conflict is recorded, the higher level is used
    assert result["conflict"] is True
    assert [c["between"] for c in result["conflicts"]] == [["symptoms", "vitals"]]
    assert result["conflicts"][0]["used_urgency"] == "high" and result["conflicts"][0]["message"]


def test_a_v2_result_without_a_contradiction_has_no_conflict(client, runtime, monkeypatch):
    monkeypatch.setattr(assessment, "_model_state", lambda: "offline")
    for symptoms, vitals in [("fever for two days", {"spo2": 78}), ("just a mild cold", {"spo2": 97})]:
        body = client.post(
            f"/api/v2/cases/{new_case(client)}/assess", json={"symptoms_confirmed": symptoms, "vitals": vitals}
        ).json()
        result = runtime.queue.result(runtime.queue.wait(body["job_id"], timeout=30))
        assert result["conflict"] is False and result["conflicts"] == []


def test_a_v2_result_names_a_report_against_mild_text(client, runtime, monkeypatch):
    class FixedDate(date):
        @classmethod
        def today(cls):
            return cls(2026, 3, 20)

    from healstation.labs import summary

    monkeypatch.setattr(summary, "date", FixedDate)
    monkeypatch.setattr("healstation.labs.parser.date", FixedDate)
    monkeypatch.setattr(assessment, "_model_state", lambda: "offline")
    monkeypatch.setattr(model_client, "run_local_gemma_triage", lambda *a, **k: None)
    case = new_case(client)
    lines = ["Reported on: 18/03/2026", "Potassium 7.1 mmol/L 3.5 - 5.1"]
    sent = upload(client, case, text_pdf(lines), filename="lab.pdf", content_type="application/pdf")
    runtime.queue.wait(sent.json()["job_id"], timeout=60)
    body = client.post(f"/api/v2/cases/{case}/assess", json={"symptoms_confirmed": "just a mild cold"}).json()
    result = runtime.queue.result(runtime.queue.wait(body["job_id"], timeout=30))
    assert result["urgency"] == "high"
    assert [c["kind"] for c in result["conflicts"]] == ["text_vs_report"]
    assert result["conflicts"][0]["between"][1] == f"report:{sent.json()['attachment_id']}:p1"


def test_recording_a_conflict_never_changes_the_urgency():
    """INV-2: build_result takes the conflict as a note; the urgency is max(sources) either way."""
    from tests.test_fusion_monotonicity import _outcome

    fast = {**FAST, "emergency_action_block": None}
    with_text = assessment.build_result(_outcome("low"), fast, model_status="used", symptoms="just a mild cold")
    without = assessment.build_result(_outcome("low"), fast, model_status="used", symptoms="")
    assert with_text["urgency"] == without["urgency"] == "high"
    assert with_text["conflict"] is True and without["conflict"] is False


@pytest.mark.parametrize(
    ("language", "phrase"),
    [("hi", "विवरण हल्का लगता है"), ("mr", "वर्णन सौम्य वाटते"), ("en", "The description sounds mild")],
)
def test_the_message_says_the_description_sounds_mild(language, phrase):
    (conflict, *_) = conflicts.against_evidence("just a mild cold", FAST)
    assert conflict.public(language)["message"].startswith(phrase)


def test_text_that_the_guardrail_calls_an_emergency_is_never_benign():
    assert conflicts.text_severity("halka bukhar hai, behosh ho gaya") == "severe"  # no English marker in it
