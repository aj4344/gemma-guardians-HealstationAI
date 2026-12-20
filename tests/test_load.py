"""Phase 1 exit: twice the PHC-hub load plus hostile files, against a real server, with no crash,
no 5xx other than refusals that say when to retry, memory in budget, and the fast path still fast."""

import importlib.util
import resource
import socket
import sys
import threading
import time
from pathlib import Path

import pytest
import uvicorn

import api
from healstation.consent.notice import NOTICE_VERSION
from healstation.speech import response_audio, stt
from healstation.triage import model_client

SPEC = importlib.util.spec_from_file_location(
    "load_test", Path(__file__).resolve().parent.parent / "scripts" / "load_test.py"
)
load_test = importlib.util.module_from_spec(SPEC)
sys.modules["load_test"] = load_test
SPEC.loader.exec_module(load_test)


class _Whisper:
    def detect_language(self, audio):
        return "en", 0.99, []

    def transcribe(self, audio, language=None, **kwargs):
        time.sleep(0.05)

        class Segment:
            text = "fever and cough"
            start, end, avg_logprob, no_speech_prob = 0.0, 1.0, -0.2, 0.01

        return iter([Segment()]), None


@pytest.fixture
def server(runtime, monkeypatch):
    """A real uvicorn server on a free port, with a model that takes 150 ms like a loaded laptop."""
    monkeypatch.setattr(response_audio, "LOCAL_TTS_ENABLED", False)
    monkeypatch.setattr(stt, "_get_local_stt_model", lambda: _Whisper())

    def slow_model(*args, **kwargs):
        time.sleep(0.15)
        return None

    monkeypatch.setattr(model_client, "run_local_gemma_triage", slow_model)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    config = uvicorn.Config(api.app, host="127.0.0.1", port=port, log_config=None, log_level="warning", lifespan="off")
    instance = uvicorn.Server(config)
    instance.install_signal_handlers = lambda: None
    thread = threading.Thread(target=instance.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not instance.started and time.monotonic() < deadline:
        time.sleep(0.05)
    assert instance.started
    yield f"http://127.0.0.1:{port}"
    instance.should_exit = True
    thread.join(timeout=15)


@pytest.mark.skipif(sys.platform == "win32", reason="ru_maxrss is Unix-only")
def test_twice_hub_load_with_hostile_files(server, runtime):
    import httpx

    rss_before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    report = load_test.run(server, clients=20, seconds=8)  # 2 x the 10 tablets of a PHC hub
    print("\n" + load_test.summarize(report))

    total = sum(report.statuses.values())
    assert total > 200, f"only {total} requests were made; the scenario did not run"
    assert report.errors == [], report.errors[:5]
    assert report.unacceptable == [], report.unacceptable[:5]  # no 500/502/503/504
    assert report.missing_retry_after == 0
    assert report.statuses[201] > 20 and report.statuses[202] > 5
    # At twice the hub's load the queue was full for most of the run: back-pressure engaged, and
    # every refusal said when to retry (checked above). Rejection of the hostile files themselves
    # is covered, one by one, in test_hostile_corpus.py.
    assert report.statuses[429] > 0
    assert len(report.latencies["upload_hostile"]) > 0

    # RES-01: the safety rules answer quickly even while jobs queue behind a busy model.
    assert report.percentile("assess", 50) < 0.5
    assert report.percentile("assess", 95) < 1.5, report.percentile("assess", 95)

    # The system recovers: queue drains, readiness is fine, the next patient is served.
    deadline = time.monotonic() + 30
    while runtime.queue.depth() and time.monotonic() < deadline:
        time.sleep(0.1)
    assert runtime.queue.depth() == 0
    ready = httpx.get(f"{server}/api/v2/health/ready", timeout=10)
    assert ready.status_code == 200 and ready.json()["checks"]["database"]["state"] == "ok"
    case = httpx.post(f"{server}/api/v2/cases", timeout=10)
    assert case.status_code == 201

    # RES-05: no unbounded growth. (Server and 20 clients share this process, so the budget is generous.)
    growth_mb = (resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - rss_before) / 1024
    assert growth_mb < 400, f"RSS grew {growth_mb:.0f} MB"

    # Everything that was erased is gone from disk; nothing but live cases' files remains.
    erased = runtime.cases.erased_case_ids()
    for case_id in list(erased)[:50]:
        assert not runtime.blobs.case_dir(case_id).exists()


def test_burst_of_assessments_is_refused_with_retry_after_while_the_fast_path_answers(server, runtime):
    """Sixty clients all start a full assessment while the model is slow: the queue (20) fills,
    the rest are told to retry, and every refusal still carries the emergency fast path."""
    from concurrent.futures import ThreadPoolExecutor

    import httpx

    runtime.settings.timeout_llm_s = 30
    case_id = httpx.post(f"{server}/api/v2/cases", timeout=10).json()["case_id"]
    httpx.post(
        f"{server}/api/v2/cases/{case_id}/consent",
        json={"method": "verbal_recorded", "notice_version": NOTICE_VERSION},
        timeout=10,
    ).raise_for_status()

    def assess(i):
        started = time.perf_counter()
        response = httpx.post(
            f"{server}/api/v2/cases/{case_id}/assess",
            json={"symptoms_confirmed": "Crushing chest pain and sweating" if i % 2 else "Cough for two days"},
            timeout=30,
        )
        return response, time.perf_counter() - started

    peak = {"depth": 0}
    sampling = threading.Event()

    def sample_depth():
        while not sampling.is_set():
            peak["depth"] = max(peak["depth"], runtime.queue.depth())
            time.sleep(0.005)

    sampler = threading.Thread(target=sample_depth, daemon=True)
    sampler.start()
    with ThreadPoolExecutor(max_workers=60) as pool:
        results = list(pool.map(assess, range(60)))
    sampling.set()
    sampler.join(timeout=2)

    codes = [r.status_code for r, _ in results]
    assert set(codes) <= {200, 429}, set(codes)
    # Jobs finish while the burst is still arriving, so more than 20 may be accepted over time;
    # what must hold is that never more than 20 are in the queue at once.
    assert peak["depth"] <= runtime.settings.max_queue_depth, peak
    assert codes.count(429) >= 20 and codes.count(200) >= runtime.settings.max_queue_depth
    for response, _elapsed in results:
        if response.status_code == 429:
            assert int(response.headers["retry-after"]) >= 1
            assert response.json()["fast_path"] is not None
    emergencies = [r for r, _ in results if b"Crushing" in r.request.content]
    assert emergencies and all(r.json()["fast_path"]["urgency"] == "high" for r in emergencies)
    assert max(elapsed for _r, elapsed in results) < 5  # nobody waited behind the queue
