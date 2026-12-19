"""API-04: retried POSTs never create a second case, upload or assessment."""

import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import func, select

from healstation.speech import response_audio
from healstation.store.models import Assessment, Attachment, Case
from healstation.triage import model_client
from tests.helpers import BOUNDARY, multipart_body, new_case, png_bytes, upload

KEY = "retry-key-0001"
SENTINEL = "zebra-striped rash on my left elbow"


@pytest.fixture(autouse=True)
def _no_tts(monkeypatch):
    monkeypatch.setattr(response_audio, "LOCAL_TTS_ENABLED", False)


def _count(runtime, model):
    with runtime.db.session() as session:
        return session.scalar(select(func.count()).select_from(model))


def _post(client, url, key=KEY, headers=None, **kwargs):
    merged = {"Idempotency-Key": key} if key else {}
    return client.post(url, headers={**merged, **(headers or {})}, **kwargs)


def test_retried_case_creation_returns_the_same_case(client, runtime):
    first = _post(client, "/api/v2/cases", json={"language": "hi", "age": 30})
    retry = _post(client, "/api/v2/cases", json={"language": "hi", "age": 30})
    assert first.status_code == retry.status_code == 201
    assert retry.json() == first.json()
    assert retry.headers["idempotent-replay"] == "true" and "idempotent-replay" not in first.headers
    assert _count(runtime, Case) == 1


def test_no_key_means_no_deduplication(client, runtime):
    client.post("/api/v2/cases")
    client.post("/api/v2/cases")
    assert _count(runtime, Case) == 2


def test_same_key_with_a_different_request_is_a_conflict(client, runtime):
    _post(client, "/api/v2/cases", json={"age": 30})
    clash = _post(client, "/api/v2/cases", json={"age": 31})
    assert clash.status_code == 409
    assert clash.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT" and clash.json()["error"]["retryable"] is False
    assert _count(runtime, Case) == 1


@pytest.mark.parametrize("bad", ["short", "has spaces in it", "x" * 65, "semi;colon-key", "slash/key-0001"])
def test_malformed_keys_are_rejected(client, bad):
    response = client.post("/api/v2/cases", headers={"Idempotency-Key": bad})
    assert response.status_code == 400 and response.json()["error"]["code"] == "INVALID_IDEMPOTENCY_KEY"


def test_retried_assessment_starts_one_job(client, runtime, monkeypatch):
    monkeypatch.setattr(model_client, "run_local_gemma_triage", lambda *a, **k: None)
    case_id = new_case(client)
    url = f"/api/v2/cases/{case_id}/assess"
    body = {"symptoms_confirmed": "Fever and cough for two days"}
    first = _post(client, url, json=body)
    retry = _post(client, url, json=body)
    assert first.status_code == retry.status_code == 200
    assert retry.json() == first.json() and retry.headers["idempotent-replay"] == "true"
    runtime.queue.wait(first.json()["job_id"])
    assert _count(runtime, Assessment) == 1
    changed = _post(client, url, json={"symptoms_confirmed": "Something else entirely"})
    assert changed.status_code == 409


def test_a_refused_assessment_does_not_burn_its_key(client, runtime, monkeypatch):
    monkeypatch.setattr(model_client, "run_local_gemma_triage", lambda *a, **k: None)
    case_id = new_case(client)
    url = f"/api/v2/cases/{case_id}/assess"
    runtime.queue.max_depth = 0
    refused = _post(client, url, json={"symptoms_confirmed": "Fever and cough"})
    assert refused.status_code == 429
    runtime.queue.max_depth = 20  # the queue has room again: the same retry must really run
    retry = _post(client, url, json={"symptoms_confirmed": "Fever and cough"})
    assert retry.status_code == 200 and "idempotent-replay" not in retry.headers
    assert retry.json()["job_id"]


def test_stored_responses_are_encrypted(client, runtime, monkeypatch):
    monkeypatch.setattr(model_client, "run_local_gemma_triage", lambda *a, **k: None)
    case_id = new_case(client)
    body = _post(
        client, f"/api/v2/cases/{case_id}/assess", json={"symptoms_confirmed": f"{SENTINEL} chest pain"}
    ).json()
    runtime.queue.wait(body["job_id"])
    assert "chest pain" in str(body["fast_path"]).lower()  # the response echoes the matched words
    runtime.db.dispose()
    assert b"chest pain" not in runtime.db.path.read_bytes()


