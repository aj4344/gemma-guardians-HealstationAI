"""OPS-05: metrics that cannot carry patient data, and who may read them."""

import re

import pytest
from fastapi.testclient import TestClient

import api
from healstation.observability import metrics as metrics_module
from healstation.observability.metrics import OTHER, SPECS, Metrics
from tests.helpers import new_case, png_bytes, upload

SENTINEL = "zebra-crimson-tuesday-77"
SENTENCE = f"{SENTINEL} chest pain since morning near village {SENTINEL}"
# name{labels} value — the Prometheus text exposition grammar for the lines we emit
SAMPLE = re.compile(r"^([a-zA-Z_:][a-zA-Z0-9_:]*)(?:\{([^}]*)\})? (-?[0-9.]+(?:e[+-]?[0-9]+)?)$")
LABEL = re.compile(r'([a-zA-Z_][a-zA-Z0-9_]*)="([^"\\]*)"')


def _samples(text):
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        found = SAMPLE.fullmatch(line)
        assert found, f"not a valid sample line: {line!r}"
        yield found.group(1), dict(LABEL.findall(found.group(2) or "")), float(found.group(3))


def _scrape(client):
    reply = client.get("/api/v2/metrics")
    assert reply.status_code == 200, reply.text
    return reply.text


# ── the registry ─────────────────────────────────────────────────────────────
def test_a_value_outside_the_vocabulary_is_recorded_as_other_never_as_itself():
    m = Metrics()
    m.count("healstation_upload_rejections_total", kind=SENTENCE, reason_code=SENTENCE)
    m.count("healstation_jobs_finished_total", job_type="assess", status=SENTENCE)
    m.count("healstation_http_requests_total", method=SENTENCE, status_class="9xx")
    text = m.render()
    assert SENTINEL not in text
    assert 'kind="other",reason_code="other"' in text
    assert 'job_type="assess",status="other"' in text
    assert 'method="other",status_class="other"' in text


def test_every_metric_is_declared_with_closed_vocabularies():
    for name, spec in SPECS.items():
        assert name.startswith("healstation_")
        for label in spec.labels:
            assert spec.allowed(label), (name, label)  # an empty vocabulary would make the label useless


def test_histogram_buckets_are_cumulative_and_end_at_the_total():
    m = Metrics()
    for seconds in (0.05, 0.4, 3, 700):
        m.observe("healstation_job_duration_seconds", seconds, job_type="assess")
    counts = {
        labels["le"]: value
        for name, labels, value in _samples(m.render())
        if name == "healstation_job_duration_seconds_bucket"
    }
    ordered = [counts[key] for key in ("0.1", "0.5", "1", "2", "5", "10", "30", "60", "120", "300", "600", "+Inf")]
    assert ordered == sorted(ordered) and ordered[0] == 1 and ordered[-1] == 4  # 700 s is only in +Inf


def test_a_label_that_is_not_a_short_token_never_reaches_the_output():
    # Belt and braces behind the vocabulary: even a gauge supplied by code must be a short token.
    with pytest.raises(ValueError):
        Metrics().render([("healstation_bad", "x", [({"state": SENTENCE}, 1)])])


def test_job_types_listed_for_metrics_are_the_ones_the_runtime_registers(runtime):
    assert metrics_module.JOB_TYPES == set(runtime.queue.specs)


# ── what the running service reports ─────────────────────────────────────────
def test_the_endpoint_serves_prometheus_text_with_the_expected_series(client, runtime):
    reply = client.get("/api/v2/metrics")
    assert reply.status_code == 200
    assert reply.headers["content-type"].startswith("text/plain; version=0.0.4")
    assert reply.headers["cache-control"] == "no-store"
    names = {name for name, _, _ in _samples(reply.text)}
    assert {
        "healstation_build_info",
        "healstation_ready",
        "healstation_queue_depth",
        "healstation_queue_limit",
        "healstation_model_state",
        "healstation_storage_remaining_bytes",
        "healstation_disk_free_bytes",
        "healstation_uptime_seconds",
    } <= names
    ready = {labels["status"]: value for name, labels, value in _samples(reply.text) if name == "healstation_ready"}
    assert sorted(ready.values()) == [0, 0, 1]  # exactly one state is current


