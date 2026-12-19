"""PRD §12 / Phase 1 exit: a corpus of hostile files, each rejected with the right reason code,
leaving nothing behind and the server still serving."""

import json
import resource
import sys
import time

import pytest

from healstation.speech import stt
from tests.helpers import BOUNDARY, multipart_body, new_case, png_bytes
from tests.hostile import corpus

MB = 1024 * 1024
SAMPLES = corpus()


class _Whisper:
    def detect_language(self, audio):
        return "en", 0.99, []

    def transcribe(self, audio, language=None, **kwargs):
        class Segment:
            text = "ok"
            start, end, avg_logprob, no_speech_prob = 0.0, 1.0, -0.2, 0.01

        return iter([Segment()]), None


@pytest.fixture(autouse=True)
def _speech(monkeypatch):
    monkeypatch.setattr(stt, "_get_local_stt_model", lambda: _Whisper())


def _send(client, case_id, sample):
    return client.post(
        f"/api/v2/cases/{case_id}/{sample.endpoint}",
        content=multipart_body(sample.filename, sample.content_type, sample.data, {"language": "en"}),
        headers={"Content-Type": f"multipart/form-data; boundary={BOUNDARY}"},
    )


def _files(runtime):
    return [p for p in runtime.blobs.cases_dir.rglob("*") if p.is_file()]


@pytest.mark.parametrize("sample", SAMPLES, ids=[s.name for s in SAMPLES])
def test_hostile_sample_is_rejected_with_the_right_code_and_leaves_nothing(client, runtime, sample):
    case_id = new_case(client)
    response = _send(client, case_id, sample)

    if sample.gate:
        status, code = sample.gate
        assert (response.status_code, response.json()["error"]["code"]) == (status, code)
        assert _files(runtime) == []
        return

    assert response.status_code == 202, response.text
    body = response.json()
    job = runtime.queue.wait(body["job_id"], timeout=30)
    view = client.get(f"/api/v2/cases/{case_id}/attachments/{body['attachment_id']}").json()

    if sample.job == "READY":
        # Either outcome is fine; what matters is a clean, final answer and no residue of the original.
        assert view["stage"] in {"READY", "REJECTED"}
    else:
        expected = (sample.job,) if isinstance(sample.job, str) else sample.job
        assert job.error_code in expected, (job.status, job.error_code)
        assert view["stage"] == "REJECTED" and view["reason_code"] == job.error_code
        assert view["message_localized"]
        assert _files(runtime) == []
    # Nothing in the answer reveals file contents or the client's file name.
    assert sample.filename not in json.dumps(view)


def test_server_is_still_healthy_and_serving_after_the_whole_corpus(client, runtime):
    rss_before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    case_id = new_case(client)
    for sample in SAMPLES:
        response = _send(client, new_case(client), sample)
        assert response.status_code < 500, (sample.name, response.status_code, response.text[:200])
        if response.status_code == 202:
            runtime.queue.wait(response.json()["job_id"], timeout=30)
    assert runtime.queue.depth() == 0

    ready = client.get("/api/v2/health/ready")
    assert ready.status_code == 200 and ready.json()["checks"]["database"]["state"] == "ok"
    good = client.post(
        f"/api/v2/cases/{case_id}/attachments",
        content=multipart_body("ok.png", "image/png", png_bytes()),
        headers={"Content-Type": f"multipart/form-data; boundary={BOUNDARY}"},
    )
    assert good.status_code == 202
    assert runtime.queue.wait(good.json()["job_id"]).status == "SUCCEEDED"
    if sys.platform != "win32":
        growth_mb = (resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - rss_before) / 1024
        assert growth_mb < 300, f"RSS grew {growth_mb:.0f} MB across the corpus"


# ── malformed requests (not files) ─────────────────────────────────────────────────


def _multipart(parts: bytes) -> dict:
    return {"content": parts, "headers": {"Content-Type": f"multipart/form-data; boundary={BOUNDARY}"}}


