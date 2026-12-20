"""QA-04: "report a problem with this assessment" keeps a scrubbed, sealed snapshot for a medical officer.

The things that must hold: nothing that names a person is kept (no case or assessment id, pseudonym, exact age, area,
ABHA number, phone number or attachment id); the snapshot is encrypted at rest and outlives the case; only a medical
officer reads it (an admin does not, IAM-03); and the audit log and server logs never carry its content (INV-4).
"""

import logging
from datetime import timedelta

import pytest
from sqlalchemy import select

from healstation.api.v2 import reports
from healstation.jobs import assessment
from healstation.quality import deidentify, snapshot
from healstation.store.models import ProblemReport
from tests.helpers import new_case, record_consent

SENTINEL = "zebra-striped rash on my left elbow"
ABHA = "12-3456-7890-1234"
PHONE = "98765 43210"
AREA = "Kalwa ward"

# ── the scrubber ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "gone"),
    [
        (f"call me on {PHONE} please", PHONE),
        (f"ABHA {ABHA}", ABHA),
        ("Aadhaar 1234 5678 9012", "1234 5678 9012"),
        ("फोन ९८७६५४३२१०", "९८७६५४३२१०"),
        ("mail rama@example.org now", "rama@example.org"),
        ("see https://example.org/x?y=1 now", "https://example.org"),
        ("born 12/03/1984 in the village", "12/03/1984"),
        ("pasted 12-3-84", "12-3-84"),
    ],
)
def test_direct_identifiers_are_removed(text, gone):
    cleaned = deidentify.scrub(text)
    assert gone not in cleaned and deidentify.REMOVED in cleaned


def test_clinical_numbers_are_kept():
    text = "BP 140/90, pulse 110, SpO2 82%, temperature 101.4, weight 62 kg, 3 days, 2 episodes"
    assert deidentify.scrub(text) == text


def test_the_identifiers_this_case_holds_are_removed_whatever_the_case():
    cleaned = deidentify.scrub("lives in KALWA WARD, case HS-4F2A", known=[AREA, "hs-4f2a", None, "", "ab"])
    assert "KALWA" not in cleaned.upper() and "HS-4F2A" not in cleaned.upper()
    assert deidentify.scrub("a b c", known=["ab"]) == "a b c"  # a two-letter "identifier" would shred ordinary words


def test_text_is_cut_to_its_limit():
    assert len(deidentify.scrub("x" * 5000, limit=100)) == 100


# ── what the snapshot keeps ──────────────────────────────────────────────────────

ASSESSMENT = {
    "assessment_id": "a" * 32,
    "urgency": "high",
    "vitals": {"spo2": 82, "heart_rate": 120},
    "fast_path": {"urgency": "high", "rules_fired": ["critical_labs"], "reasons": []},
    "result": {
        "urgency": "high",
        "fast_path_urgency": "high",
        "triage_source": "emergency_fallback",
        "model_status": "unavailable",
        "model_state": "offline",
        "confidence": 0.8,
        "specialist": "emergency medicine",
        "reasons": [
            {"text": f"Potassium 7.1 (report p.1) for patient {ABHA}", "sources": ["report:" + "b" * 32 + ":p1"]},
            {"text": "x", "sources": ["image:" + "c" * 32, "dicom:series-9", "typed"]},
        ],
        "actions": [f"Call {PHONE}"],
        "conflicts": [{"kind": "text_vs_vitals", "between": ["symptoms", "vitals"], "used_urgency": "high"}],
        "doctor_response": f"{SENTINEL}, {AREA}",
        "audio_url": "/api/audio/secret.wav",
        "versions": {"app": "1.0"},
        "secret_extra_field": "must not be copied",
    },
}
CASE = {"age": 34, "sex": "female", "language": "hi", "pseudonym": "HS-4F2A", "area": AREA, "abha_number": ABHA}


def _snapshot(**changes):
    args = dict(
        category="urgency_too_low", note="looks wrong", symptoms=f"{SENTINEL} {PHONE}", case=CASE, assessment=ASSESSMENT
    )
    return snapshot.build(**{**args, **changes})


