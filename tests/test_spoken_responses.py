"""TTS-02: a spoken reply is made in a private temporary directory, kept only sealed under the case's key, served
through the case alone, and gone after an hour or with the case. TTS-01 (server side): a device that speaks the reply
itself asks for no server audio, and none is made.
"""

import logging
import os
import wave
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select

from healstation.jobs import assessment
from healstation.speech import response_audio
from healstation.store.models import SpokenResponse
from tests.helpers import new_case, record_consent

MARKER = b"HEALSTATION-PCM-MARKER-"
SENTINEL = "zebra-striped rash on my left elbow"


def _wav(path: str, frames: bytes = MARKER * 400) -> None:
    with wave.open(path, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(16000)
        out.writeframes(frames)


@pytest.fixture
def engine(monkeypatch, tmp_path):
    """A stand-in for pyttsx3 that writes a real WAV, and records where and what it was asked to speak."""
    calls = []

    def fake(text, output_path, language="en"):
        calls.append({"text": text, "dir": os.path.dirname(output_path), "language": language})
        _wav(output_path)
        return output_path

    monkeypatch.setattr(response_audio, "LOCAL_TTS_ENABLED", True)
    monkeypatch.setattr(response_audio, "text_to_speech_for_api", fake)
    monkeypatch.setattr(response_audio, "AUDIO_OUTPUT_DIR", tmp_path / "plain-audio")
    monkeypatch.setattr(assessment, "_model_state", lambda: "offline")
    return calls


def _assess(client, runtime, **extra):
    case = new_case(client)
    body = client.post(f"/api/v2/cases/{case}/assess", json={"symptoms_confirmed": f"{SENTINEL} mild", **extra}).json()
    runtime.queue.wait(body["job_id"], timeout=30)
    return case, body["assessment_id"], client.get(f"/api/v2/jobs/{body['job_id']}").json()["result"]


def _speech(case, aid):
    return f"/api/v2/cases/{case}/assessments/{aid}/speech"


def _all_bytes(root: Path) -> bytes:
    return b"".join(path.read_bytes() for path in root.rglob("*") if path.is_file())


# ── making the audio ─────────────────────────────────────────────────────────────


def test_the_engine_writes_into_a_private_directory_that_is_removed(engine):
    audio = response_audio.synthesize("Please rest and drink water.", "en")
    assert audio is not None and audio.startswith(b"RIFF") and MARKER in audio
    scratch = Path(engine[0]["dir"])
    assert not scratch.exists()  # nothing is left behind in the clear
    assert scratch.name.startswith("healstation-tts-")


@pytest.mark.parametrize("failure", ["raises", "no_file", "empty", "too_big"])
def test_a_reply_that_cannot_be_made_is_none_not_a_fault(failure, engine, monkeypatch):
    def broken(text, output_path, language="en"):
        if failure == "raises":
            raise RuntimeError("engine died")
        if failure == "no_file":
            return output_path
        Path(output_path).write_bytes(b"" if failure == "empty" else b"x" * 100)
        return output_path

    monkeypatch.setattr(response_audio, "text_to_speech_for_api", broken)
    monkeypatch.setattr(response_audio, "MAX_SPOKEN_BYTES", 50)
    assert response_audio.synthesize("hello", "en") is None


def test_nothing_is_made_when_speech_is_switched_off(engine, monkeypatch):
    monkeypatch.setattr(response_audio, "LOCAL_TTS_ENABLED", False)
    assert response_audio.synthesize("hello", "en") is None and engine == []


# ── keeping and serving it ───────────────────────────────────────────────────────


def test_the_reply_is_sealed_at_rest_and_served_through_the_case(client, runtime, engine, caplog):
    caplog.set_level(logging.DEBUG)
    case, aid, result = _assess(client, runtime)
    assert result["audio_url"] == _speech(case, aid)

    reply = client.get(result["audio_url"])
    assert reply.status_code == 200 and reply.headers["content-type"] == "audio/wav"
    assert reply.headers["accept-ranges"] == "bytes" and reply.headers["cache-control"] == "no-store"
    assert reply.content.startswith(b"RIFF") and MARKER in reply.content

    assert not (response_audio.AUDIO_OUTPUT_DIR).exists()  # the old plain-file folder is never used
    assert MARKER not in _all_bytes(runtime.settings.data_dir)  # blobs, database and journal alike
    assert engine[0]["language"] == "en" and engine[0]["text"] not in caplog.text  # INV-4


@pytest.mark.parametrize(
    ("header", "status", "expected"),
    [
        ("bytes=0-9", 206, (0, 9)),
        ("bytes=4-", 206, (4, None)),
        ("bytes=-6", 206, (None, None)),
        ("bytes=99999999-", 200, None),  # outside the reply: ignored, the whole reply is sent
        ("bytes=0-1,5-6", 200, None),  # several ranges: ignored
        ("items=0-9", 200, None),
    ],
)
def test_ranges_let_the_player_seek(header, status, expected, client, runtime, engine):
    case, aid, _ = _assess(client, runtime)
    whole = client.get(_speech(case, aid)).content
    part = client.get(_speech(case, aid), headers={"Range": header})
    assert part.status_code == status
    if status == 200:
        assert part.content == whole
        return
    first, last = expected
    if header == "bytes=-6":
        first, last = len(whole) - 6, len(whole) - 1
    elif last is None:
        last = len(whole) - 1
    assert part.content == whole[first : last + 1]
    assert part.headers["content-range"] == f"bytes {first}-{last}/{len(whole)}"


def test_a_device_that_speaks_for_itself_gets_no_server_audio(client, runtime, engine):
    case, aid, result = _assess(client, runtime, speech="none")
    assert engine == []  # the engine never ran
    assert not result.get("audio_url")
    assert client.get(_speech(case, aid)).status_code == 404
    with runtime.db.session() as session:
        assert session.scalars(select(SpokenResponse)).all() == []


def test_a_failed_engine_leaves_the_assessment_intact_and_no_audio(client, runtime, engine, monkeypatch):
    monkeypatch.setattr(
        response_audio, "text_to_speech_for_api", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
    )
    case, aid, result = _assess(client, runtime)
    assert result["doctor_response"] and result["audio_url"] is None
    assert client.get(_speech(case, aid)).status_code == 404


def test_a_retried_job_replaces_the_reply(client, runtime, engine):
    case, aid, _ = _assess(client, runtime)
    runtime.spoken.put(case, aid, b"RIFFsecond")
    with runtime.db.session() as session:
        assert len(session.scalars(select(SpokenResponse)).all()) == 1
    assert len(list((runtime.settings.data_dir / "cases" / case).iterdir())) == 1
    assert client.get(_speech(case, aid)).content == b"RIFFsecond"


# ── how long it lives, and who can reach it ──────────────────────────────────────


def test_the_reply_is_gone_after_an_hour_and_the_sweeper_removes_it(client, runtime, engine, monkeypatch):
    case, aid, _ = _assess(client, runtime)
    now = runtime.cases.clock()
    assert client.get(_speech(case, aid)).status_code == 200

    monkeypatch.setattr(runtime.cases, "clock", lambda: now + timedelta(minutes=59))
    assert client.get(_speech(case, aid)).status_code == 200
    monkeypatch.setattr(runtime.cases, "clock", lambda: now + timedelta(minutes=61))
    assert client.get(_speech(case, aid)).status_code == 404  # expired even before the sweeper runs

    assert runtime.sweeper.sweep()["speech_pruned"] == 1
    assert not any((runtime.settings.data_dir / "cases" / case).glob("*.hse"))
    with runtime.db.session() as session:
        assert session.scalars(select(SpokenResponse)).all() == []


def test_a_live_reply_is_not_swept_as_an_orphan(client, runtime, engine):
    case, aid, _ = _assess(client, runtime)
    runtime.sweeper.sweep(startup=True)
    assert client.get(_speech(case, aid)).status_code == 200


def test_erasing_the_case_erases_the_reply(client, runtime, engine):
    case, aid, _ = _assess(client, runtime)
    assert client.delete(f"/api/v2/cases/{case}").status_code == 204
    assert client.get(_speech(case, aid)).status_code == 404
    assert not (runtime.settings.data_dir / "cases" / case).exists()
    with runtime.db.session() as session:
        assert session.scalars(select(SpokenResponse)).all() == []


def test_another_cases_or_a_made_up_assessment_finds_nothing(client, runtime, engine):
    case, aid, _ = _assess(client, runtime)
    other = new_case(client)
    assert client.get(_speech(other, aid)).status_code == 404  # the reply belongs to the first case
    for bad in ("f" * 32, "not-an-id", "../../etc/passwd", "A" * 32):
        assert client.get(_speech(case, bad)).status_code == 404


def test_in_a_hub_only_the_cases_own_staff_can_hear_it(hub, signin, engine):
    worker, other, officer, admin = (
        signin("worker1"),
        signin("worker2"),
        signin("officer1", "medical_officer"),
        signin("boss", "admin", None),
    )
    case = worker.post("/api/v2/cases", json={"language": "en", "age": 40}).json()["case_id"]
    record_consent(worker, case)
    body = worker.post(f"/api/v2/cases/{case}/assess", json={"symptoms_confirmed": f"{SENTINEL} mild"}).json()
    hub.queue.wait(body["job_id"], timeout=30)
    url = _speech(case, body["assessment_id"])
    assert worker.get(url).status_code == 200
    assert officer.get(url).status_code == 200
    assert other.get(url).status_code == 404  # not their case
    assert admin.get(url).status_code == 403  # an admin opens no patient record (IAM-03)
    assert signin("worker1").get(url).status_code == 200  # a fresh sign-in sees the same
