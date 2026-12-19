"""Turns a PDF into text, page by page (PDF-02).

The text layer is used where there is one. A page with almost no extractable text is a scan: it is rendered
in the sandbox and read by OCR, up to ``max_ocr_pages`` per report. Pages beyond the cap are reported as
not processed rather than silently skipped.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import BinaryIO

from healstation.ingest import ocr
from healstation.ingest.pdf.sandbox import MAX_RENDER_REPLY, PdfRejected, run_worker
from healstation.settings import Settings

NOT_PROCESSED = "not_processed"


@dataclass
class PageText:
    number: int  # 1-based, as printed on the report
    text: str
    source: str  # "text" | "ocr" | "none"
    confidence: float | None = None  # OCR only, 0-100
    status: str = "ok"  # "ok" | "empty" | "not_processed" | "ocr_unavailable" | "ocr_failed"


@dataclass
class DocumentText:
    pages: list[PageText] = field(default_factory=list)

    @property
    def scanned(self) -> list[PageText]:
        return [
            p for p in self.pages if p.source == "ocr" or p.status in {NOT_PROCESSED, "ocr_unavailable", "ocr_failed"}
        ]

    def summary(self) -> dict:
        ocr_pages = [p for p in self.pages if p.source == "ocr"]
        confidences = [p.confidence for p in ocr_pages if p.confidence is not None]
        return {
            "pages": len(self.pages),
            "text_pages": sum(1 for p in self.pages if p.source == "text"),
            "ocr_pages": len(ocr_pages),
            "ocr_confidence": round(sum(confidences) / len(confidences), 1) if confidences else None,
            "low_confidence_pages": [p.number for p in ocr_pages if (p.confidence or 0) < ocr.LOW_CONFIDENCE],
            "not_processed_pages": [
                p.number for p in self.pages if p.status in {NOT_PROCESSED, "ocr_unavailable", "ocr_failed"}
            ],
            "empty_pages": [p.number for p in self.pages if p.status == "empty"],
        }


def extract_document(
    open_source: Callable[[], BinaryIO],
    settings: Settings,
    *,
    progress: Callable[[str, float], None] = lambda stage, fraction: None,
    check: Callable[[], None] = lambda: None,
) -> DocumentText:
    """Read every page. ``open_source`` returns a fresh reader on the (decrypted) PDF each time it is called."""
    limits = {
        "max_bytes": settings.max_pdf_bytes,
        "cpu_seconds": settings.pdf_parser_cpu_seconds,
        "memory_mb": settings.pdf_parser_memory_mb,
    }
    with open_source() as source:
        reply = run_worker(
            "text",
            source,
            timeout=settings.pdf_parser_cpu_seconds * 2 + 10,
            extra={"max_pages": settings.max_pdf_pages},
            **limits,
        )
    document = DocumentText([PageText(i + 1, text.strip(), "text") for i, text in enumerate(reply.header["text"])])
    scanned = [p for p in document.pages if len(p.text) < settings.pdf_scanned_page_min_chars]
    for page in document.pages:
        if page not in scanned and not page.text:
            page.source, page.status = "none", "empty"

    languages = ocr.usable_languages(settings.ocr_languages) if scanned else ""
    for position, page in enumerate(scanned):
        check()
        progress("ocr", position / max(1, len(scanned)))
        page.source = "none"
        if position >= settings.max_ocr_pages:
            page.status = NOT_PROCESSED
            continue
        if not languages:
            page.status = "ocr_unavailable"
            continue
        try:
            with open_source() as source:
                rendered = run_worker(
                    "render",
                    source,
                    timeout=settings.timeout_ocr_page_s + 10,
                    extra={"page": page.number - 1, "dpi": settings.ocr_dpi, "max_pixels": settings.max_image_pixels},
                    max_reply=MAX_RENDER_REPLY,
                    **limits,
                )
            read = ocr.read_page(
                rendered.payload,
                languages,
                timeout=settings.timeout_ocr_page_s,
                max_pixels=settings.max_image_pixels,
            )
        except (PdfRejected, ocr.OcrFailed):
            page.status = "ocr_failed"
            continue
        # keep whatever the text layer had: it is often a header the scan does not repeat
        page.text = "\n".join(part for part in (page.text, read.text.strip()) if part)
        page.source, page.confidence = "ocr", read.confidence
        page.status = "ok" if page.text else "empty"
    return document
