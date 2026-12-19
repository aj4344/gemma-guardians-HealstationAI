"""Voice input (AUD-01..AUD-03): decode, enforce duration, transcribe with confidence.

Audio is decoded with PyAV (bundled with faster-whisper; no system ffmpeg)
straight from the encrypted blob into 16 kHz mono PCM in memory — at most
MAX_AUDIO_SECONDS x 16 000 x 4 bytes (19 MB for 5 minutes) — so no decoded
audio is written to disk.
"""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass
from typing import BinaryIO

import numpy as np

from healstation.speech import stt

logger = logging.getLogger("healstation.ingest")

SAMPLE_RATE = 16_000
SUPPORTED_LANGUAGES = ("en", "hi", "mr")
# Below this RMS the recording is treated as silence (no speech to transcribe).
SILENCE_RMS = 1e-4
LOW_CONFIDENCE_LOGPROB = -1.0
HIGH_NO_SPEECH = 0.6
MISMATCH_PROBABILITY = 0.7


class AudioRejected(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def decode_to_pcm(source: BinaryIO, max_seconds: float) -> np.ndarray:
    """16 kHz mono float32 samples. Duration is checked against the container
    header and again against the decoded samples, because headers can lie."""
    import av

    limit = int(max_seconds * SAMPLE_RATE)
    chunks: list[np.ndarray] = []
    total = 0

    def keep(frames) -> None:
        nonlocal total
        for out in frames:
            samples = out.to_ndarray().reshape(-1).astype(np.float32, copy=False)
            total += samples.size
            if total > limit:
                raise AudioRejected("AUDIO_TOO_LONG")
            chunks.append(samples)

    try:
        with av.open(source, mode="r") as container:
            audio = [stream for stream in container.streams if stream.type == "audio"]
            if not audio:
                raise AudioRejected("CORRUPT_FILE")
            declared = container.duration / av.time_base if container.duration else None
            if declared is not None and declared > max_seconds + 1:
                raise AudioRejected("AUDIO_TOO_LONG")
            resampler = av.AudioResampler(format="flt", layout="mono", rate=SAMPLE_RATE)
            for frame in container.decode(audio[0]):
                keep(resampler.resample(frame))
            keep(resampler.resample(None))
    except AudioRejected:
        raise
    except (av.error.FFmpegError, ValueError, OSError, IndexError) as error:
        logger.info("Audio decode failed", extra={"hs": {"error_type": type(error).__name__}})
        raise AudioRejected("CORRUPT_FILE") from None
    pcm = np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)
    if pcm.size == 0 or float(np.sqrt(np.mean(np.square(pcm)))) < SILENCE_RMS:
        raise AudioRejected("AUDIO_NO_SPEECH")
    return pcm


@dataclass
class Transcript:
    text: str
    language: str
    duration_s: float
    detected_language: str | None
    detected_probability: float | None
    avg_logprob: float | None
    no_speech_prob: float | None
    low_confidence: bool
    language_mismatch: bool

    def as_dict(self) -> dict:
        return asdict(self)


def transcribe_pcm(pcm: np.ndarray, language: str) -> Transcript:
    try:
        model = stt._get_local_stt_model()
    except Exception as error:
        logger.warning("Speech-to-text model unavailable", extra={"hs": {"error_type": type(error).__name__}})
        raise AudioRejected("STT_UNAVAILABLE") from None

    detected, detected_probability = None, None
    try:
        detected, detected_probability, _all = model.detect_language(pcm[: 30 * SAMPLE_RATE])
    except Exception as error:  # detection is advisory only
        logger.info("Language detection skipped", extra={"hs": {"error_type": type(error).__name__}})

    segments_iter, _info = model.transcribe(
        pcm,
        language=language,
        beam_size=5,
        vad_filter=True,
        initial_prompt=stt._build_stt_prompt(language),
    )
    segments = list(segments_iter)
    text = " ".join(segment.text.strip() for segment in segments if segment.text and segment.text.strip())
    if not text:
        raise AudioRejected("AUDIO_NO_SPEECH")
    text = stt.improve_transcription(text, language)

    weights = [max(0.01, float(segment.end) - float(segment.start)) for segment in segments]
    avg_logprob = sum(float(s.avg_logprob) * w for s, w in zip(segments, weights, strict=True)) / sum(weights)
    no_speech = sum(float(s.no_speech_prob) * w for s, w in zip(segments, weights, strict=True)) / sum(weights)
    mismatch = bool(
        detected in SUPPORTED_LANGUAGES
        and detected != language
        and (detected_probability or 0.0) >= MISMATCH_PROBABILITY
    )
    return Transcript(
        text=text,
        language=language,
        duration_s=round(pcm.size / SAMPLE_RATE, 2),
        detected_language=detected,
        detected_probability=round(float(detected_probability), 3) if detected_probability is not None else None,
        avg_logprob=round(avg_logprob, 3),
        no_speech_prob=round(no_speech, 3),
        low_confidence=bool(avg_logprob < LOW_CONFIDENCE_LOGPROB or no_speech > HIGH_NO_SPEECH or mismatch),
        language_mismatch=mismatch,
    )