def test_the_snapshot_holds_what_was_asked_and_answered():
    built = _snapshot()
    assert SENTINEL in built["inputs"]["symptoms"]
    assert built["inputs"]["vitals"] == {"spo2": 82, "heart_rate": 120}
    assert built["inputs"]["language"] == "hi" and built["outputs"]["urgency"] == "high"
    assert built["outputs"]["fast_path"]["rules_fired"] == ["critical_labs"]
    assert built["versions"] == {"app": "1.0"} and built["category"] == "urgency_too_low"


def test_the_snapshot_holds_nothing_that_names_a_person():
    blob = str(_snapshot())
    for leaked in (
        PHONE,
        ABHA,
        AREA,
        "HS-4F2A",
        "a" * 32,
        "b" * 32,
        "c" * 32,
        "series-9",
        "secret.wav",
        "must not be copied",
    ):
        assert leaked not in blob, leaked
    assert built_age(_snapshot()) == "15-44"  # a band, never the exact age


def built_age(built):
    return built["inputs"]["age_band"]


def test_sources_are_reduced_so_they_cannot_be_followed_to_a_stored_file():
    sources = [r["sources"] for r in _snapshot()["outputs"]["reasons"]]
    assert sources == [["report:p1"], ["image", "scan", "typed"]]
    assert snapshot.generic_source("report:" + "b" * 32 + ":p12") == "report:p12"
    assert snapshot.generic_source("vitals") == "vitals"


def test_only_whitelisted_fields_are_copied():
    assert "secret_extra_field" not in str(_snapshot()) and "audio_url" not in str(_snapshot())


# ── the endpoints (single device) ────────────────────────────────────────────────


@pytest.fixture
def assessed(client, runtime, monkeypatch):
    """A case with an assessment that has finished, and the text that was sent."""
    monkeypatch.setattr(assessment, "_model_state", lambda: "offline")
    created = client.post(
        "/api/v2/cases", json={"language": "en", "age": 34, "sex": "female", "area": AREA, "abha_number": ABHA}
    ).json()
    case = created["case_id"]
    record_consent(client, case)
    symptoms = f"{SENTINEL}, mild fever, my number is {PHONE}"
    body = client.post(f"/api/v2/cases/{case}/assess", json={"symptoms_confirmed": symptoms}).json()
    runtime.queue.wait(body["job_id"], timeout=30)
    return {
        "case": case,
        "assessment": body["assessment_id"],
        "symptoms": symptoms,
        "pseudonym": created.get("pseudonym"),
    }


def _url(a, tail=""):
    return f"/api/v2/cases/{a['case']}/assessments/{a['assessment']}/problem-report{tail}"


def test_the_preview_shows_what_would_be_kept_and_stores_nothing(client, runtime, assessed):
    reply = client.post(_url(assessed, "/preview"), json={"symptoms": assessed["symptoms"], "note": f"call {PHONE}"})
    assert reply.status_code == 200
    built = reply.json()["snapshot"]
    assert SENTINEL in built["inputs"]["symptoms"] and PHONE not in str(built)
    assert reply.json()["kept_days"] == runtime.settings.problem_report_retention_days
    assert runtime.problem_reports.count() == 0


def test_a_report_is_saved_scrubbed_and_listed(client, runtime, assessed):
    reply = client.post(
        _url(assessed), json={"category": "urgency_too_low", "symptoms": assessed["symptoms"], "note": "too calm"}
    )
    assert reply.status_code == 201 and reply.json()["kept_days"] == runtime.settings.problem_report_retention_days
    listing = client.get("/api/v2/quality/problem-reports").json()
    assert listing["count"] == 1
    report = listing["reports"][0]
    assert report["report_id"] == reply.json()["report_id"] and report["category"] == "urgency_too_low"
    blob = str(report)
    for leaked in (PHONE, ABHA, AREA, assessed["case"], assessed["assessment"]):
        assert leaked not in blob, leaked
    assert SENTINEL in report["snapshot"]["inputs"]["symptoms"]
    assert report["snapshot"]["outputs"]["urgency"] in {"medium", "high"}
    assert report["snapshot"]["versions"]["rules"]["red_flags"]  # QA-06: it names the rules that produced it


