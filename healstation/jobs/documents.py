"""PDF report processing job (resource: pdf): validate → parse in the sandbox → OCR scanned pages → ready."""

from __future__ import annotations

from typing import TYPE_CHECKING

from healstation.ingest.pdf.extract import extract_document
from healstation.ingest.pdf.sandbox import PdfRejected
from healstation.ingest.service import EXTRACTING, SANITIZING
from healstation.jobs.attachments import AttachmentJob, reject_on_failure
from healstation.jobs.queue import JobContext, JobError, JobSpec
from healstation.security.context import mark_sensitive

if TYPE_CHECKING:
    from healstation.runtime import Runtime


def pdf_spec(runtime: Runtime) -> JobSpec:
    settings = runtime.settings

    def run(ctx: JobContext) -> dict:
        job = AttachmentJob(runtime, ctx)
        job.validate()
        job.stage(SANITIZING, 0.2)

        def progress(stage: str, fraction: float) -> None:
            job.stage(EXTRACTING, 0.4 + 0.5 * fraction)

        try:
            document = extract_document(job.reader, settings, progress=progress, check=ctx.check)
        except PdfRejected as rejected:
            raise JobError(rejected.code) from None
        for page in document.pages:
            mark_sensitive(page.text)

        job.stage(EXTRACTING, 0.9)
        runtime.attachments.add_derivative(
            job.attachment,
            "text",
            content={
                "pages": [
                    {
                        "number": p.number,
                        "text": p.text,
                        "source": p.source,
                        "confidence": p.confidence,
                        "status": p.status,
                    }
                    for p in document.pages
                ]
            },
        )
        return job.finish({"type": "report", **document.summary()})

    def timeout(_payload: dict) -> float:
        parse = settings.pdf_parser_cpu_seconds * 2 + 10
        return parse + settings.max_ocr_pages * (2 * settings.timeout_ocr_page_s + 20) + 30

    return JobSpec(resource="pdf", handler=run, timeout_s=timeout, on_failure=reject_on_failure(runtime))
