"""RES-07: with the model offline or missing, an assessment is finished by the rules at once and says so."""

import time

import pytest

from healstation.jobs import assessment
from healstation.triage import model_client, model_health
from tests.helpers import new_case


@pytest.fixture(autouse=True)
def _fresh_health():
    model_health.reset()
    yield
    model_health.reset()


@pytest.fixture
def never_called(monkeypatch):
    def fail(*args, **kwargs):
        pytest.fail("the model must not be called when it is known to be unavailable")

    monkeypatch.setattr(model_client, "run_local_gemma_triage", fail)


def _assess(client, runtime, text="fever for three days and a mild cough"):
    body = client.post(f"/api/v2/cases/{new_case(client)}/assess", json={"symptoms_confirmed": text}).json()
    return runtime.queue.result(runtime.queue.wait(body["job_id"], timeout=30))


@pytest.mark.parametrize(("state", "status"), [("offline", "unavailable"), ("model_missing", "unavailable")])
def test_an_unavailable_model_is_not_waited_for(client, runtime, monkeypatch, never_called, state, status):
    monkeypatch.setattr(assessment, "_model_state", lambda: state)
    started = time.monotonic()
    result = _assess(client, runtime)
    assert time.monotonic() - started < 2
    assert result["model_status"] == status and result["model_state"] == state
    assert result["triage_source"] != "local_gemma" and result["urgency"] in {"low", "medium", "high"}
    assert result["versions"]["model"]["digest"] is None


def test_the_rules_still_escalate_with_the_model_offline(client, runtime, monkeypatch, never_called):
    monkeypatch.setattr(assessment, "_model_state", lambda: "offline")
    result = _assess(client, runtime, "crushing chest pain with sweating")
    assert result["urgency"] == "high" and result["model_status"] == "unavailable"


def test_disabled_local_triage_is_reported_as_disabled_not_offline(client, runtime, monkeypatch, never_called):
    monkeypatch.setattr(assessment, "_model_state", lambda: "disabled")
    assert _assess(client, runtime)["model_status"] == "disabled"


def test_a_ready_model_is_used_and_its_digest_is_stamped_as_reported(client, runtime, monkeypatch):
    monkeypatch.setattr(assessment, "_model_state", lambda: "ready")
    monkeypatch.setattr(
        model_health, "_cached", (time.monotonic(), {"state": "ready", "model": "m", "digest": "sha256:ab"})
    )
    monkeypatch.setattr(
        model_client,
        "run_local_gemma_triage",
        lambda *a, **k: {
            "urgency": "medium",
            "reasons": ["r"],
            "actions": ["a"],
            "specialist": "general",
            "confidence": 0.9,
            "doctor_response": "ok",
        },
    )
    result = _assess(client, runtime)
    assert result["model_status"] == "used" and result["model_state"] == "ready"
    assert result["versions"]["model"]["digest"] == "sha256:ab"


def test_the_probe_is_one_cheap_listing_with_a_short_timeout(monkeypatch):
    calls = []

    def get(url, timeout):
        calls.append((url, timeout))
        raise model_health.requests.ConnectionError("down")

    monkeypatch.setattr(model_health.requests, "get", get)
    monkeypatch.setattr(model_client.requests, "post", lambda *a, **k: pytest.fail("no completion for a probe"))
    assert assessment.current_model_state() == "offline"
    assert assessment.current_model_state() == "offline"  # cached: still one request
    assert len(calls) == 1 and calls[0][0].endswith("/api/tags") and calls[0][1] <= 1.5


def test_a_probe_that_raises_counts_as_offline(monkeypatch):
    monkeypatch.setattr(model_health, "check", lambda **k: (_ for _ in ()).throw(RuntimeError("boom")))
    assert assessment.current_model_state() == "offline"


def test_the_digest_comes_from_ollama_and_is_none_when_it_does_not_say(monkeypatch):
    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"models": [{"name": model_health.LOCAL_GEMMA_MODEL, "digest": "sha256:cd"}]}

    monkeypatch.setattr(model_health.requests, "get", lambda url, timeout: Response())
    assert model_health.check(force=True)["digest"] == "sha256:cd"
    Response.json = lambda self: {"models": [{"name": model_health.LOCAL_GEMMA_MODEL}]}
    assert model_health.check(force=True)["digest"] is None