def test_the_worker_can_edit_the_text_but_the_outputs_come_from_the_server(client, runtime, assessed):
    client.post(_url(assessed), json={"category": "other", "symptoms": "edited by the worker"})
    snap = client.get("/api/v2/quality/problem-reports").json()["reports"][0]["snapshot"]
    assert snap["inputs"]["symptoms"] == "edited by the worker"
    stored = runtime.assessments.list(assessed["case"])[0]["result"]
    assert snap["outputs"]["urgency"] == stored["urgency"]  # the client cannot supply or change an output


def test_the_snapshot_is_encrypted_at_rest(client, runtime, assessed):
    client.post(_url(assessed), json={"category": "other", "symptoms": assessed["symptoms"]})
    with runtime.cases.db.session() as session:
        row = session.scalars(select(ProblemReport)).one()
        raw = bytes(row.snapshot_enc)
    assert SENTINEL.encode() not in raw and b"mild fever" not in raw
    assert not hasattr(row, "case_id") and not hasattr(row, "assessment_id")
    for path in runtime.settings.data_dir.rglob("*"):
        if path.is_file() and path.stat().st_size < 50_000_000:
            assert SENTINEL.encode() not in path.read_bytes(), path


def test_a_report_outlives_its_case_and_is_not_linked_to_it(client, runtime, assessed):
    client.post(_url(assessed), json={"category": "other", "symptoms": assessed["symptoms"]})
    assert client.delete(f"/api/v2/cases/{assessed['case']}").status_code == 204  # crypto-shred the case
    reports_after = client.get("/api/v2/quality/problem-reports").json()["reports"]
    assert len(reports_after) == 1 and SENTINEL in reports_after[0]["snapshot"]["inputs"]["symptoms"]


def test_reports_expire_and_can_be_deleted(client, runtime, assessed):
    first = client.post(_url(assessed), json={"category": "other", "symptoms": "a"}).json()["report_id"]
    second = client.post(_url(assessed), json={"category": "other", "symptoms": "b"}).json()["report_id"]
    assert client.delete(f"/api/v2/quality/problem-reports/{first}").status_code == 204
    assert client.delete(f"/api/v2/quality/problem-reports/{first}").status_code == 404
    store = runtime.problem_reports
    days = runtime.settings.problem_report_retention_days
    assert store.prune(days) == 0
    real_today = store.today()
    store.today = lambda: real_today + timedelta(days=days + 1)  # time passes
    assert store.prune(days) == 1 and store.count() == 0 and second  # the sweeper does exactly this


def test_the_sweeper_prunes_reports(client, runtime, assessed):
    client.post(_url(assessed), json={"category": "other", "symptoms": "a"})
    store = runtime.problem_reports
    real_today = store.today()
    store.today = lambda: real_today + timedelta(days=runtime.settings.problem_report_retention_days + 1)
    assert runtime.sweeper.sweep()["reports_pruned"] == 1


def test_the_export_is_a_download(client, runtime, assessed):
    client.post(_url(assessed), json={"category": "other", "symptoms": assessed["symptoms"]})
    reply = client.get("/api/v2/quality/problem-reports/export")
    assert reply.status_code == 200 and "attachment" in reply.headers["content-disposition"]
    body = reply.json()
    assert len(body["reports"]) == 1 and "exported_on" in body and PHONE not in reply.text


@pytest.mark.parametrize(
    "body",
    [
        {"category": "nonsense", "symptoms": "x"},
        {"symptoms": "x"},
        {"category": "other", "symptoms": "x" * (snapshot.SYMPTOMS_LIMIT + 1)},
        {"category": "other", "symptoms": "x", "note": "n" * (snapshot.NOTE_LIMIT + 1)},
    ],
)
def test_bad_requests_are_refused(client, assessed, body):
    assert client.post(_url(assessed), json=body).status_code == 422


def test_an_unknown_assessment_or_one_from_another_case_is_not_found(client, runtime, assessed):
    body = {"category": "other", "symptoms": "x"}
    assert (
        client.post(f"/api/v2/cases/{assessed['case']}/assessments/{'f' * 32}/problem-report", json=body).status_code
        == 404
    )
    other = new_case(client)
    foreign = f"/api/v2/cases/{other}/assessments/{assessed['assessment']}/problem-report"
    assert client.post(foreign, json=body).status_code == 404
    assert runtime.problem_reports.count() == 0


# ── who may do what (Mode B) ─────────────────────────────────────────────────────


