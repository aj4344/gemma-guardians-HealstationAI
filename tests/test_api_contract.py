"""API-01, RES-06, RES-07: versioning and OpenAPI, live job progress, health and readiness."""

import json
import threading

import pytest

from healstation.speech import response_audio, stt
from healstation.triage import model_client, model_health
from tests.helpers import new_case


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    monkeypatch.setattr(response_audio, "LOCAL_TTS_ENABLED", False)
    model_health.reset()
    yield
    model_health.reset()


# ── API-01: two versions, one of them honestly marked deprecated ───────────────────


def test_openapi_marks_exactly_the_v1_operations_deprecated(client):
    schema = client.get("/openapi.json").json()
    v1, v2 = [], []
    for path, operations in schema["paths"].items():
        if not path.startswith("/api"):
            continue  # the dev-mode landing page at "/" is not part of either API
        for method, operation in operations.items():
            deprecated = operation.get("deprecated", False)
            (v2 if path.startswith("/api/v2") else v1).append((method.upper(), path, deprecated))
    assert v1 and v2
    assert all(deprecated for _m, _p, deprecated in v1), [x for x in v1 if not x[2]]
    assert not any(deprecated for _m, _p, deprecated in v2), [x for x in v2 if x[2]]
    assert "/api/v2" in schema["info"]["description"] and "deprecated" in schema["info"]["description"]


def test_v1_responses_announce_their_successor_and_still_work(client):
    response = client.get("/api")
    assert response.status_code == 200
    assert response.headers["deprecation"] == "true"
    assert "/api/v2" in response.headers["link"] and "successor-version" in response.headers["link"]
    assert "deprecation" not in client.get("/api/v2/health/live").headers


def test_every_v2_route_has_the_error_envelope_for_unknown_ids(client):
    for path in ("/api/v2/cases/{c}", "/api/v2/jobs/{c}", "/api/v2/jobs/{c}/events", "/api/v2/cases/{c}/assessments"):
        response = client.get(path.format(c="0" * 32))
        assert response.status_code == 404 and response.json()["error"]["code"] == "NOT_FOUND", path


# ── RES-06: live progress over SSE ────────────────────────────────────────────────────


def _events(response):
    """[(event, data)] from an SSE response body."""
    events, name = [], None
    for line in response.iter_lines():
        if line.startswith("event:"):
            name = line.split(":", 1)[1].strip()
        elif line.startswith("data:"):
            events.append((name, json.loads(line.split(":", 1)[1].strip())))
    return events


def test_job_events_stream_progress_then_done(client, runtime, monkeypatch):
    gate = threading.Event()

    def slow_model(*args, **kwargs):
        gate.wait(5)
        return None

    monkeypatch.setattr(model_client, "run_local_gemma_triage", slow_model)
    case_id = new_case(client)
    job_id = client.post(f"/api/v2/cases/{case_id}/assess", json={"symptoms_confirmed": "Fever and cough"}).json()[
        "job_id"
    ]

    threading.Timer(0.6, gate.set).start()
    with client.stream("GET", f"/api/v2/jobs/{job_id}/events") as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        assert response.headers["cache-control"] == "no-store"
        events = _events(response)

    kinds = [name for name, _data in events]
    assert kinds[-1] == "done" and kinds.count("done") == 1 and "progress" in kinds
    stages = [data["stage"] for name, data in events if name == "progress"]
    assert "assessing" in stages, stages  # the worker sees which step is running, not just a spinner
    done = events[-1][1]
    assert done["status"] == "SUCCEEDED" and done["result"]["urgency"] in {"low", "medium", "high"}
    assert done == client.get(f"/api/v2/jobs/{job_id}").json()


def test_events_for_a_finished_job_end_at_once(client, runtime, monkeypatch):
    monkeypatch.setattr(model_client, "run_local_gemma_triage", lambda *a, **k: None)
    case_id = new_case(client)
    job_id = client.post(f"/api/v2/cases/{case_id}/assess", json={"symptoms_confirmed": "Fever"}).json()["job_id"]
    runtime.queue.wait(job_id)
    with client.stream("GET", f"/api/v2/jobs/{job_id}/events") as response:
        events = _events(response)
    assert [name for name, _ in events] == ["done"]


def test_events_report_a_failed_job_in_the_users_language_with_the_partial_result(client, runtime, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("model crashed")

    monkeypatch.setattr(model_client, "run_local_gemma_triage", boom)  # above the layer that normally absorbs it
    case_id = new_case(client)
    job_id = client.post(f"/api/v2/cases/{case_id}/assess", json={"symptoms_confirmed": "Fever"}).json()["job_id"]
    runtime.queue.wait(job_id)
    with client.stream("GET", f"/api/v2/jobs/{job_id}/events", headers={"Accept-Language": "mr"}) as response:
        events = _events(response)
    done = events[-1][1]
    assert events[-1][0] == "done" and done["status"] == "FAILED"
    assert done["error"]["code"] == "JOB_FAILED" and done["error"]["retryable"] is True
    assert "108" in done["error"]["message_localized"] and any(
        "\u0900" <= c <= "\u097f" for c in done["error"]["message_localized"]
    )
    # The rules-based result saved before the failure is still there, labelled partial.
    assert done["result"]["partial"] is True and done["result"]["urgency"] in {"low", "medium", "high"}
    assert "model crashed" not in json.dumps(done)


# ── health ──────────────────────────────────────────────────────────────────────────


def test_liveness_never_depends_on_anything_else(client, monkeypatch):
    monkeypatch.setattr(model_health, "check", lambda **k: pytest.fail("liveness must not call the model"))
    response = client.get("/api/v2/health/live")
    assert response.status_code == 200 and response.json()["status"] == "ok"


def _ollama(monkeypatch, *, models=None, error=None):
    class _Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"models": [{"name": name} for name in (models or [])]}

    def get(url, timeout):
        if error:
            raise error
        return _Response()

    monkeypatch.setattr(model_health.requests, "get", get)


