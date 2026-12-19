"""ING-09, PRIV-02, PRIV-03: expiry, crash recovery and the sweeper."""

import os
import time
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

import api
from healstation.ingest import service as ingest
from healstation.runtime import Runtime
from healstation.settings import Settings
from healstation.store import retention
from healstation.store.cases import new_id
from healstation.store.crypto import new_key
from healstation.store.models import Attachment, Case, utcnow
from tests.helpers import new_case, png_bytes, upload

SENTINEL = "zebra-striped rash village"


class Clock:
    def __init__(self):
        self.now = utcnow()

    def __call__(self):
        return self.now

    def advance(self, **delta):
        self.now += timedelta(**delta)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def timed_runtime(tmp_path, clock):
    settings = Settings(data_dir=tmp_path / "data", kek_use_keyring=False, kek_auto_create=False)
    rt = Runtime(settings, kek=new_key(), clock=clock)
    rt.start()
    api.app.state.runtime = rt
    yield rt
    rt.stop()
    api.app.state.runtime = None


def _files(rt):
    return [p for p in rt.blobs.cases_dir.rglob("*") if p.is_file()]


def test_expired_cases_are_erased_with_everything_in_them(timed_runtime, clock):
    rt = timed_runtime
    client = TestClient(api.app)
    rt.attachments.on_quarantined = None
    case_id = client.post("/api/v2/cases", json={"area": SENTINEL}).json()["case_id"]
    assert upload(client, case_id, png_bytes()).status_code == 202
    assert len(_files(rt)) == 1

    clock.advance(days=rt.settings.case_retention_days - 1)
    assert rt.sweeper.sweep()["cases_erased"] == 0
    assert client.get(f"/api/v2/cases/{case_id}").status_code == 200

    clock.advance(days=2)
    assert rt.sweeper.sweep()["cases_erased"] == 1
    assert client.get(f"/api/v2/cases/{case_id}").status_code == 404
    assert _files(rt) == [] and not rt.blobs.case_dir(case_id).exists()
    with rt.db.session() as session:
        tombstone = session.get(Case, case_id)
        assert tombstone.status == "erased" and tombstone.area_enc is None and tombstone.pseudonym is None
        assert session.query(Attachment).count() == 0
    rt.db.dispose()
    assert SENTINEL.encode() not in rt.db.path.read_bytes()


def test_retention_follows_deployment_mode():
    assert Settings(deployment_mode="single").case_retention_days == 7
    # Mode B keeps cases for 30 days by default (decision D6); config.py derives it from the mode.
    import config

    assert config.CASE_RETENTION_DAYS == (30 if config.IS_HUB else 7)


def test_partial_upload_left_by_a_crash_is_removed_at_restart(tmp_path):
    settings = Settings(data_dir=tmp_path / "data", kek_use_keyring=False, kek_auto_create=False)
    kek = new_key()
    first = Runtime(settings, kek=kek)
    first.start()
    case = first.cases.create()
    sink = first.attachments.sink(case.id, "attachment", None)
    sink.begin(png_bytes(), "x.png", "image/png")  # row + partial blob exist...
    sink.write(png_bytes())
    partials = [p for p in _files(first) if p.name.endswith(".part")]
    assert len(partials) == 1
    first.db.dispose()  # ...and the process dies here: no abort(), no finish()

    restarted = Runtime(settings, kek=kek)
    restarted.start()
    try:
        assert _files(restarted) == []
        with restarted.db.session() as session:
            assert session.query(Attachment).count() == 0
    finally:
        restarted.stop()


