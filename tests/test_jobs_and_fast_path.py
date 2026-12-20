"""RES-01..05: emergency fast path, job queue, back-pressure, deadlines, recovery."""

import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

import api
from healstation.jobs import queue as queue_module
from healstation.jobs.queue import FAILED, JobCancelled, JobError, JobQueue, JobSpec, QueueFull
from healstation.speech import response_audio
from healstation.store.models import Job
from healstation.triage import fast_path, model_client
from tests.helpers import new_case


@pytest.fixture(autouse=True)
def _no_tts(monkeypatch):
    monkeypatch.setattr(response_audio, "LOCAL_TTS_ENABLED", False)


@pytest.fixture
def busy_model(monkeypatch):
    """A model that blocks until released, like Gemma on a slow CPU."""
    release = threading.Event()
    calls = []

    def _blocking(*args, **kwargs):
        calls.append(kwargs.get("timeout"))
        release.wait(30)
        return None

    monkeypatch.setattr(model_client, "run_local_gemma_triage", _blocking)
    yield calls
    release.set()


def _assess(client, case_id, text, **extra):
    return client.post(f"/api/v2/cases/{case_id}/assess", json={"symptoms_confirmed": text, **extra})


def test_fast_path_flags_emergencies_without_the_model(client, runtime, monkeypatch):
    monkeypatch.setattr(model_client, "run_local_gemma_triage", lambda *a, **k: pytest.fail("model called"))
    case_id = new_case(client)
    response = _assess(client, case_id, "Crushing chest pain and sweating for 20 minutes", language="hi")
    assert response.status_code == 200
    body = response.json()
    assert body["fast_path"]["urgency"] == "high"
    assert body["fast_path"]["rules_fired"] == ["red_flag_guardrail"]
    assert body["fast_path"]["emergency_action_block"]["call_ambulance"] is True
    assert any("ऀ" <= ch <= "ॿ" for ch in body["fast_path"]["reasons"][0]["text"])
    assert body["fast_path"]["reasons"][0]["sources"] == ["typed"]

    job = runtime.queue.wait(body["job_id"])
    assert job.status == "SUCCEEDED"
    result = client.get(f"/api/v2/jobs/{body['job_id']}").json()["result"]
    assert result["urgency"] == "high" and result["triage_source"] == "red_flag_guardrail"
    assert result["versions"]["rules"]["red_flags"] == "red-flags-v4"


def test_no_rule_fired_is_never_reported_as_low(client):
    case_id = new_case(client)
    fast = _assess(client, case_id, "Mild headache for two days").json()["fast_path"]
    assert fast["urgency"] is None
    assert fast["status"] == "no_emergency_rule_triggered"
    assert "low" not in fast["message_localized"].lower().replace("low urgency", "")


def test_critical_vitals_raise_urgency_even_if_the_model_says_low(client, runtime, monkeypatch):
    monkeypatch.setattr(
        model_client,
        "run_local_gemma_triage",
        lambda *a, **k: {
            "urgency": "low",
            "reasons": ["Mild"],
            "actions": ["Rest"],
            "specialist": "general",
            "confidence": 0.99,
            "doctor_response": "LOW",
        },
    )
    case_id = new_case(client)
    body = _assess(client, case_id, "Feeling tired", vitals={"spo2": 81, "respiratory_rate": 34}).json()
    assert body["fast_path"]["urgency"] == "high"
    assert body["fast_path"]["rules_fired"] == ["critical_vitals"]
    assert len(body["fast_path"]["reasons"]) == 2
    job = runtime.queue.wait(body["job_id"])
    result = runtime.queue.result(job)
    assert result["urgency"] == "high"
    assert result["fast_path_urgency"] == "high"


@pytest.mark.parametrize("levels", [(None, "low"), ("high", "low"), ("medium", None), ("high", "medium", "low")])
def test_max_urgency_never_lowers(levels):
    best = fast_path.max_urgency(*levels)
    for level in levels:
        assert fast_path.URGENCY_RANK[best] >= fast_path.URGENCY_RANK[level]


def test_fast_path_stays_fast_while_the_model_is_busy(client, runtime, busy_model):
    case_id = new_case(client)
    for _ in range(runtime.settings.max_queue_depth):
        assert _assess(client, case_id, "Cough and mild fever").status_code == 200
    assert runtime.queue.depth() == runtime.settings.max_queue_depth

    timings = []
    for _ in range(40):
        start = time.perf_counter()
        response = _assess(client, case_id, "Sudden weakness on one side and slurred speech")
        timings.append(time.perf_counter() - start)
        assert response.status_code == 429
        assert response.json()["fast_path"]["urgency"] == "high"
    timings.sort()
    assert timings[int(len(timings) * 0.95)] < 0.3, f"p95 {timings[int(len(timings) * 0.95)]:.3f}s"


