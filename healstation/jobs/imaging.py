"""Scan processing job (resource: imaging): validate → sandboxed read → de-identify → key images → ready.

The raw upload is deleted when this finishes (``AttachmentJob.finish``); only de-identified derivatives stay.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from healstation.api.errors import ApiError
from healstation.ingest import filetypes
from healstation.ingest.dicom import deid, process, series
from healstation.ingest.service import EXTRACTING, SANITIZING
from healstation.jobs.attachments import AttachmentJob, reject_on_failure
from healstation.jobs.queue import JobContext, JobError, JobSpec

if TYPE_CHECKING:
    from healstation.runtime import Runtime

KEY_IMAGE = "key_image"
DEID_DICOM = "deid_dicom"


def dicom_spec(runtime: Runtime) -> JobSpec:
    settings = runtime.settings

    def run(ctx: JobContext) -> dict:
        job = AttachmentJob(runtime, ctx)
        job.validate()
        job.stage(SANITIZING, 0.1)
        is_zip = job.attachment.detected_type == filetypes.DICOM_ZIP.label
        secret = runtime.cases.key(job.attachment.case_id)

        def progress(fraction: float) -> None:
            job.stage(SANITIZING, 0.1 + 0.6 * fraction)

        try:
            with job.reader() as reader:
                processed = process.process(
                    series.Upload(reader, is_zip, settings),
                    settings,
                    secret,
                    timeout=lambda: max(1.0, ctx.remaining()),
                    progress=progress,
                    check=ctx.check,
                )
        except series.DicomRejected as rejected:
            raise JobError(rejected.code) from None
        except deid.DeidFailed as failed:
            raise JobError(failed.code) from None

        job.stage(EXTRACTING, 0.8)
        needed = sum(len(image.png) + len(image.dicom) for s in processed.series for image in s.images)
        try:
            if runtime.storage.check() < needed:
                raise ApiError("STORAGE_FULL")
        except ApiError as full:
            raise JobError(full.code) from None
        for group in processed.series:
            for image in group.images:
                identity = {
                    "series": group.index,
                    "index": image.index,
                    "images_in_series": group.total_images,
                    **image.info,
                }
                key_id = runtime.attachments.add_derivative(job.attachment, KEY_IMAGE, content=identity, data=image.png)
                runtime.attachments.add_derivative(
                    job.attachment,
                    DEID_DICOM,
                    content={
                        "key_image": key_id,
                        "series": group.index,
                        "index": image.index,
                        "may_contain_identifying_text": image.info["may_contain_identifying_text"],
                    },
                    data=image.dicom,
                )
        result = job.finish(processed.summary())
        runtime.dispatch_assist(ctx.case_id, job.attachment.id)  # IMGX-08; a no-op while the assist is off
        return result

    return JobSpec(
        resource="imaging",
        handler=run,
        timeout_s=lambda payload: settings.timeout_imaging_s,
        on_failure=reject_on_failure(runtime),
    )