def _hub_world(hub, signin):
    worker, other, officer, admin = (
        signin("worker1"),
        signin("worker2"),
        signin("officer1", "medical_officer"),
        signin("boss", "admin", None),
    )
    case = worker.post("/api/v2/cases", json={"language": "en", "age": 40}).json()["case_id"]
    record_consent(worker, case)
    body = worker.post(f"/api/v2/cases/{case}/assess", json={"symptoms_confirmed": f"{SENTINEL} mild"}).json()
    hub.queue.wait(body["job_id"], timeout=30)
    return worker, other, officer, admin, case, body["assessment_id"]


def test_only_the_owner_files_a_report_and_only_a_medical_officer_reads_them(hub, signin, monkeypatch):
    monkeypatch.setattr(assessment, "_model_state", lambda: "offline")
    worker, other, officer, admin, case, aid = _hub_world(hub, signin)
    url = f"/api/v2/cases/{case}/assessments/{aid}/problem-report"
    body = {"category": "other", "symptoms": SENTINEL}
    assert other.post(url, json=body).status_code == 404  # not their case
    assert admin.post(url, json=body).status_code == 403  # an admin opens no patient record
    saved = worker.post(url, json=body)
    assert saved.status_code == 201
    for path in ("/api/v2/quality/problem-reports", "/api/v2/quality/problem-reports/export"):
        assert worker.get(path).status_code == 403  # the person who filed it does not read the pile
        assert admin.get(path).status_code == 403  # admins never read symptom text (IAM-03)
        assert officer.get(path).status_code == 200
    report_id = saved.json()["report_id"]
    assert worker.delete(f"/api/v2/quality/problem-reports/{report_id}").status_code == 403
    assert admin.delete(f"/api/v2/quality/problem-reports/{report_id}").status_code == 403
    assert officer.delete(f"/api/v2/quality/problem-reports/{report_id}").status_code == 204


def test_the_audit_log_records_the_actions_and_never_the_content(hub, signin, monkeypatch):
    monkeypatch.setattr(assessment, "_model_state", lambda: "offline")
    worker, _, officer, _, case, aid = _hub_world(hub, signin)
    saved = worker.post(
        f"/api/v2/cases/{case}/assessments/{aid}/problem-report",
        json={"category": "urgency_too_low", "symptoms": SENTINEL, "note": "note text"},
    ).json()
    officer.get("/api/v2/quality/problem-reports")
    officer.get("/api/v2/quality/problem-reports/export")
    officer.delete(f"/api/v2/quality/problem-reports/{saved['report_id']}")
    entries = hub.audit.entries(limit=200)
    actions = {e["action"] for e in entries}
    assert {"problem_report.create", "problem_report.view", "problem_report.export", "problem_report.delete"} <= actions
    by_action = {e["action"]: e for e in entries}
    assert (
        by_action["problem_report.create"]["object_ref"] == f"problem_report:{saved['report_id']}"
    )  # names the report
    assert by_action["problem_report.delete"]["object_ref"] == f"problem_report:{saved['report_id']}"
    text = str(entries)
    for secret in (SENTINEL, "note text", "urgency_too_low"):
        assert secret not in text


def test_server_logs_never_carry_the_report_text(client, assessed, caplog):
    caplog.set_level(logging.DEBUG)
    client.post(_url(assessed, "/preview"), json={"symptoms": assessed["symptoms"], "note": "private note"})
    client.post(_url(assessed), json={"category": "other", "symptoms": assessed["symptoms"], "note": "private note"})
    client.get("/api/v2/quality/problem-reports")
    logged = "\n".join(
        f"{r.getMessage()} {r.exc_text}" for r in caplog.records if not r.name.startswith(("httpx", "httpcore"))
    )
    assert logged and SENTINEL not in logged and "private note" not in logged and PHONE not in logged


def test_the_router_is_the_one_the_policy_lists():
    assert {route.path for route in reports.router.routes} == {
        "/api/v2/cases/{case_id}/assessments/{assessment_id}/problem-report/preview",
        "/api/v2/cases/{case_id}/assessments/{assessment_id}/problem-report",
        "/api/v2/quality/problem-reports",
        "/api/v2/quality/problem-reports/export",
        "/api/v2/quality/problem-reports/{report_id}",
    }
