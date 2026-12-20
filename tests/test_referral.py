"""CASE-03: the referral slip holds exactly the listed fields, in the worker's language, never an unassessed
patient's "low", never an image that may carry identifying text — and it leaves the device only on request."""

import io
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import pypdfium2 as pdfium
import pytest
from pypdf import PdfReader

from healstation.ingest import ocr
from healstation.referral import content, pdf, strings
from healstation.triage import fast_path, schema
from tests import dicom_helpers as h
from tests.helpers import new_case, record_consent, text_pdf, upload

GOLDEN = Path(__file__).parent / "golden"
NOW = datetime(2026, 12, 20, 9, 5, tzinfo=timezone.utc)  # 14:35 in India
SENTINEL = "zebra-striped rash on my left elbow"
AREA, ABHA = "Kalwa ward", "12-3456-7890-1234"
LAB_LINES = ["Reported on: 18/12/2026", "Potassium 7.1 mmol/L 3.5 - 5.1", "Haemoglobin 9.5 g/dL 12.0 - 15.5 L"]


def _case(client, runtime, *, language="en"):
    created = client.post(
        "/api/v2/cases", json={"language": language, "age": 58, "sex": "male", "area": AREA, "abha_number": ABHA}
    ).json()
    record_consent(client, created["case_id"])
    return runtime.cases.get(created["case_id"])


def _wait(client, runtime, response):
    assert response.status_code == 202, response.text
    assert runtime.queue.wait(response.json()["job_id"], timeout=120).status == "SUCCEEDED"


def _assess(runtime, case, *, language="en", complete=True, vitals=None):
    """An assessment written straight into the store, so the words on the slip do not depend on triage wording."""
    rules = fast_path.evaluate(
        "crushing chest pain with sweating",
        language,
        vitals or {"heart_rate": 118, "bp_systolic": 90, "bp_diastolic": 60},
    )
    assessment_id = runtime.assessments.create(case.id, rules, "digest", vitals or {"heart_rate": 118, "spo2": 88})
    if complete:
        runtime.assessments.complete(
            case.id,
            assessment_id,
            {
                "urgency": "high",
                "reasons": [
                    {"text": "Chest pain with sweating can mean a heart attack.", "sources": ["typed"]},
                    {"text": "Potassium 7.1 mmol/L is dangerously high.", "sources": ["report:abc:p1", "rules"]},
                    {"text": "The head scan may show bleeding.", "sources": ["dicom:x"]},
                ],
                "actions": ["Call 108 now.", "Keep the patient lying down."],
                "emergency_action_block": {"immediate_actions": ["Call 108 now."]},
                "versions": {"model": {"tag": "gemma4:e2b"}},
            },
        )
    return assessment_id


def _with_labs(client, runtime, case):
    _wait(client, runtime, upload(client, case.id, text_pdf(LAB_LINES), "lab.pdf", "application/pdf"))


def _with_scan(client, runtime, case):
    _wait(client, runtime, upload(client, case.id, h.series_zip(30, size=64), "scan.zip", "application/zip"))


def _pdf_text(data: bytes) -> str:
    return "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(data)).pages)


def _post(client, case_id, **body):
    return client.post(f"/api/v2/cases/{case_id}/referral", json={"confirm": True, **body})


# ── content ──────────────────────────────────────────────────────────────────────────────────────


def test_a_patient_nobody_assessed_gets_no_slip_and_never_a_low(client, runtime):
    case = _case(client, runtime)
    reply = _post(client, case.id)
    assert reply.status_code == 409 and reply.json()["error"]["code"] == "NO_ASSESSMENT"
    hindi = client.post(
        f"/api/v2/cases/{case.id}/referral", json={"confirm": True}, headers={"Accept-Language": "hi"}
    ).json()
    assert "आकलन" in hindi["error"]["message_localized"]
    # An assessment where no rule fired and the model never finished is still nobody's rating (INV-3).
    quiet = fast_path.evaluate("a mild itch on the arm since yesterday", "en", {})
    assert quiet["urgency"] is None
    runtime.assessments.create(case.id, quiet, "digest")
    assert _post(client, case.id).json()["error"]["code"] == "NO_ASSESSMENT"
    assert client.get(f"/api/v2/cases/{case.id}/referral/preview").status_code == 409