def test_orphan_blobs_and_unknown_case_directories_are_removed(timed_runtime):
    rt = timed_runtime
    case = rt.cases.create()
    key = rt.cases.key(case.id)
    orphan = new_id()
    rt.blobs.write_bytes(case.id, orphan, key, b"left behind by a failed job")
    ghost_case = new_id()
    rt.blobs.write_bytes(ghost_case, new_id(), new_key(), b"case that never existed")

    # A directory for a case that is not open can only be garbage: gone at once.
    assert rt.sweeper.sweep()["files_removed"] == 1
    assert not rt.blobs.case_dir(ghost_case).exists()
    # A fresh unreferenced blob in an open case may still be being written: left alone...
    assert len(_files(rt)) == 1
    # ...and removed once it has been stale for a while.
    old = time.time() - retention.STALE_FILE_SECONDS - 60
    for path in _files(rt):
        os.utime(path, (old, old))
    rt.sweeper.sweep()
    assert _files(rt) == []


def test_referenced_blobs_survive_the_sweep(timed_runtime):
    rt = timed_runtime
    rt.attachments.on_quarantined = None
    client = TestClient(api.app)
    case_id = new_case(client)
    assert upload(client, case_id, png_bytes()).status_code == 202
    old = time.time() - retention.STALE_FILE_SECONDS - 60
    for path in _files(rt):
        os.utime(path, (old, old))
    rt.sweeper.sweep()
    assert len(_files(rt)) == 1  # the quarantined upload is still referenced


def test_a_slow_upload_is_not_mistaken_for_an_abandoned_one(timed_runtime, clock):
    rt = timed_runtime
    case = rt.cases.create()
    sink = rt.attachments.sink(case.id, "attachment", None)
    sink.begin(png_bytes(), "x.png", "image/png")
    sink.write(png_bytes())  # still streaming: its .part file is being written

    clock.advance(seconds=retention.STALE_FILE_SECONDS + 120)  # longer than a stalled file is tolerated
    rt.sweeper.sweep()
    with rt.db.session() as session:
        assert session.query(Attachment).filter_by(stage=ingest.RECEIVING).count() == 1
    assert len(_files(rt)) == 1

    clock.advance(seconds=retention.STALE_UPLOAD_SECONDS)  # but not forever
    rt.sweeper.sweep()
    with rt.db.session() as session:
        assert session.query(Attachment).count() == 0
    sink.abort()


def test_quarantined_uploads_wait_for_a_free_queue_then_start(timed_runtime):
    rt = timed_runtime
    client = TestClient(api.app)
    case_id = new_case(client)
    # The queue fills between the upload's capacity check and its dispatch: the upload
    # is accepted and waits, still QUARANTINED, with no job.
    rt.attachments.on_quarantined = lambda attachment: None
    body = upload(client, case_id, png_bytes()).json()
    assert body["stage"] == "QUARANTINED" and body["job_id"] is None

    rt.attachments.on_quarantined = rt.dispatch_attachment
    rt.queue.max_depth = 0
    assert rt.sweeper.redispatch() == 0  # still full: nothing starts, nothing is lost
    rt.queue.max_depth = 20
    assert rt.sweeper.redispatch() == 1
    attachment = rt.attachments.get(case_id, body["attachment_id"])
    assert attachment.job_id and rt.queue.wait(attachment.job_id).status == "SUCCEEDED"


def test_finished_jobs_are_pruned_after_a_day(timed_runtime, clock):
    rt = timed_runtime
    client = TestClient(api.app)
    case_id = new_case(client)
    job_id = client.post(f"/api/v2/cases/{case_id}/assess", json={"symptoms_confirmed": "chest pain"}).json()["job_id"]
    rt.queue.wait(job_id)
    assert rt.sweeper.sweep()["jobs_pruned"] == 0
    clock.advance(days=2)
    # The case itself is still within its retention window, only its finished job goes.
    rt.settings.case_retention_days = 30
    assert rt.sweeper.sweep()["jobs_pruned"] == 1
    assert rt.queue.get(job_id) is None


def test_sweeper_runs_the_audio_clean_up(timed_runtime):
    calls = []
    timed_runtime.sweeper.audio_cleanup = lambda: calls.append(1)
    timed_runtime.sweeper.sweep()
    assert calls == [1]