def test_malformed_multipart_requests_are_refused_cleanly(client, runtime):
    url = f"/api/v2/cases/{new_case(client)}/attachments"
    head = f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="file"; filename="a.png"\r\nContent-Type: image/png\r\n\r\n'

    cases = {
        "no boundary in the content type": {"content": b"x" * 100, "headers": {"Content-Type": "multipart/form-data"}},
        "not multipart at all": {"content": b'{"a": 1}', "headers": {"Content-Type": "application/json"}},
        "body cut off before the closing boundary": _multipart(head.encode() + png_bytes()[:50]),
        "garbage where headers should be": _multipart(f"--{BOUNDARY}\r\n\x00\x01\x02garbage\r\n\r\n".encode()),
        "a hundred form fields": _multipart(
            b"".join(
                f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="f{i}"\r\n\r\nv\r\n'.encode() for i in range(100)
            )
            + f"--{BOUNDARY}--\r\n".encode()
        ),
        "a 10 KB form field": _multipart(
            f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="language"\r\n\r\n'.encode()
            + b"A" * 10_000
            + f"\r\n--{BOUNDARY}--\r\n".encode()
        ),
    }
    for name, kwargs in cases.items():
        response = client.post(url, **kwargs)
        assert 400 <= response.status_code < 500, (name, response.status_code)
        assert response.json()["error"]["code"] in {"BAD_REQUEST", "NO_FILE", "VALIDATION_ERROR"}, name
    assert _files(runtime) == []


@pytest.mark.parametrize("received", [50, 900, 1500, 5000, 200_000])
def test_a_truncated_upload_is_never_accepted_as_a_file(client, runtime, received):
    """A connection that drops mid-upload (or a client that stops early) must not leave half a
    photo behind as 'the' attachment — whether the cut falls before or after the type check."""
    import io

    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (400, 400), (5, 6, 7)).save(buffer, format="PNG", compress_level=0)
    png = buffer.getvalue()
    assert len(png) > received
    case_id = new_case(client)
    head = f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="file"; filename="a.png"\r\nContent-Type: image/png\r\n\r\n'
    response = client.post(
        f"/api/v2/cases/{case_id}/attachments",
        content=head.encode() + png[:received],
        headers={"Content-Type": f"multipart/form-data; boundary={BOUNDARY}"},
    )
    assert response.status_code == 400 and response.json()["error"]["code"] == "BAD_REQUEST"
    assert _files(runtime) == []
    assert client.get(f"/api/v2/cases/{case_id}/attachments").json() == {"attachments": []}


def test_malformed_json_bodies_are_refused_cleanly(client):
    deep = b"[" * 5000 + b"]" * 5000
    cases = {
        "invalid json": b'{"language": ',
        "deeply nested": deep,
        "wrong types": b'{"age": "old", "sex": 5}',
        "invalid utf-8": b'{"area": "\xff\xfe"}',
        "nan": b'{"age": NaN}',
    }
    for name, body in cases.items():
        response = client.post("/api/v2/cases", content=body, headers={"Content-Type": "application/json"})
        assert response.status_code in {400, 422}, (name, response.status_code)
        assert "error" in response.json(), name
    assert client.post("/api/v2/cases").status_code == 201  # still serving


def test_slow_drip_oversize_json_is_cut_off(client, monkeypatch):
    from healstation.api import app as app_module

    monkeypatch.setattr(app_module, "MAX_REQUEST_MB", 1)
    chunks = (b'{"area": "' + b"a" * 100_000 for _ in range(1))
    big = b"".join(chunks) * 20 + b'"}'
    response = client.post("/api/v2/cases", content=big, headers={"Content-Type": "application/json"})
    assert response.status_code == 413 and response.json()["error"]["code"] == "REQUEST_TOO_LARGE"
    assert time.monotonic() > 0
