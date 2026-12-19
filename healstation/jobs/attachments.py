"""Attachment processing jobs: validate → sanitize → extract → ready (ING pipeline)."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from healstation.ingest import filetypes
from healstation.ingest.audio import AudioRejected, decode_to_pcm, transcribe_pcm
from healstation.ingest.filetypes import TAIL_BYTES, TypeRejected, check_tail
from healstation.ingest.images import ImageRejected, sanitize_image
from healstation.ingest.service import EXTRACTING, READY, SANITIZING, VALIDATING
from healstation.jobs.queue import JobCancelled, JobContext, JobError, JobSpec
from healstation.security.context import mark_sensitive
from healstation.store.models import Attachment
from healstation.triage import fast_path

if TYPE_CHECKING:
    from healstation.runtime import Runtime

FILETYPES_BY_LABEL = {
    ft.label: ft
    for ft in (
        filetypes.WEBM,
        filetypes.OGG,
        filetypes.WAV,
        filetypes.MP3,
        filetypes.M4A,
        filetypes.JPEG,
        filetypes.PNG,
        filetypes.WEBP,
        filetypes.HEIC,
        filetypes.PDF,
        filetypes.DICOM,
        filetypes.DICOM_ZIP,
    )
}


def options(attachment: Attachment) -> dict:
    return json.loads(attachment.options_json) if attachment.options_json else {}


class AttachmentJob:
    """Shared steps for every attachment job."""

    def __init__(self, runtime: Runtime, ctx: JobContext):
        self.runtime = runtime
        self.ctx = ctx
        attachment = runtime.attachments.get(ctx.case_id, ctx.payload["attachment_id"])
        if attachment is None:
            raise JobCancelled()  # deleted while queued
        self.attachment = attachment

    def stage(self, stage: str, progress: float) -> None:
        self.ctx.check()
        self.runtime.attachments.set_stage(self.attachment.id, stage, progress=progress)
        self.ctx.progress(stage.lower(), progress)

    def reader(self):
        return self.runtime.cases.blobs.reader(
            self.attachment.case_id, self.attachment.raw_blob_id, self.runtime.cases.key(self.attachment.case_id)
        )

    def validate(self) -> None:
        """VALIDATING: deep content checks once the whole file is in (ING-04)."""
        self.stage(VALIDATING, 0.1)
        detected = FILETYPES_BY_LABEL[self.attachment.detected_type]
        with self.reader() as reader:
            reader.seek(max(0, reader.size - TAIL_BYTES))
            tail = reader.read()
        try:
            check_tail(detected, tail)
        except TypeRejected as rejected:
            raise JobError(rejected.code) from None
        scanner = self.runtime.malware_scanner
        if scanner is not None:
            with self.reader() as reader:
                scanner.scan(reader)  # raises JobError("MALWARE_DETECTED")

    def finish(self, summary: dict) -> dict:
        self.runtime.attachments.set_summary(self.attachment.case_id, self.attachment.id, summary)
        self.runtime.attachments.delete_raw(self.attachment)
        self.runtime.attachments.set_stage(self.attachment.id, READY, progress=1.0)
        return {"attachment_id": self.attachment.id, "stage": READY, "summary": summary}


def _reject_on_failure(runtime: Runtime):
    def on_failure(job, payload, code) -> None:
        attachment = runtime.attachments.get(job.case_id, payload["attachment_id"])
        if attachment is not None:
            runtime.attachments.reject(attachment, code)

    return on_failure


def image_spec(runtime: Runtime) -> JobSpec:
    def run(ctx: JobContext) -> dict:
        job = AttachmentJob(runtime, ctx)
        job.validate()
        job.stage(SANITIZING, 0.3)
        try:
            with job.reader() as reader:
                clean = sanitize_image(
                    reader,
                    max_pixels=runtime.settings.max_image_pixels,
                    max_edge=runtime.settings.image_max_edge_px,
                )
        except ImageRejected as rejected:
            raise JobError(rejected.code) from None
        runtime.attachments.add_derivative(
            job.attachment,
            "sanitized_image",
            content={"format": clean.format, "width": clean.width, "height": clean.height},
            data=clean.data,
        )
        job.stage(EXTRACTING, 0.7)
        return job.finish({"type": "photo", "format": clean.format, "width": clean.width, "height": clean.height})

    return JobSpec(resource="ocr", handler=run, timeout_s=lambda p: 60, on_failure=_reject_on_failure(runtime))


def transcription_spec(runtime: Runtime) -> JobSpec:
    def run(ctx: JobContext) -> dict:
        job = AttachmentJob(runtime, ctx)
        language = options(job.attachment).get("language", "en")
        job.validate()
        job.stage(SANITIZING, 0.2)
        try:
            with job.reader() as reader:
                pcm = decode_to_pcm(reader, runtime.settings.max_audio_seconds)
            # AUD budget: twice the recording's duration plus 30 s.
            ctx.set_timeout(2 * pcm.size / 16_000 + 30)
            job.stage(EXTRACTING, 0.4)
            transcript = transcribe_pcm(pcm, language)
        except AudioRejected as rejected:
            raise JobError(rejected.code) from None
        del pcm
        mark_sensitive(transcript.text)
        ctx.check()
        # AUD-05: the red-flag rules run on the transcript at once, so the
        # emergency banner can show while the worker is still confirming it.
        emergency = fast_path.evaluate(transcript.text, language)
        runtime.attachments.add_derivative(job.attachment, "transcript", content=transcript.as_dict())
        summary = {
            "type": "recording",
            "duration_s": transcript.duration_s,
            "language": language,
            "low_confidence": transcript.low_confidence,
            "language_mismatch": transcript.language_mismatch,
        }
        result = job.finish(summary)
        result.update(transcript=transcript.as_dict(), fast_path=emergency)
        return result

    return JobSpec(
        resource="stt",
        handler=run,
        timeout_s=lambda p: 2 * runtime.settings.max_audio_seconds + 30,
        on_failure=_reject_on_failure(runtime),
    )