def test_ready_when_everything_is_up(client, monkeypatch):
    _ollama(monkeypatch, models=["gemma4:e2b"])
    body = client.get("/api/v2/health/ready").json()
    assert body["status"] == "ok" and body["ai_model"] == "available" and body["emergency_rules"] == "available"
    assert body["checks"]["database"]["state"] == "ok" and body["checks"]["model"]["state"] == "ready"


def test_ready_is_degraded_when_the_model_is_offline_but_rules_still_work(client, monkeypatch):
    """RES-07: Ollama stopped. The service says so and the emergency rules keep answering."""
    _ollama(monkeypatch, error=model_health.requests.ConnectionError("down"))
    response = client.get("/api/v2/health/ready")
    body = response.json()
    assert response.status_code == 200 and body["status"] == "degraded"
    assert body["ai_model"] == "offline" and body["emergency_rules"] == "available"
    fast = client.post(
        f"/api/v2/cases/{new_case(client)}/assess", json={"symptoms_confirmed": "chest pain and sweating"}
    ).json()["fast_path"]
    assert fast["urgency"] == "high"


def test_ready_reports_a_missing_model_busy_queue_and_full_storage(client, runtime, monkeypatch):
    _ollama(monkeypatch, models=["some-other-model:1b"])
    assert client.get("/api/v2/health/ready").json()["checks"]["model"]["state"] == "model_missing"

    _ollama(monkeypatch, models=["gemma4:e2b"])
    model_health.reset()
    runtime.queue.max_depth = 0
    assert client.get("/api/v2/health/ready").json()["checks"]["queue"]["state"] == "busy"
    runtime.queue.max_depth = 20

    runtime.settings.storage_quota_bytes = 0
    body = client.get("/api/v2/health/ready").json()
    assert body["checks"]["storage"]["state"] == "full" and body["status"] == "degraded"


def test_ready_is_unavailable_when_the_database_is_gone(client, runtime, monkeypatch):
    _ollama(monkeypatch, models=["gemma4:e2b"])

    def broken():
        raise OSError("disk error")

    monkeypatch.setattr(runtime.db.engine, "connect", broken)
    response = client.get("/api/v2/health/ready")
    assert response.status_code == 503 and response.json()["status"] == "unavailable"
    assert "disk error" not in response.text


def test_ready_always_answers_even_when_a_check_misbehaves(client, monkeypatch):
    """A probe that 500s because one sub-check broke is worse than useless."""
    monkeypatch.setattr(stt, "_get_local_stt_model", lambda: None)  # no cache_info(): used to raise
    monkeypatch.setattr(model_health, "check", lambda **k: (_ for _ in ()).throw(RuntimeError("boom")))
    response = client.get("/api/v2/health/ready")
    body = response.json()
    assert response.status_code == 200
    assert body["checks"]["speech_to_text"]["state"] == "unknown" and body["ai_model"] == "offline"
    assert body["status"] == "degraded" and "boom" not in response.text


def test_odd_answers_from_ollama_count_as_offline_not_as_errors(client, monkeypatch):
    class _Odd:
        def raise_for_status(self):
            pass

        def json(self):
            return ["not", "a", "dict"]

    model_health.reset()
    monkeypatch.setattr(model_health.requests, "get", lambda url, timeout: _Odd())
    assert client.get("/api/v2/health/ready").json()["checks"]["model"]["state"] == "offline"


def test_model_check_is_cached_and_never_loads_the_model(client, monkeypatch):
    calls = []

    class _Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"models": [{"name": "gemma4:e2b"}]}

    monkeypatch.setattr(model_health.requests, "get", lambda url, timeout: calls.append(url) or _Response())
    for _ in range(5):
        client.get("/api/v2/health/ready")
    assert len(calls) == 1 and calls[0].endswith("/api/tags")


def test_health_output_contains_no_patient_data(client, runtime, monkeypatch):
    _ollama(monkeypatch, models=["gemma4:e2b"])
    secret = "zebra-striped rash on my left elbow"
    case_id = client.post("/api/v2/cases", json={"area": secret}).json()["case_id"]
    client.post(f"/api/v2/cases/{case_id}/assess", json={"symptoms_confirmed": secret})
    text = client.get("/api/v2/health/ready").text + client.get("/api/v2/health/live").text
    assert secret not in text and case_id not in text


def test_stt_state_reflects_whether_the_model_is_loaded(client, monkeypatch):
    _ollama(monkeypatch, models=["gemma4:e2b"])
    stt._get_local_stt_model.cache_clear()
    assert client.get("/api/v2/health/ready").json()["checks"]["speech_to_text"]["state"] == "not_loaded"
