"""AUD-01..AUD-05: recordings decode, are length-limited, transcribe with confidence, and are deleted."""

import time
from dataclasses import dataclass

import pytest

from healstation.speech import stt
from tests.helpers import audio_bytes, new_case, record

SENTINEL = "zebra-striped rash on my left elbow"


@dataclass
class _Segment:
    text: str
    start: float
    end: float
    avg_logprob: float
    no_speech_prob: float


class FakeWhisper:
    def __init__(self, text=SENTINEL, detected=("en", 0.99), avg_logprob=-0.3, no_speech_prob=0.05):
        self.text, self.detected, self.avg_logprob, self.no_speech_prob = text, detected, avg_logprob, no_speech_prob
        self.audio_seconds = None

    def detect_language(self, audio):
        return self.detected[0], self.detected[1], []

    def transcribe(self, audio, language=None, **kwargs):
        self.audio_seconds = audio.size / 16000
        self.language = language
        segment = _Segment(self.text, 0.0, self.audio_seconds, self.avg_logprob, self.no_speech_prob)
        return iter([segment] if self.text else []), None


@pytest.fixture
def whisper(monkeypatch):
    model = FakeWhisper()
    monkeypatch.setattr(stt, "_get_local_stt_model", lambda: model)
    return model


def wait_for(client, case_id, attachment_id, timeout=15):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        view = client.get(f"/api/v2/cases/{case_id}/attachments/{attachment_id}").json()
        if view["stage"] in {"READY", "REJECTED"}:
            return view
        time.sleep(0.05)
    raise TimeoutError(view)


def transcribe(client, runtime, data, **kwargs):
    case_id = new_case(client)
    response = record(client, case_id, data, **kwargs)
    assert response.status_code == 202, response.text
    body = response.json()
    job = runtime.queue.wait(body["job_id"], timeout=20)
    return case_id, body, job


@pytest.mark.parametrize(
    "fmt, codec, content_type, filename",
    [
        ("webm", "libopus", "audio/webm;codecs=opus", "rec.webm"),
        ("ogg", "libopus", "audio/ogg", "rec.ogg"),
        ("wav", "pcm_s16le", "audio/wav", "rec.wav"),
        ("mp3", "libmp3lame", "audio/mpeg", "rec.mp3"),
        ("ipod", "aac", "audio/mp4", "rec.m4a"),
    ],
)
def test_each_format_is_decoded_to_16khz_and_transcribed(client, runtime, whisper, fmt, codec, content_type, filename):
    data = audio_bytes(fmt, codec, seconds=1.5)
    case_id, body, job = transcribe(client, runtime, data, filename=filename, content_type=content_type, language="hi")
    assert job.status == "SUCCEEDED"
    result = runtime.queue.result(job)
    assert result["transcript"]["text"] == SENTINEL and result["transcript"]["language"] == "hi"
    assert whisper.language == "hi"
    assert 1.3 < whisper.audio_seconds < 1.8  # resampled to 16 kHz mono
    view = wait_for(client, case_id, body["attachment_id"])
    assert view["stage"] == "READY" and view["summary"]["type"] == "recording"
    assert SENTINEL not in str(view)
    # AUD-04: the recording itself is gone once transcribed.
    assert list(runtime.blobs.case_dir(case_id).iterdir()) == []


def test_duration_limit_uses_decoded_samples_when_the_header_has_none(client, runtime, whisper):
    runtime.settings.max_audio_seconds = 2
    streamed = audio_bytes("webm", "libopus", seconds=4, streamed=True)  # like MediaRecorder: no duration
    _case_id, _body, job = transcribe(client, runtime, streamed)
    assert job.status == "FAILED" and job.error_code == "AUDIO_TOO_LONG"
    assert whisper.audio_seconds is None


def test_duration_limit_from_the_header(client, runtime, whisper):
    runtime.settings.max_audio_seconds = 2
    case_id, body, job = transcribe(client, runtime, audio_bytes("webm", "libopus", seconds=5))
    assert job.error_code == "AUDIO_TOO_LONG"
    view = wait_for(client, case_id, body["attachment_id"])
    assert view["stage"] == "REJECTED" and view["reason_code"] == "AUDIO_TOO_LONG"
    assert "5" in view["message_localized"]
    assert list(runtime.blobs.case_dir(case_id).iterdir()) == []


def test_silence_is_no_speech(client, runtime, whisper):
    _case_id, _body, job = transcribe(client, runtime, audio_bytes("wav", "pcm_s16le", silent=True))
    assert job.error_code == "AUDIO_NO_SPEECH"


def test_corrupt_recording(client, runtime, whisper):
    _case_id, _body, job = transcribe(client, runtime, b"\x1a\x45\xdf\xa3" + b"\x07garbage" * 200)
    assert job.error_code == "CORRUPT_FILE"


def test_low_confidence_and_language_mismatch_are_flagged(client, runtime, whisper):
    whisper.avg_logprob = -1.6
    whisper.detected = ("hi", 0.93)
    _case_id, _body, job = transcribe(client, runtime, audio_bytes(), language="en")
    transcript = runtime.queue.result(job)["transcript"]
    assert transcript["low_confidence"] is True
    assert transcript["language_mismatch"] is True and transcript["detected_language"] == "hi"


def test_confident_transcript_is_not_flagged(client, runtime, whisper):
    _case_id, _body, job = transcribe(client, runtime, audio_bytes())
    transcript = runtime.queue.result(job)["transcript"]
    assert transcript["low_confidence"] is False and transcript["language_mismatch"] is False


def test_red_flags_in_the_transcript_are_reported_with_it(client, runtime, whisper):
    whisper.text = "chest pain sweating since morning"
    _case_id, _body, job = transcribe(client, runtime, audio_bytes())
    fast = runtime.queue.result(job)["fast_path"]
    assert fast["urgency"] == "high" and "red_flag_guardrail" in fast["rules_fired"]


def test_stt_model_missing_rejects_with_a_clear_code(client, runtime, monkeypatch):
    def _missing():
        raise RuntimeError("model not downloaded")

    monkeypatch.setattr(stt, "_get_local_stt_model", _missing)
    _case_id, _body, job = transcribe(client, runtime, audio_bytes())
    assert job.error_code == "STT_UNAVAILABLE"


def test_transcript_is_encrypted_at_rest(client, runtime, whisper):
    _case_id, _body, job = transcribe(client, runtime, audio_bytes())
    assert job.status == "SUCCEEDED"
    runtime.db.dispose()
    assert SENTINEL.encode() not in runtime.db.path.read_bytes()


def test_only_audio_is_accepted_for_transcription(client, runtime, whisper):
    from tests.helpers import png_bytes

    response = record(client, new_case(client), png_bytes(), filename="x.png", content_type="image/png")
    assert response.status_code == 415
