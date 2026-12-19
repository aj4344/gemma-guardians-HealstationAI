"""FUS-06: the model's output must satisfy the schema; one repair attempt; otherwise the rules decide (INV-3)."""

import json
import logging

import pytest

from healstation.triage import model_client, pipeline, schema

VALID = {
    "urgency": "medium",
    "reasons": ["Fever for three days"],
    "actions": ["Drink fluids", "Review in 24 hours"],
    "specialist": "general",
    "confidence": 0.8,
    "doctor_response": "Please rest and recheck tomorrow.",
}


def reply(**changes):
    payload = {**VALID, **changes}
    return json.dumps({k: v for k, v in payload.items() if v is not ...})


@pytest.fixture
def chat(monkeypatch):
    """Scripted model replies; records every message list it was sent."""
    script, sent = [], []

    def fake(messages, timeout):
        sent.append({"messages": [dict(m) for m in messages], "timeout": timeout})
        return script.pop(0)

    monkeypatch.setattr(model_client, "_chat", fake)
    monkeypatch.setattr(model_client, "ENABLE_LOCAL_TRIAGE", True)
    return script, sent


# ── check() ──────────────────────────────────────────────────────────────────────


def test_a_valid_payload_passes_unchanged():
    tidied, problems = schema.check(VALID)
    assert problems == [] and tidied == VALID


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({"urgency": "critical"}, "urgency"),
        ({"urgency": None}, "urgency"),
        ({"urgency": "HIGH"}, "urgency"),
        ({"reasons": []}, "reasons"),
        ({"reasons": "just text"}, "reasons"),
        ({"reasons": [""]}, "reasons"),
        ({"actions": None}, "actions"),
        ({"actions": [{"nested": 1}]}, "actions"),
        ({"doctor_response": ""}, "doctor_response"),
        ({"doctor_response": 7}, "doctor_response"),
    ],
)
def test_unusable_required_fields_are_reported(changes, problem):
    tidied, problems = schema.check({**VALID, **changes})
    assert tidied is None and problem in problems


def test_missing_fields_and_wrong_shapes_are_reported():
    assert schema.check([VALID]) == (None, ["shape"])
    assert schema.check(None) == (None, ["shape"])
    tidied, problems = schema.check({"urgency": "low"})
    assert tidied is None and set(problems) == {"reasons", "actions", "doctor_response"}


def test_harmless_values_are_tidied_not_rejected():
    tidied, problems = schema.check(
        {**VALID, "specialist": "Witch Doctor", "confidence": 7, "reasons": ["a"] * 20, "actions": ["x" * 5000]}
    )
    assert problems == []
    assert tidied["specialist"] == "general" and tidied["confidence"] == 1.0
    assert len(tidied["reasons"]) == schema.MAX_ITEMS and len(tidied["actions"][0]) == schema.MAX_ITEM_CHARS
    assert schema.check({**VALID, "confidence": "high"})[0]["confidence"] == 0.5
    assert schema.check({**VALID, "confidence": -3})[0]["confidence"] == 0.0
    assert schema.check({**VALID, "specialist": "Cardiologist "})[0]["specialist"] == "cardiologist"


def test_the_repair_message_names_the_problems_and_nothing_else():
    message = schema.repair_message(["urgency", "reasons"])
    assert "urgency" in message and "reasons" in message and "JSON" in message
    assert schema.repair_message(["something_unknown"])  # never empty or raising


# ── the exchange with the model ──────────────────────────────────────────────────


def test_a_valid_reply_is_used_without_a_second_request(chat):
    script, sent = chat
    script.append(reply())
    assert model_client.run_local_gemma_triage("fever", "en")["urgency"] == "medium"
    assert len(sent) == 1


def test_an_invalid_reply_gets_one_repair_request_that_quotes_the_reply_back(chat):
    script, sent = chat
    script += [reply(urgency="banana"), reply(urgency="high")]
    assert model_client.run_local_gemma_triage("fever", "en")["urgency"] == "high"
    assert len(sent) == 2
    roles = [m["role"] for m in sent[1]["messages"]]
    assert roles == ["system", "user", "assistant", "user"]
    assert "urgency" in sent[1]["messages"][-1]["content"]


