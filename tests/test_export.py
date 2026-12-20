"""PRIV-06 / PRIV-08 / INV-5: a patient's data as one explicit, previewed, watermarked, audited export."""

import json

from tests.helpers import new_case, png_bytes, record_consent, upload

SENTINEL = "zebra-striped rash on my left elbow"


def _assessed_case(client, runtime):
    case_id = client.post("/api/v2/cases", json={"age": 41, "sex": "female", "area": "Kalwa ward"}).json()["case_id"]
    record_consent(client, case_id)
    started = client.post(f"/api/v2/cases/{case_id}/assess", json={"symptoms_confirmed": SENTINEL}).json()
    runtime.queue.wait(started["job_id"])
    return case_id


def test_the_preview_counts_what_would_be_exported_and_holds_no_content(client, runtime):
    case_id = _assessed_case(client, runtime)
    reply = client.get(f"/api/v2/cases/{case_id}/export/preview")
    body = reply.json()
    assert reply.status_code == 200
    assert body["contains"]["assessments"] == 1 and body["contains"]["consents"] == 1
    assert body["pseudonym"] and body["not_included"]
    assert SENTINEL not in reply.text and "Kalwa" not in reply.text


def test_an_export_needs_an_explicit_confirmation(client, runtime):
    case_id = _assessed_case(client, runtime)
    for body in ({}, {"confirm": False}):
        assert client.post(f"/api/v2/cases/{case_id}/export", json=body).status_code == 422
    assert client.post(f"/api/v2/cases/{case_id}/export").status_code == 422


def test_the_export_holds_the_patients_data_and_is_watermarked(client, runtime):
    case_id = _assessed_case(client, runtime)
    reply = client.post(f"/api/v2/cases/{case_id}/export", json={"confirm": True})
    assert reply.status_code == 200
    bundle = reply.json()
    pseudonym = client.get(f"/api/v2/cases/{case_id}").json()["pseudonym"]
    assert bundle["watermark"]["case"] == pseudonym and bundle["watermark"]["exported_at"]
    assert pseudonym in reply.headers["content-disposition"] and "attachment" in reply.headers["content-disposition"]
    assert bundle["case"]["area"] == "Kalwa ward" and bundle["case"]["age"] == 41
    assert bundle["consents"][0]["method"] == "verbal_recorded"
    assert len(bundle["assessments"]) == 1 and bundle["assessments"][0]["fast_path"] is not None
    assert reply.headers["cache-control"] == "no-store"
    assert bundle["not_included"]


def test_the_export_holds_what_was_read_from_reports_and_recordings(client, runtime):
    case_id = _assessed_case(client, runtime)
    attachment = upload(client, case_id, png_bytes(), "photo.png").json()
    assert attachment["attachment_id"]
    bundle = client.post(f"/api/v2/cases/{case_id}/export", json={"confirm": True}).json()
    kinds = {a["kind"] for a in bundle["attachments"]}
    assert "image" in kinds
    assert bundle["attachments"][0]["original_name"] == "photo.png"


def test_every_export_is_audited_and_the_audit_entry_holds_no_content(hub, signin):
    worker = signin("worker1", "health_worker", "phc-1")
    case_id = new_case(worker)
    worker.post(f"/api/v2/cases/{case_id}/assess", json={"symptoms_confirmed": SENTINEL})
    assert worker.post(f"/api/v2/cases/{case_id}/export", json={"confirm": True}).status_code == 200
    entries = hub.audit.entries(limit=50)
    exports = [e for e in entries if e["action"] == "export.case"]
    assert len(exports) == 1 and exports[0]["outcome"] == "ok" and exports[0]["object_ref"] == f"case:{case_id}"
    assert SENTINEL not in json.dumps(entries)


def test_a_preview_alone_is_not_an_export_and_is_not_audited_as_one(hub, signin):
    worker = signin("worker1", "health_worker", "phc-1")
    case_id = new_case(worker)
    worker.get(f"/api/v2/cases/{case_id}/export/preview")
    assert [e for e in hub.audit.entries(limit=50) if e["action"] == "export.case"] == []


def test_a_worker_cannot_export_another_workers_case_and_the_attempt_is_audited(hub, signin):
    owner = signin("worker1", "health_worker", "phc-1")
    other = signin("worker2", "health_worker", "phc-1")
    case_id = new_case(owner)
    assert other.post(f"/api/v2/cases/{case_id}/export", json={"confirm": True}).status_code == 404
    denied = [e for e in hub.audit.entries(limit=50) if e["action"] == "export.case"]
    assert len(denied) == 1 and denied[0]["outcome"] == "denied"


def test_an_admin_cannot_export_patient_data(hub, signin):
    owner = signin("worker1", "health_worker", "phc-1")
    admin = signin("boss", "admin", None)
    case_id = new_case(owner)
    assert admin.post(f"/api/v2/cases/{case_id}/export", json={"confirm": True}).status_code == 403
    assert admin.get(f"/api/v2/cases/{case_id}/export/preview").status_code == 403


def test_an_erased_case_cannot_be_exported(client, runtime):
    case_id = _assessed_case(client, runtime)
    client.delete(f"/api/v2/cases/{case_id}")
    assert client.post(f"/api/v2/cases/{case_id}/export", json={"confirm": True}).status_code == 404
