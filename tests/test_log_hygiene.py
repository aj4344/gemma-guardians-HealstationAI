"""PRIV-04 / INV-4: patient content never reaches the logs, whatever code path logs it."""

import json
import logging
import socket
import threading
import time

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient

import api
from healstation.security import context
from healstation.security.logs import HygieneFormatter, JsonFormatter, redact
from healstation.speech import stt
from healstation.triage import model_client, pipeline
from tests.helpers import audio_bytes, new_case, png_bytes, record, record_consent, upload

SENTINEL = "zebra-striped rash on my left elbow"
LAT, LON = "18.520430", "73.856744"


@pytest.fixture(autouse=True)
def _debug_logging(caplog):
    caplog.set_level(logging.DEBUG)


CLIENT_LOGGERS = ("httpx", "httpcore")  # the test client's own logs, not the server's


def _server_records(caplog):
    return [entry for entry in caplog.records if not entry.name.startswith(CLIENT_LOGGERS)]


def _everything_logged(caplog) -> str:
    """Every way a record can carry text: message, arguments, traceback, formatted output."""
    parts = []
    for entry in _server_records(caplog):
        parts += [entry.getMessage(), str(entry.exc_text), str(entry.stack_info), str(entry.hs)]
    return "\n".join(parts)


def _assert_clean(caplog, *secrets):
    logged = _everything_logged(caplog)
    assert len(_server_records(caplog)) > 0, "the request produced no log records, so this proves nothing"
    for secret in secrets:
        assert secret not in logged, f"{secret!r} leaked into the logs"
        assert secret.upper() not in logged.upper()


class FakeWhisper:
    def detect_language(self, audio):
        return "en", 0.99, []

    def transcribe(self, audio, language=None, **kwargs):
        class Segment:
            text = f"patient says {SENTINEL}"
            start, end, avg_logprob, no_speech_prob = 0.0, 1.0, -0.2, 0.01

        return iter([Segment()]), None


# ── the sentinel through every endpoint ──────────────────────────────────────────


def test_v1_consultation(caplog):
    client = TestClient(api.app)
    client.post("/api/get-doctor-response", json={"patient_text": f"{SENTINEL} for two days", "language": "en"})
    _assert_clean(caplog, SENTINEL)