def test_keys_are_scoped_to_their_case(client, runtime, monkeypatch):
    monkeypatch.setattr(model_client, "run_local_gemma_triage", lambda *a, **k: None)
    first_case, second_case = new_case(client), new_case(client)
    body = {"symptoms_confirmed": "Fever and cough"}
    one = _post(client, f"/api/v2/cases/{first_case}/assess", json=body)
    two = _post(client, f"/api/v2/cases/{second_case}/assess", json=body)
    assert one.json()["assessment_id"] != two.json()["assessment_id"]
    assert "idempotent-replay" not in two.headers


def test_retried_upload_returns_the_first_result(client, runtime):
    runtime.attachments.on_quarantined = None
    case_id = new_case(client)
    first = _post(client, f"/api/v2/cases/{case_id}/attachments", content=_upload_body(), headers=_multipart())
    retry = _post(client, f"/api/v2/cases/{case_id}/attachments", content=_upload_body(), headers=_multipart())
    assert first.status_code == 202 and retry.status_code == 202
    assert retry.json() == first.json() and retry.headers["idempotent-replay"] == "true"
    assert _count(runtime, Attachment) == 1


def test_a_failed_upload_releases_its_key(client, runtime):
    runtime.attachments.on_quarantined = None
    case_id = new_case(client)
    url = f"/api/v2/cases/{case_id}/attachments"
    bad = _post(
        client, url, content=multipart_body("x.pdf", "application/pdf", b"MZ\x90\x00" * 50), headers=_multipart()
    )
    assert bad.status_code == 415
    good = _post(client, url, content=_upload_body(), headers=_multipart())
    assert good.status_code == 202 and "idempotent-replay" not in good.headers


def test_simultaneous_retries_run_once(client, runtime, monkeypatch):
    """Two copies of one request arrive together (a double tap, a retry racing the original)."""
    gate = threading.Event()
    real_create = runtime.cases.create

    def slow_create(**kwargs):
        gate.wait(5)
        return real_create(**kwargs)

    monkeypatch.setattr(runtime.cases, "create", slow_create)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(lambda: _post(client, "/api/v2/cases", json={"age": 5}))
        for _ in range(100):  # wait until the first request holds the key
            with runtime.db.session() as session:
                from healstation.store.models import IdempotencyKey

                if session.get(IdempotencyKey, ("cases.create", KEY)) is not None:
                    break
            threading.Event().wait(0.02)
        second = _post(client, "/api/v2/cases", json={"age": 5})
        gate.set()
        original = first.result(timeout=10)
    assert second.status_code == 409 and second.json()["error"]["code"] == "REQUEST_IN_PROGRESS"
    assert second.json()["error"]["retryable"] is True and int(second.headers["retry-after"]) >= 1
    assert original.status_code == 201
    assert _count(runtime, Case) == 1
    # Once the original finished, the retry is simply a replay.
    assert _post(client, "/api/v2/cases", json={"age": 5}).json() == original.json()


def test_erasing_a_case_removes_its_stored_responses(client, runtime, monkeypatch):
    from healstation.store.models import IdempotencyKey

    monkeypatch.setattr(model_client, "run_local_gemma_triage", lambda *a, **k: None)
    case_id = new_case(client)
    _post(client, f"/api/v2/cases/{case_id}/assess", json={"symptoms_confirmed": "Fever and cough"})
    assert _count(runtime, IdempotencyKey) == 1
    client.delete(f"/api/v2/cases/{case_id}")
    assert _count(runtime, IdempotencyKey) == 0


def _upload_body() -> bytes:
    return multipart_body("photo.png", "image/png", png_bytes())


def _multipart() -> dict:
    return {"Content-Type": f"multipart/form-data; boundary={BOUNDARY}"}


def test_upload_helper_still_works_without_keys(client):
    assert upload(client, new_case(client), png_bytes()).status_code == 202