# ── what the worker reads when the rules decide (Hindi and Marathi) ──────────────


@pytest.mark.parametrize("language", ["hi", "mr"])
@pytest.mark.parametrize("text", ["mild headache for two days", "bahut dard hai pet mein"])
def test_a_rules_only_result_is_in_the_workers_language(client, runtime, monkeypatch, never_called, language, text):
    import re

    monkeypatch.setattr(assessment, "_model_state", lambda: "offline")
    case_id = new_case(client)
    body = client.post(
        f"/api/v2/cases/{case_id}/assess", json={"symptoms_confirmed": text, "language": language}
    ).json()
    result = runtime.queue.result(runtime.queue.wait(body["job_id"], timeout=30))
    assert result["triage_source"] == "emergency_fallback"
    shown = [result["doctor_response"], *result["actions"], *(r["text"] for r in result["reasons"])]
    for line in shown:
        words = re.findall(r"[A-Za-z]{3,}", line)
        assert set(words) <= {"AI"} or all(w.isupper() for w in words), f"English left in: {line!r}"
    assert "108" in result["doctor_response"]


@pytest.mark.parametrize("urgency", ["low", "medium", "high"])
@pytest.mark.parametrize("language", ["hi", "mr"])
def test_every_localized_rules_text_tells_the_worker_the_ai_assessment_is_missing_and_when_to_call_108(
    language, urgency
):
    from healstation.triage.localization import rules_only_content

    content = rules_only_content(language, urgency)
    assert "AI" in content["doctor_response"] and "108" in content["doctor_response"]
    assert len(content["actions"]) == 3 and content["reasons"]
    # INV-3: nothing here may read as an all-clear
    assert "सामान्य है" not in content["doctor_response"] and "काळजी करू नका" not in content["doctor_response"]


def test_english_and_unknown_languages_keep_the_classifiers_own_text():
    from healstation.triage.localization import rules_only_content

    assert rules_only_content("en", "medium") is None and rules_only_content("fr", "medium") is None
    assert rules_only_content("hi", "unknown") is None


# ── PRD D8: a doubtful but more urgent model result is kept ─────────────────────────────────────────


def _model_says(monkeypatch, urgency, confidence):
    from healstation.triage import model_client

    monkeypatch.setattr(
        model_client,
        "run_local_gemma_triage",
        lambda *args, **kwargs: {
            "urgency": urgency,
            "reasons": ["The model is worried about this"],
            "actions": ["Go to the hospital today"],
            "specialist": "general",
            "confidence": confidence,
            "doctor_response": "The model's own explanation.",
        },
    )


@pytest.mark.parametrize("language", ["en", "hi", "mr"])
def test_a_low_confidence_high_from_the_model_is_not_silenced_by_the_rules(monkeypatch, language):
    from healstation.triage import pipeline

    _model_says(monkeypatch, "high", 0.2)
    outcome = pipeline.assess_symptoms("mild cold and a runny nose for two days", language)
    assert outcome.triage_source == "local_gemma_low_confidence"
    assert outcome.triage_data["urgency"] == "high"
    first = outcome.triage_data["reasons"][0]
    assert first != "The model is worried about this"  # the note about the doubt comes first, in the worker's language
    if language != "en":
        assert not first.isascii()


def test_a_confident_model_is_unchanged_and_a_calm_doubtful_one_does_not_raise(monkeypatch):
    from healstation.triage import pipeline

    _model_says(monkeypatch, "high", 0.9)
    assert pipeline.assess_symptoms("mild cold and a runny nose", "en").triage_source == "local_gemma"
    _model_says(monkeypatch, "low", 0.2)
    outcome = pipeline.assess_symptoms("mild cold and a runny nose", "en")
    assert outcome.triage_source != "local_gemma_low_confidence"


def test_the_job_keeps_the_doubtful_high_reports_the_model_as_used_and_cites_it(client, runtime, monkeypatch):
    _model_says(monkeypatch, "high", 0.2)
    result = _assess(client, runtime)  # the state is "ready" (conftest), so the model is asked
    assert result["urgency"] == "high"
    assert result["model_status"] == "used"
    assert any(r["sources"] == ["model"] for r in result["reasons"])