def test_an_assessment_is_counted_timed_and_its_job_duration_recorded(client, runtime):
    case = new_case(client)
    body = client.post(f"/api/v2/cases/{case}/assess", json={"symptoms_confirmed": "fever for two days"}).json()
    runtime.queue.wait(body["job_id"], timeout=30)
    text = _scrape(client)
    rows = list(_samples(text))
    assert any(
        n == "healstation_jobs_finished_total" and ls == {"job_type": "assess", "status": "SUCCEEDED"} and v >= 1
        for n, ls, v in rows
    )
    assert any(n == "healstation_fast_path_seconds_count" and v >= 1 for n, _, v in rows)
    assert any(
        n == "healstation_job_duration_seconds_count" and ls == {"job_type": "assess"} and v >= 1 for n, ls, v in rows
    )
    assert any(
        n == "healstation_http_requests_total" and ls == {"method": "POST", "status_class": "2xx"} for n, ls, v in rows
    )


def test_a_refused_upload_is_counted_by_kind_and_reason_code(client, runtime):
    case = new_case(client)
    reply = upload(client, case, b"MZ\x90\x00 not a document", filename="report.pdf", content_type="application/pdf")
    assert reply.status_code >= 400
    rejected = [
        (ls, v) for n, ls, v in _samples(_scrape(client)) if n == "healstation_upload_rejections_total" and v >= 1
    ]
    assert rejected and all(ls["reason_code"] in {"UNSUPPORTED_TYPE", OTHER} for ls, _ in rejected)


def test_a_full_queue_is_counted(client, runtime):
    runtime.queue.max_depth = 0
    case = new_case(client)
    reply = client.post(f"/api/v2/cases/{case}/assess", json={"symptoms_confirmed": "fever"})
    assert reply.status_code == 429  # the queue is full, but the fast path still answered (RES-03) …
    assert "urgency" in reply.json()["fast_path"] and reply.json()["job_id"] is None
    assert any(
        n == "healstation_queue_full_total" and ls == {"job_type": "assess"} and v >= 1
        for n, ls, v in _samples(_scrape(client))
    )  # … and the refusal is visible to operators


# ── INV-4: patient content never appears ────────────────────────────────────
def test_patient_text_names_and_file_names_never_reach_the_metrics(client, runtime):
    case = new_case(client)
    body = client.post(f"/api/v2/cases/{case}/assess", json={"symptoms_confirmed": SENTENCE}).json()
    runtime.queue.wait(body["job_id"], timeout=30)
    upload(client, case, png_bytes(), filename=f"{SENTINEL}.png")
    upload(client, case, b"MZ not a pdf", filename=f"{SENTINEL}.pdf", content_type="application/pdf")
    client.get(f"/api/v2/cases/{case}/{SENTINEL}")  # an unknown path, with the sentinel in it
    text = _scrape(client)
    assert SENTINEL not in text and case not in text and body["job_id"] not in text
    # and every label value on every series is a short token from a closed set or a number
    for name, labels, _ in _samples(text):
        for key, value in labels.items():
            assert re.fullmatch(r"[A-Za-z0-9_.:+-]{1,48}", value), (name, key, value)


# ── who may read them ────────────────────────────────────────────────────────
def test_on_a_hub_an_administrator_may_read_them_and_a_clinical_user_may_not(hub, signin, anon):
    assert anon.get("/api/v2/metrics").status_code == 401
    assert signin("worker").get("/api/v2/metrics").status_code == 403
    assert signin("officer1", "medical_officer").get("/api/v2/metrics").status_code == 403
    assert signin("boss", "admin").get("/api/v2/metrics").status_code == 200


def test_a_scraper_on_the_machine_itself_may_read_them_without_signing_in(hub):
    local = TestClient(api.app, client=("127.0.0.1", 50000))
    assert local.get("/api/v2/metrics").status_code == 200
    local6 = TestClient(api.app, client=("::1", 50000))
    assert local6.get("/api/v2/metrics").status_code == 200


@pytest.mark.parametrize(
    "header", ["X-Forwarded-For", "X-Forwarded-Proto", "X-Forwarded-Host", "X-Real-IP", "Forwarded"]
)
def test_a_request_that_came_through_the_proxy_is_not_a_local_scraper(hub, header):
    # The proxy runs on this machine, so its connections come from loopback; what gives it away is what it adds.
    via_proxy = TestClient(api.app, client=("127.0.0.1", 50000), headers={header: "10.0.0.7"})
    assert via_proxy.get("/api/v2/metrics").status_code == 401


def test_a_remote_address_is_never_a_local_scraper(hub):
    remote = TestClient(api.app, client=("192.168.1.20", 50000))
    assert remote.get("/api/v2/metrics").status_code == 401


def test_loopback_access_opens_only_the_metrics_endpoint(hub):
    local = TestClient(api.app, client=("127.0.0.1", 50000))
    for path in ("/api/v2/admin/users", "/api/v2/admin/audit", "/api/v2/cases", "/api/v2/quality/fairness"):
        assert local.get(path).status_code == 401, path
