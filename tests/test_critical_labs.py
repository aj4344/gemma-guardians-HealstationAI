"""PDF-04 (with PDF-06): a critical value in a report is a safety finding, evaluated before any model runs."""

from datetime import date, timedelta

import pytest

from healstation.labs import critical
from healstation.labs.catalogue import BY_KEY
from healstation.labs.critical import find_critical
from healstation.triage import fast_path, model_client
from tests.helpers import new_case, text_pdf, upload

TODAY = date(2026, 3, 20)


def result(key, canonical, **extra):
    return {
        "key": key,
        "value": canonical,
        "value_text": f"{canonical:g}",
        "unit": BY_KEY[key].unit,
        "canonical_value": canonical,
        "canonical_unit": BY_KEY[key].unit,
        "page": 1,
        "qualifier": None,
        **extra,
    }


def report(*results, on="2026-03-18"):
    return {"report_date": on, "results": list(results)}


# ── the table ────────────────────────────────────────────────────────────────────


def test_the_table_is_marked_as_a_draft_and_versioned():
    version = critical.table_version()
    assert version == {"version": "critical-labs-draft-1", "status": "draft_unreviewed"}
    assert critical.table()["reviewed_by"] is None


def test_every_row_names_a_known_test_in_its_canonical_unit():
    for key, rule in critical.table()["tests"].items():
        assert key in BY_KEY, key
        if not rule.get("above_report_limit"):
            assert rule["unit"] == BY_KEY[key].unit, key
            assert rule.get("low") is not None or rule.get("high") is not None


@pytest.mark.parametrize(
    "key, value, direction",
    [
        ("potassium", 6.5, "high"),
        ("potassium", 7.1, "high"),
        ("potassium", 2.5, "low"),
        ("potassium", 2.4, "low"),
        ("sodium", 119, "low"),
        ("sodium", 160, "high"),
        ("glucose", 40, "low"),
        ("glucose", 500, "high"),
        ("haemoglobin", 4.9, "low"),
        ("platelets", 20000, "low"),
        ("platelets", 15000, "low"),
        ("wbc", 60000, "high"),
        ("creatinine", 5.0, "high"),
        ("calcium", 13.2, "high"),
        ("bicarbonate", 8, "low"),
        ("lactate", 4.0, "high"),
        ("inr", 5.4, "high"),
    ],
)
def test_values_at_or_beyond_a_limit_are_critical(key, value, direction):
    [finding] = find_critical(report(result(key, value)), "att1", 30, TODAY)
    assert finding.direction == direction and finding.urgency == "high"


@pytest.mark.parametrize(
    "key, value",
    [
        ("potassium", 6.4),
        ("potassium", 2.6),
        ("sodium", 121),
        ("glucose", 41),
        ("glucose", 342),
        ("haemoglobin", 6.4),
        ("haemoglobin", 9.5),
        ("platelets", 85000),
        ("wbc", 18200),
        ("creatinine", 2.4),
        ("lactate", 3.9),
        ("hba1c", 14.0),
        ("urea", 300),
    ],
)
def test_values_inside_the_limits_or_without_a_rule_are_not_critical(key, value):
    assert find_critical(report(result(key, value)), "att1", 30, TODAY) == []


def test_a_value_that_could_not_be_converted_is_never_critical():
    odd = result("potassium", 7.1, canonical_value=None)
    assert find_critical(report(odd), "att1", 30, TODAY) == []


def test_qualifiers_only_conclude_in_the_direction_they_point():
    assert find_critical(report(result("glucose", 40, qualifier="<")), "a", 30, TODAY)  # below 40: critical low
    assert not find_critical(report(result("glucose", 40, qualifier=">")), "a", 30, TODAY)
    assert find_critical(report(result("potassium", 6.5, qualifier=">")), "a", 30, TODAY)
    assert not find_critical(report(result("potassium", 6.5, qualifier="<")), "a", 30, TODAY)