def test_back_pressure_with_25_concurrent_assessments(runtime, busy_model):
    client = TestClient(api.app)
    case_id = new_case(client)
    with ThreadPoolExecutor(max_workers=25) as pool:
        responses = list(pool.map(lambda i: _assess(client, case_id, f"Cough for {i + 2} days"), range(25)))
    statuses = sorted(r.status_code for r in responses)
    assert statuses.count(200) == 20 and statuses.count(429) == 5
    for refused in (r for r in responses if r.status_code == 429):
        body = refused.json()
        assert body["error"]["code"] == "QUEUE_FULL" and body["error"]["retryable"] is True
        assert int(refused.headers["retry-after"]) == body["error"]["retry_after_s"] >= 5
        assert "fast_path" in body and body["job_id"] is None


def test_llm_timeout_ends_the_job_with_the_rules_based_result(client, runtime, busy_model):
    runtime.settings.timeout_llm_s = 1
    case_id = new_case(client)
    body = _assess(client, case_id, "Fever and body ache for three days").json()
    started = time.monotonic()
    job = runtime.queue.wait(body["job_id"], timeout=5)
    assert time.monotonic() - started < 3
    assert job.status == "TIMED_OUT" and job.error_code == "JOB_TIMED_OUT"
    view = client.get(f"/api/v2/jobs/{job.id}", headers={"Accept-Language": "hi"}).json()
    assert view["error"]["code"] == "JOB_TIMED_OUT" and "108" in view["error"]["message_localized"]
    assert view["result"]["partial"] is True
    assert view["result"]["triage_source"] in {"emergency_fallback", "unassessed"}
    assert view["result"]["urgency"] in {"low", "medium", "high"}
    assessment = client.get(f"/api/v2/cases/{case_id}/assessments").json()["assessments"][0]
    assert assessment["result"]["ended"] == "JOB_TIMED_OUT"
    assert busy_model and busy_model[0] <= 1.0


def test_interrupted_jobs_are_retried_once_then_failed(runtime):
    case = runtime.cases.create()
    sealer = runtime.cases.sealer(case.id)
    ran = []

    def _handler(ctx):
        ran.append(ctx.payload["n"])
        return {"ok": True}

    def _job(job_id, attempts):
        return Job(
            id=job_id,
            type="probe",
            resource="llm",
            case_id=case.id,
            status="RUNNING",
            attempts=attempts,
            max_attempts=2,
            timeout_s=10,
            payload_enc=sealer.seal_json("jobs.payload", job_id, {"n": attempts}),
        )

    with runtime.db.session() as session:
        session.add(_job("a" * 32, 1))  # killed during its first attempt
        session.add(_job("b" * 32, 2))  # killed during its retry
    restarted = JobQueue(runtime.cases, {"llm": 1}, max_depth=5)
    restarted.register("probe", JobSpec(resource="llm", handler=_handler, timeout_s=lambda p: 10))
    restarted.start()
    try:
        assert restarted.wait("a" * 32).status == "SUCCEEDED"
        failed = restarted.wait("b" * 32)
        assert failed.status == FAILED and failed.error_code == "JOB_INTERRUPTED"
        assert ran == [1]
    finally:
        restarted.stop()


def test_queue_full_is_raised_before_anything_is_stored(runtime):
    queue = JobQueue(runtime.cases, {"llm": 1}, max_depth=0)
    queue.register("probe", JobSpec(resource="llm", handler=lambda ctx: None, timeout_s=lambda p: 1))
    with pytest.raises(QueueFull) as full:
        queue.submit("probe", runtime.cases.create().id, {})
    assert 5 <= full.value.retry_after_s <= 300


def test_low_free_disk_refuses_uploads(client, runtime):
    from tests.helpers import png_bytes, upload

    runtime.settings.min_free_disk_bytes = 10**18
    response = upload(client, new_case(client), png_bytes())
    assert response.status_code == 507 and response.json()["error"]["code"] == "STORAGE_FULL"


def test_job_payloads_are_encrypted(client, runtime, busy_model):
    secret = "zebra-striped rash on my left elbow"
    case_id = new_case(client)
    _assess(client, case_id, secret)
    runtime.db.dispose()
    assert secret.encode() not in runtime.db.path.read_bytes()
    assert queue_module.TERMINAL >= {"SUCCEEDED", "FAILED"}


def test_a_finished_job_is_never_visible_before_its_failure_hook_ran(runtime):
    """Whoever sees FAILED must also see the hook's effects (e.g. the upload already rejected)."""
    case = runtime.cases.create()
    seen_while_hook_ran = []
    hook_may_finish = threading.Event()

    def hook(job, payload, code):
        seen_while_hook_ran.append(runtime.queue.get(job.id).status)
        hook_may_finish.wait(5)

    def handler(ctx):
        raise JobError("CORRUPT_FILE")

    queue = JobQueue(runtime.cases, {"llm": 1}, max_depth=5)
    queue.register("probe", JobSpec(resource="llm", handler=handler, timeout_s=lambda p: 10, on_failure=hook))
    queue.start()
    try:
        job_id = queue.submit("probe", case.id, {})
        deadline = time.monotonic() + 5
        while not seen_while_hook_ran and time.monotonic() < deadline:
            time.sleep(0.01)
        assert seen_while_hook_ran == ["RUNNING"]
        assert queue.get(job_id).status == "RUNNING"  # the hook is still working
        hook_may_finish.set()
        finished = queue.wait(job_id)
        assert finished.status == "FAILED" and finished.error_code == "CORRUPT_FILE"
    finally:
        hook_may_finish.set()
        queue.stop()