def test_the_slip_holds_the_listed_fields_and_nothing_else(client, runtime):
    case = _case(client, runtime)
    _assess(runtime, case)
    _with_labs(client, runtime, case)
    slip = content.build(runtime, case, referred_by="asha.sunita", destination="District Hospital, Thane", now=NOW)
    assert slip.pseudonym == case.pseudonym and slip.urgency == "high" and slip.complete
    assert slip.age == "58 years" and slip.sex == "Male" and slip.when == "2026-12-20 14:35 IST"
    assert slip.vitals == [("Pulse", "118 /min"), ("Oxygen (SpO₂)", "88 %")]
    assert [r["sources"] for r in slip.reasons] == [["typed"], ["report p.1", "safety rules"], ["AI picture reading"]]
    assert slip.actions == ["Call 108 now.", "Keep the patient lying down."]
    assert (slip.referred_by, slip.destination) == ("asha.sunita", "District Hospital, Thane")
    printed = json.dumps(slip.as_dict(), ensure_ascii=False)
    for private in (SENTINEL, AREA, ABHA, "Kalwa", "crushing"):
        assert private not in printed


def test_abnormal_lab_values_are_listed_critical_first_with_the_page_they_came_from(client, runtime):
    case = _case(client, runtime)
    _assess(runtime, case)
    _with_labs(client, runtime, case)
    slip = content.build(runtime, case, now=NOW)
    first, second = slip.labs
    assert (first["test"], first["result"], first["flag"]) == ("Potassium", "7.1 mmol/L", "CRITICAL")
    assert first["from"] == "report p.1, 2026-12-18" and first["range"] == "3.5–5.1"
    assert second["test"] == "Haemoglobin" and second["flag"] == "low"
    hindi = content.build(runtime, case, language="hi", now=NOW)
    assert hindi.labs[0]["test"] == "पोटैशियम" and hindi.labs[0]["flag"] == "गंभीर"


def test_an_old_result_is_marked_as_old(client, runtime):
    case = _case(client, runtime)
    _assess(runtime, case)
    _wait(
        client,
        runtime,
        upload(client, case.id, text_pdf(["Reported on: 01/01/2026", LAB_LINES[1]]), "l.pdf", "application/pdf"),
    )
    slip = content.build(runtime, case, now=NOW)
    assert "old result" in slip.labs[0]["from"]


def test_scan_images_are_de_identified_thumbnails_and_flagged_ones_stay_out(client, runtime, monkeypatch):
    case = _case(client, runtime)
    _assess(runtime, case)
    _with_scan(client, runtime, case)
    slip = content.build(runtime, case, now=NOW)
    assert 1 <= len(slip.images) <= content.MAX_IMAGES
    assert all(image.png.startswith(b"\x89PNG") for image in slip.images)
    assert slip.images[0].caption.startswith("CT, series 1, image ")
    # A picture that might still carry identifying text is never printed (INV-7).
    monkeypatch.setattr(ocr, "available", lambda: False)
    flagged = _case(client, runtime)
    _assess(runtime, flagged)
    _wait(client, runtime, upload(client, flagged.id, h.xray(burned_in="YES"), "x.dcm", "application/dicom"))
    assert content.build(runtime, flagged, now=NOW).images == []


def test_a_reason_from_a_picture_carries_the_ai_label_and_other_slips_do_not(client, runtime):
    case = _case(client, runtime)
    _assess(runtime, case)
    assert content.build(runtime, case, now=NOW).image_label.startswith("AI observations — not a diagnosis")
    assert "एआई" in content.build(runtime, case, language="hi", now=NOW).image_label
    other = _case(client, runtime)
    plain = runtime.assessments.create(other.id, fast_path.evaluate("chest pain with sweating", "en", {}), "d")
    runtime.assessments.complete(
        other.id,
        plain,
        {"urgency": "high", "reasons": [{"text": "Heart attack signs.", "sources": ["typed"]}], "actions": []},
    )
    assert content.build(runtime, other, now=NOW).image_label is None