def test_troponin_is_judged_against_the_reports_own_limit():
    above = result("troponin", 0.52, ref_high=0.04, canonical_value=None)
    within = result("troponin", 0.03, ref_high=0.04, canonical_value=None)
    unknown = result("troponin", 0.52, ref_high=None, canonical_value=None)
    assert find_critical(report(above), "a", 30, TODAY)
    assert not find_critical(report(within), "a", 30, TODAY)
    assert not find_critical(report(unknown), "a", 30, TODAY)  # no limit to compare with: nothing concluded


# ── wording and sources ──────────────────────────────────────────────────────────


def test_the_reason_cites_the_value_report_and_page():
    [finding] = find_critical(report(result("potassium", 7.1, page=2)), "att9", 30, TODAY)
    assert finding.reason("en") == "Potassium 7.1 mmol/L (report p.2) — critical"
    assert "रिपोर्ट पृ.2" in finding.reason("hi") and "अहवाल पृ.2" in finding.reason("mr")
    assert finding.source == "report:att9:p2"


def test_unclear_scans_and_assumed_units_are_stated_in_the_reason():
    [finding] = find_critical(report(result("potassium", 7.1, unit_assumed=True, verify=True)), "a", 30, TODAY)
    assert "unit assumed" in finding.reason("en") and "scan unclear" in finding.reason("en")


# ── age of the report (PDF-06) ───────────────────────────────────────────────────


def test_an_old_critical_value_is_medium_and_says_it_is_old():
    [finding] = find_critical(report(result("potassium", 7.1), on="2025-09-01"), "a", 30, TODAY)
    assert finding.old_result and finding.urgency == "medium"
    assert "old report" in finding.reason("en") and "200 days" in finding.reason("en")


def test_a_report_without_a_date_is_treated_as_current():
    [finding] = find_critical(report(result("potassium", 7.1), on=None), "a", 30, TODAY)
    assert not finding.old_result and finding.urgency == "high"


def test_the_age_limit_is_inclusive_of_the_last_day():
    on = (TODAY - timedelta(days=30)).isoformat()
    assert find_critical(report(result("potassium", 7.1), on=on), "a", 30, TODAY)[0].urgency == "high"
    on = (TODAY - timedelta(days=31)).isoformat()
    assert find_critical(report(result("potassium", 7.1), on=on), "a", 30, TODAY)[0].urgency == "medium"


# ── the fast path ────────────────────────────────────────────────────────────────


def _finding(old=False):
    on = "2025-01-01" if old else "2026-03-18"
    return find_critical(report(result("potassium", 7.1), on=on), "att1", 30, TODAY)


def test_fast_path_raises_to_high_with_a_cited_reason_and_an_action_block():
    fast = fast_path.evaluate("mild cough", "en", None, lab_findings=_finding())
    assert fast["urgency"] == "high" and fast["rules_fired"] == ["critical_labs"]
    assert fast["reasons"] == [{"text": "Potassium 7.1 mmol/L (report p.1) — critical", "sources": ["report:att1:p1"]}]
    assert fast["emergency_action_block"]["type"] == "critical_labs"
    assert fast["emergency_action_block"]["call_ambulance"] is True
    assert "status" not in fast


def test_fast_path_with_only_an_old_report_is_medium_without_an_ambulance_block():
    fast = fast_path.evaluate("mild cough", "en", None, lab_findings=_finding(old=True))
    assert fast["urgency"] == "medium" and fast["rules_fired"] == ["old_critical_labs"]
    assert fast["emergency_action_block"] is None and "old report" in fast["reasons"][0]["text"]


def test_labs_add_to_symptom_rules_and_never_lower_them():
    fast = fast_path.evaluate("crushing chest pain", "en", None, lab_findings=_finding(old=True))
    assert fast["urgency"] == "high" and fast["rules_fired"] == ["red_flag_guardrail", "old_critical_labs"]
    sources = [item["sources"] for item in fast["reasons"]]
    assert ["typed"] in sources and ["report:att1:p1"] in sources