def test_the_first_outcome_wins_a_late_success_after_a_timeout_is_ignored(runtime):
    case = runtime.cases.create()
    release = threading.Event()
    hook_calls = []

    def handler(ctx):
        release.wait(10)
        return {"late": True}

    queue = JobQueue(runtime.cases, {"llm": 1}, max_depth=5)
    queue.register(
        "probe",
        JobSpec(
            resource="llm", handler=handler, timeout_s=lambda p: 0.5, on_failure=lambda *a: hook_calls.append(a[2])
        ),
    )
    queue.start()
    try:
        job_id = queue.submit("probe", case.id, {})
        assert queue.wait(job_id, timeout=5).status == "TIMED_OUT"
        release.set()  # the handler now finishes, too late
        time.sleep(0.4)
        final = queue.get(job_id)
        assert final.status == "TIMED_OUT" and final.error_code == "JOB_TIMED_OUT"
        assert queue.result(final) is None
        assert hook_calls == ["JOB_TIMED_OUT"]
        assert queue.depth() == 0
    finally:
        release.set()
        queue.stop()


def _wait_until(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def test_ending_a_visit_frees_the_slots_of_its_queued_and_running_jobs(runtime, caplog):
    """The leak the load test found: erase deleted the job rows, so their slots were never freed and
    the queue filled up for good."""
    case, other = runtime.cases.create(), runtime.cases.create()
    gate, started = threading.Event(), threading.Event()

    def handler(ctx):
        started.set()
        gate.wait(10)
        ctx.check()  # a running job of an erased case is told to stop
        return {"ok": True}

    queue = JobQueue(runtime.cases, {"llm": 1}, max_depth=5)
    queue.register("probe", JobSpec(resource="llm", handler=handler, timeout_s=lambda p: 20))
    runtime.cases.before_erase.append(queue.cancel_case)
    queue.start()
    try:
        queue.submit("probe", case.id, {})  # running (and blocked)
        assert started.wait(5)
        for _ in range(3):
            queue.submit("probe", case.id, {})  # queued behind it
        survivor = queue.submit("probe", other.id, {})
        assert queue.depth() == 5

        runtime.cases.erase(case.id)
        gate.set()
        assert _wait_until(lambda: queue.depth() == 0), f"depth stuck at {queue.depth()}"
        assert queue.wait(survivor).status == "SUCCEEDED"
        # The queue is genuinely usable again, not just reporting zero.
        for _ in range(5):
            queue.submit("probe", other.id, {})
    finally:
        gate.set()
        queue.stop()
    assert "Job failed" not in caplog.text


def test_a_job_whose_case_vanishes_mid_run_is_cancelled_quietly_not_failed(runtime, caplog):
    case = runtime.cases.create()
    gate, started = threading.Event(), threading.Event()

    def handler(ctx):
        started.set()
        gate.wait(10)
        raise RuntimeError("row vanished underneath me")  # what a handler sees when its case is gone

    queue = JobQueue(runtime.cases, {"llm": 1}, max_depth=5)
    queue.register("probe", JobSpec(resource="llm", handler=handler, timeout_s=lambda p: 20))
    queue.start()
    try:
        queue.submit("probe", case.id, {})
        assert started.wait(5)
        runtime.cases.erase(case.id)
        gate.set()
        assert _wait_until(lambda: queue.depth() == 0)
    finally:
        gate.set()
        queue.stop()
    assert "Job failed" not in caplog.text and "StaleDataError" not in caplog.text


def test_depth_always_returns_to_zero_whatever_happens_to_the_jobs(runtime):
    """Random mixes of finished, failed, timed-out and erased jobs never leave a slot behind."""
    import random

    rng = random.Random(11)
    outcomes = {"ok": lambda ctx: {"ok": 1}, "fail": None, "slow": None}

    def handler(ctx):
        kind = ctx.payload["kind"]
        if kind == "fail":
            raise JobError("CORRUPT_FILE")
        if kind == "slow":
            while not ctx.cancelled:
                time.sleep(0.01)
            raise JobCancelled()
        return {"ok": 1}

    queue = JobQueue(runtime.cases, {"llm": 2}, max_depth=1000)
    queue.register("probe", JobSpec(resource="llm", handler=handler, timeout_s=lambda p: 0.4))
    runtime.cases.before_erase.append(queue.cancel_case)
    queue.start()
    try:
        cases = [runtime.cases.create() for _ in range(8)]
        for _ in range(120):
            case = rng.choice(cases)
            queue.submit("probe", case.id, {"kind": rng.choice(list(outcomes))})
            if rng.random() < 0.08:
                runtime.cases.erase(case.id)
                cases[cases.index(case)] = runtime.cases.create()
        assert _wait_until(lambda: queue.depth() == 0, timeout=20), f"depth stuck at {queue.depth()}"
    finally:
        queue.stop()