def test_a_slip_made_before_the_ai_finished_says_so(client, runtime):
    case = _case(client, runtime)
    _assess(runtime, case, complete=False)
    slip = content.build(runtime, case, now=NOW)
    assert slip.complete is False and slip.urgency == "high" and slip.reasons
    assert slip.actions and "108" in slip.actions[0]  # the rules' emergency actions still stand
    assert client.get(f"/api/v2/cases/{case.id}/referral/preview").json()["complete"] is False
    text = _pdf_text(_post(client, case.id).content)
    assert "had not finished" in text


def test_the_latest_assessment_is_used_unless_one_is_named(client, runtime):
    case = _case(client, runtime)
    first = _assess(runtime, case, vitals={"heart_rate": 90})
    _assess(runtime, case, vitals={"heart_rate": 130})
    assert content.build(runtime, case, now=NOW).vitals == [("Pulse", "130 /min")]
    assert content.build(runtime, case, assessment_id=first, now=NOW).vitals == [("Pulse", "90 /min")]
    with pytest.raises(LookupError):
        content.build(runtime, case, assessment_id="0" * 32, now=NOW)


def test_vital_signs_are_kept_with_the_assessment_and_sealed(client, runtime):
    case = _case(client, runtime)
    assessment_id = runtime.assessments.create(case.id, {"urgency": "high"}, "d", {"heart_rate": 118, "spo2": None})
    assert runtime.assessments.list(case.id)[0]["vitals"] == {"heart_rate": 118}
    with runtime.db.session() as session:
        from healstation.store.models import Assessment

        sealed = session.get(Assessment, assessment_id).vitals_enc
    assert sealed and b"118" not in sealed


def test_assessing_over_the_api_keeps_the_vitals_the_slip_prints(client, runtime):
    case_id = new_case(client)
    started = client.post(
        f"/api/v2/cases/{case_id}/assess",
        json={"symptoms_confirmed": "chest pain and sweating", "vitals": {"heart_rate": 121, "spo2": 90}},
    ).json()
    runtime.queue.wait(started["job_id"], timeout=120)
    slip = content.build(runtime, runtime.cases.get(case_id), now=NOW)
    assert ("Pulse", "121 /min") in slip.vitals and ("Oxygen (SpO₂)", "90 %") in slip.vitals


def test_the_words_for_where_a_reason_came_from_match_the_web_app():
    locales = Path(__file__).parent.parent / "frontend" / "src" / "locales"
    for language in strings.LANGUAGES:
        web = json.loads((locales / f"{language}.json").read_text(encoding="utf-8"))
        for key in ("typed", "transcript", "vitals", "report", "model", "rules", "picture"):
            assert strings.TEXT[language][f"source_{key}"] == web[f"source_{key}"], (language, key)


def test_every_label_exists_in_every_language():
    english = set(strings.TEXT["en"])
    for language in strings.LANGUAGES:
        assert set(strings.TEXT[language]) == english, language


# ── golden files ─────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("language", strings.LANGUAGES)
def test_the_slip_matches_its_golden_file(client, runtime, language):
    case = _case(client, runtime, language=language)
    _assess(runtime, case, language=language)
    _with_labs(client, runtime, case)
    _with_scan(client, runtime, case)
    slip = content.build(runtime, case, referred_by="asha.sunita", destination="District Hospital, Thane", now=NOW)
    printed = slip.as_dict()
    printed["pseudonym"] = "<pseudonym>"
    printed["footer"] = (
        printed["footer"]
        .replace(case.pseudonym, "<pseudonym>")
        .replace(f"HealStation AI {content.__version__}", "HealStation AI <version>")
    )
    path = GOLDEN / f"referral_{language}.json"
    text = json.dumps(printed, ensure_ascii=False, indent=2) + "\n"
    if os.environ.get("UPDATE_GOLDEN"):
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
    assert path.read_text(encoding="utf-8") == text, f"{path.name} differs; rerun with UPDATE_GOLDEN=1 if intended"


