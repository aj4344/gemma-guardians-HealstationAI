"""PRIV-05: the patient hears a notice and agrees before the full assessment; an emergency does not wait for it."""

import pytest

from healstation.consent.notice import NOTICE_VERSION, notice
from tests.helpers import new_case, record_consent

MILD = "mild itching on the arm since two days"
EMERGENCY = "chest pain and sweating, severe breathlessness"


def _assess(client, case_id, text=MILD, **extra):
    return client.post(f"/api/v2/cases/{case_id}/assess", json={"symptoms_confirmed": text, **extra})


# ── the notice ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize("language", ["en", "hi", "mr"])
def test_the_notice_exists_in_every_language_with_the_retention_period_filled_in(client, runtime, language):
    body = client.get(f"/api/v2/consent/notice?language={language}").json()
    assert body["version"] == NOTICE_VERSION and body["language"] == language
    assert body["title"] and body["agreement"] and len(body["points"]) >= 5
    text = " ".join(point["text"] for point in body["points"])
    assert str(runtime.settings.case_retention_days) in text and "{days}" not in text


def test_the_notice_says_it_has_not_been_reviewed_yet(client):
    """The wording is a draft for counsel (D7); the API must not present it as approved."""
    assert client.get("/api/v2/consent/notice").json()["reviewed"] is False


def test_the_notice_follows_the_language_header_and_falls_back_to_english(client):
    assert client.get("/api/v2/consent/notice", headers={"X-HealStation-Language": "hi"}).json()["language"] == "hi"
    assert notice("fr", 7)["language"] == "en"
    assert client.get("/api/v2/consent/notice?language=fr").status_code == 422


def test_every_language_has_the_same_points():
    sizes = {len(notice(lang, 7)["points"]) for lang in ("en", "hi", "mr")}
    assert len(sizes) == 1


# ── recording consent ────────────────────────────────────────────────────────


def test_consent_is_recorded_with_who_when_which_notice_and_how(client, runtime):
    case_id = new_case(client, consent=False)
    assert client.get(f"/api/v2/cases/{case_id}/consent").json()["status"] == "missing"
    reply = record_consent(client, case_id, "signed")
    assert reply.status_code == 201
    assert reply.json()["method"] == "signed" and reply.json()["notice_version"] == NOTICE_VERSION
    status = client.get(f"/api/v2/cases/{case_id}/consent").json()
    assert status["status"] == "recorded" and status["current_notice_version"] == NOTICE_VERSION
    view = runtime.consents.list(case_id)[0]
    assert view.recorded_by == "local" and view.language == "en" and view.at is not None


def test_a_client_cannot_record_the_emergency_exception_itself(client):
    case_id = new_case(client, consent=False)
    reply = client.post(
        f"/api/v2/cases/{case_id}/consent", json={"method": "emergency_exception", "notice_version": NOTICE_VERSION}
    )
    assert reply.status_code == 422
    assert client.get(f"/api/v2/cases/{case_id}/consent").json()["status"] == "missing"


def test_consent_to_an_old_notice_is_refused(client):
    case_id = new_case(client, consent=False)
    reply = client.post(f"/api/v2/cases/{case_id}/consent", json={"method": "verbal_recorded", "notice_version": "old"})
    assert reply.status_code == 409 and reply.json()["error"]["code"] == "NOTICE_OUTDATED"


def test_consent_for_an_unknown_case_is_not_found(client):
    assert record_consent(client, "0" * 32).status_code == 404


# ── the gate ─────────────────────────────────────────────────────────────────


def test_a_non_emergency_cannot_be_assessed_without_consent(client, runtime):
    case_id = new_case(client, consent=False)
    reply = _assess(client, case_id)
    body = reply.json()
    assert reply.status_code == 409 and body["error"]["code"] == "CONSENT_REQUIRED"
    assert body["job_id"] is None and body["assessment_id"] is None
    assert body["fast_path"]["urgency"] != "high"  # the worker still sees what the safety rules found
    assert client.get(f"/api/v2/cases/{case_id}/assessments").json()["assessments"] == []  # nothing was kept
    assert runtime.consents.status(case_id) == "missing"


def test_the_refusal_is_in_the_workers_language(client):
    case_id = new_case(client, consent=False)
    reply = client.post(
        f"/api/v2/cases/{case_id}/assess",
        json={"symptoms_confirmed": MILD, "language": "hi"},
        headers={"X-HealStation-Language": "hi"},
    )
    assert "सहमति" in reply.json()["error"]["message_localized"]


def test_assessment_goes_ahead_once_consent_is_recorded(client):
    case_id = new_case(client, consent=False)
    assert _assess(client, case_id).status_code == 409
    record_consent(client, case_id)
    reply = _assess(client, case_id)
    assert reply.status_code == 200 and reply.json()["consent"] == "recorded" and reply.json()["job_id"]


def test_the_retry_after_consent_really_runs_even_with_the_same_idempotency_key(client):
    case_id = new_case(client, consent=False)
    headers = {"Idempotency-Key": "consent-retry-0001"}
    first = client.post(f"/api/v2/cases/{case_id}/assess", json={"symptoms_confirmed": MILD}, headers=headers)
    assert first.status_code == 409
    record_consent(client, case_id)
    second = client.post(f"/api/v2/cases/{case_id}/assess", json={"symptoms_confirmed": MILD}, headers=headers)
    assert second.status_code == 200 and second.json()["job_id"]


def test_an_emergency_is_not_held_up_by_missing_consent_and_says_so(client, runtime):
    """INV-1: the safety rules answer first. The patient's vital interest stands in for consent (recorded)."""
    case_id = new_case(client, consent=False)
    reply = _assess(client, case_id, EMERGENCY)
    body = reply.json()
    assert reply.status_code == 200 and body["fast_path"]["urgency"] == "high"
    assert body["consent"] == "emergency_exception" and body["job_id"]
    assert runtime.consents.status(case_id) == "emergency_exception"
    assert client.get(f"/api/v2/cases/{case_id}/consent").json()["status"] == "emergency_exception"


def test_the_emergency_exception_is_recorded_once_per_case(client, runtime):
    case_id = new_case(client, consent=False)
    _assess(client, case_id, EMERGENCY)
    _assess(client, case_id, EMERGENCY + " and fainting")
    assert [c.method for c in runtime.consents.list(case_id)] == ["emergency_exception"]


def test_the_exception_does_not_cover_a_later_non_emergency(client):
    case_id = new_case(client, consent=False)
    assert _assess(client, case_id, EMERGENCY).status_code == 200
    assert _assess(client, case_id, MILD).status_code == 409


def test_a_critical_vital_sign_counts_as_an_emergency_too(client, runtime):
    case_id = new_case(client, consent=False)
    reply = _assess(client, case_id, MILD, vitals={"spo2": 80})
    assert reply.status_code == 200 and reply.json()["consent"] == "emergency_exception"


def test_consent_is_erased_with_the_case(client, runtime):
    case_id = new_case(client)
    assert runtime.consents.list(case_id)
    assert client.delete(f"/api/v2/cases/{case_id}").status_code == 204
    assert runtime.consents.list(case_id) == []


def test_the_notice_text_and_consent_leave_no_symptom_text_in_the_consent_table(client, runtime):
    from sqlalchemy import text

    case_id = new_case(client, consent=False)
    _assess(client, case_id, "zebra-striped rash on my left elbow")
    with runtime.db.session() as session:
        rows = session.execute(text("SELECT * FROM consents")).fetchall()
    assert "zebra" not in repr(rows)