def test_v1_consultation_failure_traceback(caplog, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError(f"could not assess: {SENTINEL}")

    monkeypatch.setattr(pipeline, "assess_symptoms", boom)
    response = TestClient(api.app).post("/api/get-doctor-response", json={"patient_text": f"has {SENTINEL}"})
    assert response.status_code == 503
    assert any(entry.exc_info for entry in caplog.records), "expected a logged traceback"
    _assert_clean(caplog, SENTINEL)


def test_v1_emergency_triage_endpoints(caplog):
    client = TestClient(api.app)
    client.post("/api/emergency-triage", json={"symptoms": SENTINEL, "latitude": float(LAT), "longitude": float(LON)})
    client.post("/api/emergency-triage/quick", json={"symptoms": SENTINEL})
    client.get("/api/emergency-triage/quick", params={"symptoms": SENTINEL})
    client.post("/api/emergency-hospitals", json={"latitude": float(LAT), "longitude": float(LON), "radius_km": 10})
    _assert_clean(caplog, SENTINEL, LAT, LON)


def test_v1_transcription(caplog, monkeypatch):
    monkeypatch.setattr("healstation.api.v1.transcribe_audio", lambda *a, **k: f"ERROR: failed on {SENTINEL}")
    client = TestClient(api.app)
    client.post("/api/transcribe-audio", files={"audio": (f"{SENTINEL}.webm", b"\x1a\x45\xdf\xa3x", "audio/webm")})
    _assert_clean(caplog, SENTINEL)


def test_v2_case_assessment_and_job(caplog, runtime, monkeypatch):
    monkeypatch.setattr(
        model_client,
        "run_local_gemma_triage",
        lambda *a, **k: {
            "urgency": "low",
            "reasons": [f"echoes {SENTINEL}"],
            "actions": ["rest"],
            "specialist": "general",
            "confidence": 0.9,
            "doctor_response": f"{SENTINEL} again",
        },
    )
    client = TestClient(api.app)
    case_id = client.post("/api/v2/cases", json={"area": f"{SENTINEL} village", "age": 40}).json()["case_id"]
    record_consent(client, case_id)
    body = client.post(f"/api/v2/cases/{case_id}/assess", json={"symptoms_confirmed": SENTINEL}).json()
    runtime.queue.wait(body["job_id"])
    client.get(f"/api/v2/jobs/{body['job_id']}")
    client.get(f"/api/v2/cases/{case_id}/assessments")
    client.delete(f"/api/v2/cases/{case_id}")
    _assert_clean(caplog, SENTINEL)


def test_v2_job_failure_logs_no_exception_text(caplog, runtime, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError(f"model crashed on {SENTINEL}")

    monkeypatch.setattr(model_client, "run_local_gemma_triage", boom)
    client = TestClient(api.app)
    case_id = new_case(client)
    body = client.post(f"/api/v2/cases/{case_id}/assess", json={"symptoms_confirmed": SENTINEL}).json()
    runtime.queue.wait(body["job_id"])
    _assert_clean(caplog, SENTINEL)


def test_v2_upload_filename_and_rejection(caplog, runtime):
    client = TestClient(api.app)
    case_id = new_case(client)
    upload(client, case_id, png_bytes(), filename=f"{SENTINEL}.png")
    upload(client, case_id, b"MZ\x90\x00" * 100, filename=f"{SENTINEL}.pdf", content_type="application/pdf")
    runtime.queue.wait(client.get(f"/api/v2/cases/{case_id}/attachments").json()["attachments"][0]["job_id"])
    _assert_clean(caplog, SENTINEL)


def test_v2_transcript_text_from_a_job_thread(caplog, runtime, monkeypatch):
    monkeypatch.setattr(stt, "_get_local_stt_model", lambda: FakeWhisper())
    client = TestClient(api.app)
    case_id = new_case(client)
    response = record(client, case_id, audio_bytes()).json()
    job = runtime.queue.wait(response["job_id"], timeout=20)
    assert job.status == "SUCCEEDED"
    # Whatever a job logs, the transcript it produced must stay out of it.
    logging.getLogger("healstation").warning("transcribed: patient says %s", SENTINEL)
    with context.sensitive_scope([f"patient says {SENTINEL}"]):
        logging.getLogger("healstation").warning("inside a job: patient says %s", SENTINEL)
    logged = _everything_logged(caplog)
    assert "inside a job" in logged and "inside a job: patient says zebra" not in logged


def test_validation_error_does_not_echo_values(caplog):
    client = TestClient(api.app)
    client.post("/api/v2/cases", json={"age": 400, "area": SENTINEL, "abha_number": f"x{SENTINEL}"})
    _assert_clean(caplog, SENTINEL)


def test_unhandled_error_on_v2_is_logged_without_content(caplog, runtime, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError(f"unexpected: {SENTINEL}")

    monkeypatch.setattr(runtime.cases, "create", boom)
    response = TestClient(api.app, raise_server_exceptions=False).post("/api/v2/cases", json={"area": SENTINEL})
    assert response.status_code == 500 and SENTINEL not in response.text
    assert any(entry.exc_info for entry in caplog.records)
    _assert_clean(caplog, SENTINEL)
    # A 500 is a response like any other: request id, no-store and security headers.
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert response.json()["request_id"] == response.headers["x-request-id"] != "-"


# ── the redaction itself ───────────────────────────────────────────────────────


def test_registered_text_is_redacted_whatever_the_case_or_spacing():
    with context.sensitive_scope(["Zebra-striped   rash on my LEFT elbow"]):
        assert redact(f"saw {SENTINEL} today") == "saw [redacted] today"
        assert redact("saw zebra-striped rash on my left\nelbow") == "saw [redacted]"
    with context.sensitive_scope(["rash on my left elbow, itching badly at night"]):
        assert redact("quote: itching badly at night") == "quote: [redacted]"


def test_a_quoted_part_of_the_text_is_redacted(caplog):
    # What failed first: an error message quoting only part of what the worker typed.
    with context.sensitive_scope([f"has {SENTINEL}, since morning"]):
        assert redact(f"could not assess: {SENTINEL}") == "could not assess: [redacted]"
        assert redact("since morning she was fine") == "[redacted] she was fine"
        assert redact("rash on my left elbow") == "[redacted]"


def test_short_strings_are_not_registered():
    with context.sensitive_scope(["pain", "fever"]):
        assert redact("pain and fever are common") == "pain and fever are common"


def test_known_limit_single_words_are_not_recognised():
    """Documented in security/context.py: one or two short words cut out of a longer text pass."""
    with context.sensitive_scope(["severe abdominal cramps since yesterday"]):
        assert redact("saw cramps") == "saw cramps"
        assert redact("severe abdominal cramps") == "[redacted]"


def test_devanagari_text_is_redacted_as_words():
    text = "मुझे छाती में बहुत तेज दर्द हो रहा है"
    with context.sensitive_scope([text]):
        assert redact(f"input: {text}") == "input: [redacted]"
        assert redact("छाती में बहुत तेज") == "[redacted]"


@pytest.mark.parametrize(
    "text",
    [
        "ABHA 12-3456-7890-1234 linked",
        "number 12345678901234 stored",
        "call 9876543210 now",
        "call +91 9876543210 now",
        "Aadhaar 1234 5678 9012",
        "mail ramesh.kumar@example.org please",
        f"at {LAT}, {LON}",
    ],
)
def test_identifying_patterns_are_removed_without_being_registered(text):
    cleaned = redact(text)
    assert "[redacted]" in cleaned
    for digits in ("1234567890", "9876543210", "ramesh", LAT, LON, "5678 9012"):
        assert digits not in cleaned


def test_ordinary_log_numbers_survive():
    line = "Job finished in 12.4s, size 1048576 bytes, id 0a7802c5b96d4b5e9f3a1c2d4e6f8a0b, logprob -0.312"
    assert redact(line) == line


def test_structured_fields_are_allowlisted(caplog):
    logging.getLogger("healstation").info(
        "event",
        extra={
            "hs": {"kind": "image", "size_bytes": 12, "symptoms": "chest pain", "reason_code": SENTINEL, "stage": "a b"}
        },
    )
    assert caplog.records[-1].hs == {"kind": "image", "size_bytes": 12}


def test_formatters_output_only_safe_fields():
    logger = logging.getLogger("healstation.test")
    entry = logger.makeRecord(
        "healstation.test",
        logging.INFO,
        __file__,
        1,
        "done %s",
        (SENTINEL,),
        None,
        extra={"hs": {"kind": "pdf", "name": "x"}},
    )
    with context.sensitive_scope([SENTINEL]):
        entry = logger.makeRecord(
            "healstation.test", logging.INFO, __file__, 1, "done %s", (SENTINEL,), None, extra={"hs": {"kind": "pdf"}}
        )
        text = HygieneFormatter("%(message)s %(request_id)s").format(entry)
        as_json = json.loads(JsonFormatter().format(entry))
    assert text.startswith("done [redacted]") and "kind=pdf" in text
    assert as_json["message"] == "done [redacted]" and as_json["kind"] == "pdf" and "request_id" in as_json
    assert SENTINEL not in json.dumps(as_json)


# ── access log: no query strings (needs a real server) ─────────────────────────────


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def test_access_log_has_no_query_string(caplog):
    port = _free_port()
    config = uvicorn.Config(api.app, host="127.0.0.1", port=port, log_config=None, log_level="info", lifespan="off")
    server = uvicorn.Server(config)
    server.install_signal_handlers = lambda: None
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.05)
        assert server.started
        response = httpx.get(f"http://127.0.0.1:{port}/api/emergency-triage/quick", params={"symptoms": SENTINEL})
        assert response.status_code == 200
    finally:
        server.should_exit = True
        thread.join(timeout=10)
    access = [entry for entry in caplog.records if entry.name == "uvicorn.access"]
    assert access, "uvicorn wrote no access line"
    assert all("?" not in entry.getMessage() for entry in access)
    assert any("/api/emergency-triage/quick" in entry.getMessage() for entry in access)
    _assert_clean(caplog, SENTINEL, "symptoms=")