# ── the PDF ──────────────────────────────────────────────────────────────────────────────────────


def test_the_pdf_is_a_real_document_with_its_fonts_inside_it(client, runtime):
    case = _case(client, runtime)
    _assess(runtime, case)
    _with_labs(client, runtime, case)
    _with_scan(client, runtime, case)
    reply = _post(client, case.id, destination="District Hospital, Thane")
    assert reply.status_code == 200 and reply.headers["content-type"] == "application/pdf"
    assert reply.content.startswith(b"%PDF-")
    assert f"referral-{case.pseudonym}.pdf" in reply.headers["content-disposition"]
    assert reply.headers["cache-control"] == "no-store"
    reader = PdfReader(io.BytesIO(reply.content))
    text = _pdf_text(reply.content)
    for expected in (
        "Referral slip",
        "HIGH — EMERGENCY",
        "call 108",
        case.pseudonym,
        "58 years",
        "Male",
        "Potassium",
        "7.1 mmol/L",
        "District Hospital, Thane",
        "Call 108 now.",
        "Pulse",
        "Page 1 of",
    ):
        assert expected in text, expected
    assert "(" not in reader.metadata.title or case.pseudonym in reader.metadata.title
    assert b"NotoSans" in reply.content  # embedded, not looked up on the printing machine
    assert sum(len(page.images) for page in reader.pages) >= 1
    assert f"Page {len(reader.pages)} of {len(reader.pages)}" in text


def test_the_pdf_holds_no_private_field(client, runtime):
    case = _case(client, runtime)
    _assess(runtime, case)
    body = _post(client, case.id).content
    raw = body + _pdf_text(body).encode()
    for private in (SENTINEL, AREA, ABHA, "Kalwa", "crushing"):
        assert private.encode() not in raw
    assert not any(key in str(PdfReader(io.BytesIO(body)).metadata) for key in ("Kalwa", ABHA))


@pytest.mark.parametrize("language", ["hi", "mr"])
def test_a_hindi_or_marathi_slip_draws_devanagari_with_its_own_font(client, runtime, language):
    case = _case(client, runtime, language=language)
    _assess(runtime, case, language=language)
    data = _post(client, case.id, language=language).content
    assert b"NotoSansDevanagari" in data
    page = pdfium.PdfDocument(data)[0].render(scale=1).to_pil().convert("L")
    dark = sum(1 for pixel in page.tobytes() if pixel < 100)
    assert dark > 5_000  # something was drawn, not boxes or blanks
    assert strings.TEXT[language]["title"] in strings.both("title", language)


def test_a_slip_with_many_findings_runs_over_to_more_pages_without_losing_any(client, runtime):
    case = _case(client, runtime)
    assessment_id = _assess(runtime, case)
    many = [{"text": f"Reason number {n} for the referral.", "sources": ["typed"]} for n in range(1, 41)]
    runtime.assessments.complete(
        case.id,
        assessment_id,
        {"urgency": "high", "reasons": many, "actions": [f"Action {n}." for n in range(1, schema.MAX_ITEMS + 1)]},
    )
    data = _post(client, case.id).content
    text = _pdf_text(data)
    assert len(PdfReader(io.BytesIO(data)).pages) >= 2
    for n in (1, 20, 40):
        assert f"Reason number {n} for the referral." in text
    assert f"Action {schema.MAX_ITEMS}." in text  # every action the assessment can hold, after the rules' own


def test_the_destination_is_trimmed_to_printable_text(client, runtime):
    case = _case(client, runtime)
    _assess(runtime, case)
    slip = content.build(runtime, case, destination="  PHC\nKalyan\x00 \t ", now=NOW)
    assert slip.destination == "PHCKalyan"
    assert _post(client, case.id, destination="x" * 121).status_code == 422