def test_symptom_reasons_cite_what_the_text_came_from():
    fast = fast_path.evaluate("crushing chest pain", "en", {"spo2": 80}, symptom_sources=["typed", "transcript"])
    assert fast["reasons"][0]["sources"] == ["typed", "transcript"]
    assert fast["reasons"][-1]["sources"] == ["vitals"]


# ── end to end ───────────────────────────────────────────────────────────────────

LAB_LINES = ["Reported on: 18/03/2026", "Potassium 7.1 mmol/L 3.5 - 5.1", "Sodium 140 mmol/L 135 - 145"]


@pytest.fixture
def today(monkeypatch):
    """Pin 'today' where dates are compared, so the fixtures do not age."""

    class FixedDate(date):
        @classmethod
        def today(cls):
            return cls(2026, 3, 20)

    from healstation.labs import summary

    monkeypatch.setattr(summary, "date", FixedDate)
    monkeypatch.setattr("healstation.labs.parser.date", FixedDate)
    return FixedDate


def _report_ready(client, runtime, lines):
    case_id = new_case(client)
    response = upload(client, case_id, text_pdf(lines), filename="lab.pdf", content_type="application/pdf")
    runtime.queue.wait(response.json()["job_id"], timeout=60)
    return case_id, response.json()["attachment_id"]


def test_a_critical_report_makes_a_mild_complaint_high_before_the_model_runs(client, runtime, monkeypatch, today):
    case_id, attachment_id = _report_ready(client, runtime, LAB_LINES)
    monkeypatch.setattr(model_client, "run_local_gemma_triage", lambda *a, **k: pytest.fail("model called first"))
    response = client.post(f"/api/v2/cases/{case_id}/assess", json={"symptoms_confirmed": "Mild cough for two days"})
    fast = response.json()["fast_path"]
    assert fast["urgency"] == "high" and fast["rules_fired"] == ["critical_labs"]
    assert fast["reasons"][0] == {
        "text": "Potassium 7.1 mmol/L (report p.1) — critical",
        "sources": [f"report:{attachment_id}:p1"],
    }
    assert response.json()["pending_reports"] == 0


def test_the_model_cannot_lower_a_critical_lab_result(client, runtime, monkeypatch, today):
    case_id, _ = _report_ready(client, runtime, LAB_LINES)
    monkeypatch.setattr(
        model_client,
        "run_local_gemma_triage",
        lambda *a, **k: {
            "urgency": "low",
            "reasons": ["Mild cough"],
            "actions": ["Rest"],
            "specialist": "general",
            "confidence": 0.99,
            "doctor_response": "All fine.",
        },
    )
    body = client.post(f"/api/v2/cases/{case_id}/assess", json={"symptoms_confirmed": "Mild cough"}).json()
    result = runtime.queue.result(runtime.queue.wait(body["job_id"]))
    assert result["urgency"] == "high" and result["fast_path_urgency"] == "high"
    texts = [item["text"] for item in result["reasons"]]
    assert texts[0].startswith("Potassium 7.1 mmol/L") and "Mild cough" in texts
    assert result["reasons"][-1]["sources"] == ["model"]
    assert result["versions"]["rules"]["critical_labs"] == {
        "version": "critical-labs-draft-1",
        "status": "draft_unreviewed",
    }


def test_an_old_report_only_reaches_medium(client, runtime, today):
    case_id, _ = _report_ready(client, runtime, ["Reported on: 10/09/2025", "Potassium 7.1 mmol/L 3.5 - 5.1"])
    fast = client.post(f"/api/v2/cases/{case_id}/assess", json={"symptoms_confirmed": "mild cough"}).json()["fast_path"]
    assert fast["urgency"] == "medium" and "old report" in fast["reasons"][0]["text"]