def test_a_reply_that_is_not_json_is_repaired_too(chat):
    script, sent = chat
    script += ["I think it is probably a cold.", reply()]
    assert model_client.run_local_gemma_triage("fever", "en") is not None and len(sent) == 2


def test_invalid_twice_means_no_model_result_and_never_a_third_request(chat):
    script, sent = chat
    script += [reply(urgency="nope"), reply(reasons=[])]
    assert model_client.run_local_gemma_triage("fever", "en") is None
    assert len(sent) == 2


def test_no_repair_is_attempted_when_the_time_is_nearly_up(chat, monkeypatch):
    script, sent = chat
    script.append(reply(urgency="nope"))
    assert model_client.run_local_gemma_triage("fever", "en", timeout=model_client.MIN_REPAIR_SECONDS - 1) is None
    assert len(sent) == 1


def test_the_repair_gets_only_the_time_that_is_left(chat):
    script, sent = chat
    script += [reply(urgency="nope"), reply()]
    model_client.run_local_gemma_triage("fever", "en", timeout=60)
    assert sent[1]["timeout"] <= sent[0]["timeout"]


def test_a_failing_model_gives_none(monkeypatch):
    monkeypatch.setattr(model_client, "ENABLE_LOCAL_TRIAGE", True)

    def broken(messages, timeout):
        raise ConnectionError("model offline")

    monkeypatch.setattr(model_client, "_chat", broken)
    assert model_client.run_local_gemma_triage("fever", "en") is None


def test_the_model_is_not_called_when_local_triage_is_off(monkeypatch):
    monkeypatch.setattr(model_client, "ENABLE_LOCAL_TRIAGE", False)
    monkeypatch.setattr(model_client, "_chat", lambda *a, **k: pytest.fail("model called"))
    assert model_client.run_local_gemma_triage("fever", "en") is None


def test_an_echoed_reply_is_capped(chat):
    script, sent = chat
    script += ["x" * 50_000, reply()]
    model_client.run_local_gemma_triage("fever", "en")
    echoed = sent[1]["messages"][2]["content"]
    assert len(echoed) == model_client.MAX_ECHOED_CHARS


def test_reports_are_added_to_the_prompt_only_when_given(chat):
    script, sent = chat
    script += [reply(), reply()]
    model_client.run_local_gemma_triage("fever", "en")
    model_client.run_local_gemma_triage("fever", "en", documents="- [report:a1:p1] Potassium 7.1 mmol/L")
    assert "Potassium" not in sent[0]["messages"][1]["content"]
    assert "- [report:a1:p1] Potassium 7.1 mmol/L" in sent[1]["messages"][1]["content"]


# ── what the rules do with it (INV-2, INV-3) ─────────────────────────────────────


def test_an_unrepairable_model_means_the_rules_classifier_decides(chat):
    script, sent = chat
    script += ["garbage", "more garbage"]
    outcome = pipeline.assess_symptoms("fever for three days and a mild cough", "en")
    assert len(sent) == 2 and outcome.model_attempted and not outcome.model_responded
    assert outcome.triage_source != "local_gemma" and outcome.urgency_level in {"low", "medium", "high"}


def test_a_reply_cannot_lower_a_guardrail(chat):
    script, sent = chat
    script += [reply(urgency="low")]
    outcome = pipeline.assess_symptoms("crushing chest pain with sweating", "en")
    assert outcome.urgency_level == "high" and sent == []  # the guardrail decided; the model was not even asked


def test_a_reply_cannot_lower_critical_vital_signs(chat):
    script, _ = chat
    script += [reply(urgency="low", confidence=0.99)]
    outcome = pipeline.assess_symptoms("feeling weak since morning", "en", spo2=78)
    assert outcome.urgency_level == "high"


# ── INV-4: the repair exchange leaks nothing into the logs ───────────────────────


def test_the_repair_path_logs_no_patient_text_and_the_repair_asks_for_none(chat, caplog):
    script, sent = chat
    sentinel = "ZX-SENTINEL-7391"
    script += [f"not json {sentinel}", f"still not json {sentinel}"]
    with caplog.at_level(logging.DEBUG):
        model_client.run_local_gemma_triage(f"fever and {sentinel}", "en")
    assert sentinel not in caplog.text
    assert sentinel not in sent[1]["messages"][-1]["content"]  # the instruction itself carries none (the echo does)