def test_pdf_rendering_is_repeatable(client, runtime):
    case = _case(client, runtime)
    _assess(runtime, case)
    slip = content.build(runtime, case, now=NOW)
    assert pdf.render(slip, created_at=NOW) == pdf.render(slip, created_at=NOW)


# ── consent, preview, audit, access ──────────────────────────────────────────────────────────────


def test_a_slip_needs_an_explicit_confirmation(client, runtime):
    case = _case(client, runtime)
    _assess(runtime, case)
    for body in ({}, {"confirm": False}, {"destination": "PHC"}):
        assert client.post(f"/api/v2/cases/{case.id}/referral", json=body).status_code == 422
    assert client.post(f"/api/v2/cases/{case.id}/referral").status_code == 422


def test_the_preview_counts_what_the_slip_holds_and_holds_no_content(client, runtime):
    case = _case(client, runtime)
    _assess(runtime, case)
    _with_labs(client, runtime, case)
    reply = client.get(f"/api/v2/cases/{case.id}/referral/preview")
    body = reply.json()
    assert reply.status_code == 200 and body["urgency"] == "high" and body["complete"] is True
    assert body["contains"] == {
        "reasons": 3,
        "actions": 2,
        "vital_signs": 2,
        "abnormal_lab_values": 2,
        "scan_images": 0,
    }
    assert "the symptom text" in body["left_out"]
    assert "Potassium" not in reply.text and SENTINEL not in reply.text and AREA not in reply.text


def test_a_slip_for_a_missing_or_malformed_case_or_assessment_is_404(client, runtime):
    assert _post(client, "0" * 32).status_code == 404
    assert _post(client, "not-an-id").status_code == 404
    case = _case(client, runtime)
    _assess(runtime, case)
    assert _post(client, case.id, assessment_id="0" * 32).status_code == 404
    assert _post(client, case.id, assessment_id="zz").status_code == 404


def test_every_slip_is_audited_and_the_entry_holds_no_content(hub, signin):
    worker = signin("worker1", "health_worker", "phc-1")
    case_id = worker.post("/api/v2/cases", json={"age": 40, "area": AREA}).json()["case_id"]
    record_consent(worker, case_id)
    started = worker.post(
        f"/api/v2/cases/{case_id}/assess", json={"symptoms_confirmed": SENTINEL + " chest pain"}
    ).json()
    hub.queue.wait(started["job_id"], timeout=120)
    reply = _post(worker, case_id, destination="District Hospital")
    assert reply.status_code == 200
    events = [e for e in hub.audit.entries(limit=50) if e["action"] == "referral.export"]
    assert len(events) == 1 and events[0]["object_ref"] == f"case:{case_id}"
    assert SENTINEL not in str(events) and AREA not in str(events) and "District" not in str(events)
    assert hub.audit.verify().ok
    assert PdfReader(io.BytesIO(reply.content)).pages[0].extract_text().count("worker1") >= 1  # "Referred by"


def test_only_the_workers_own_cases_and_never_an_administrator(hub, signin):
    owner, other, admin = (
        signin("worker1", "health_worker", "phc-1"),
        signin("worker2", "health_worker", "phc-1"),
        signin("boss", "admin", None),
    )
    case_id = owner.post("/api/v2/cases", json={}).json()["case_id"]
    record_consent(owner, case_id)
    started = owner.post(
        f"/api/v2/cases/{case_id}/assess", json={"symptoms_confirmed": "chest pain with sweating"}
    ).json()
    hub.queue.wait(started["job_id"], timeout=120)
    assert _post(owner, case_id).status_code == 200
    assert _post(other, case_id).status_code == 404
    assert _post(admin, case_id).status_code == 403
    assert other.get(f"/api/v2/cases/{case_id}/referral/preview").status_code == 404
    assert admin.get(f"/api/v2/cases/{case_id}/referral/preview").status_code == 403