def test_a_normal_report_adds_nothing(client, runtime, today):
    case_id, _ = _report_ready(client, runtime, ["Reported on: 18/03/2026", "Potassium 4.1 mmol/L 3.5 - 5.1"])
    fast = client.post(f"/api/v2/cases/{case_id}/assess", json={"symptoms_confirmed": "mild cough"}).json()["fast_path"]
    assert fast["urgency"] is None and fast["status"] == "no_emergency_rule_triggered"


def test_a_report_deleted_before_assessing_no_longer_counts(client, runtime, today):
    case_id, attachment_id = _report_ready(client, runtime, LAB_LINES)
    client.delete(f"/api/v2/cases/{case_id}/attachments/{attachment_id}")
    fast = client.post(f"/api/v2/cases/{case_id}/assess", json={"symptoms_confirmed": "mild cough"}).json()["fast_path"]
    assert fast["urgency"] is None


def test_a_report_still_being_read_is_reported_and_picked_up_by_the_job(client, runtime, monkeypatch, today):
    """If a report finishes after the request but before the job runs, the job's own rule pass includes it."""
    case_id, _ = _report_ready(client, runtime, LAB_LINES)
    real = runtime.labs.critical_findings
    calls = []

    def late(case, *args, **kwargs):
        calls.append(case)
        return [] if len(calls) == 1 else real(case, *args, **kwargs)  # nothing at request time, the report at job time

    monkeypatch.setattr(runtime.labs, "critical_findings", late)
    body = client.post(f"/api/v2/cases/{case_id}/assess", json={"symptoms_confirmed": "mild cough"}).json()
    assert body["fast_path"]["urgency"] is None
    result = runtime.queue.result(runtime.queue.wait(body["job_id"]))
    assert result["urgency"] == "high" and result["reasons"][0]["text"].startswith("Potassium 7.1")


def test_the_labs_endpoint_marks_critical_results(client, runtime, today):
    case_id, attachment_id = _report_ready(client, runtime, LAB_LINES)
    body = client.get(f"/api/v2/cases/{case_id}/attachments/{attachment_id}/labs").json()
    flags = {r["key"]: r["critical"] for r in body["results"]}
    assert flags == {"potassium": True, "sodium": False}
    assert body["critical_labs"]["status"] == "draft_unreviewed"
    assert "⚠" in body["summary"]["text"]


def test_the_explanation_leads_with_the_alert_when_a_report_raised_the_result(client, runtime, monkeypatch, today):
    """A critical value makes the result HIGH; the text under it must not say the patient can wait."""
    case_id, _ = _report_ready(client, runtime, LAB_LINES)
    monkeypatch.setattr(model_client, "run_local_gemma_triage", lambda *a, **k: None)
    for language, marker in (
        ("en", "Emergency safety alert"),
        ("hi", "आपातकालीन सुरक्षा चेतावनी"),
        ("mr", "आपत्कालीन चेतावणी"),
    ):
        body = client.post(
            f"/api/v2/cases/{case_id}/assess", json={"symptoms_confirmed": "mild cough", "language": language}
        ).json()
        result = runtime.queue.result(runtime.queue.wait(body["job_id"], timeout=60))
        assert result["urgency"] == "high" and result["doctor_response"].startswith(marker)
        assert "108" in result["doctor_response"].split("\n\n")[0]


def test_no_alert_is_added_when_the_assessment_already_says_high(client, runtime, monkeypatch, today):
    case_id, _ = _report_ready(client, runtime, LAB_LINES)
    monkeypatch.setattr(model_client, "run_local_gemma_triage", lambda *a, **k: None)
    body = client.post(f"/api/v2/cases/{case_id}/assess", json={"symptoms_confirmed": "crushing chest pain"}).json()
    result = runtime.queue.result(runtime.queue.wait(body["job_id"], timeout=60))
    assert result["doctor_response"].count("Emergency safety alert") == 1
