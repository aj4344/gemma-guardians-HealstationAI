"""Lab data of one case, read back from the encrypted store."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from healstation.ingest.service import ACTIVE_STAGES
from healstation.labs import critical
from healstation.labs.critical import Finding
from healstation.labs.summary import build_summary

if TYPE_CHECKING:
    from healstation.ingest.service import AttachmentService
    from healstation.settings import Settings


# A report arrives as a PDF or as a photo of the paper; either can hold lab values.
REPORT_KINDS = ("pdf", "image")


class CaseLabs:
    def __init__(self, attachments: AttachmentService, settings: Settings) -> None:
        self.attachments = attachments
        self.settings = settings

    def reports(self, case_id: str) -> list[dict]:
        """The lab tables of the case's finished reports (PDFs and photos of reports), newest upload last."""
        reports = []
        for attachment in self.attachments.list(case_id, purpose="attachment"):
            if attachment.kind not in REPORT_KINDS or attachment.stage != "READY":
                continue
            for table in self.attachments.derivatives(case_id, attachment.id, type_="lab_table"):
                summary = self.attachments.summary(case_id, attachment) or {}
                reports.append(
                    {
                        "attachment_id": attachment.id,
                        "pages": summary.get("pages"),
                        **critical.annotate(table["content"]),
                    }
                )
        return reports

    def pending(self, case_id: str) -> int:
        """Reports still being read: their values are not part of an assessment started now."""
        return sum(
            1
            for a in self.attachments.list(case_id, purpose="attachment")
            if a.kind in REPORT_KINDS and a.stage in ACTIVE_STAGES
        )

    def critical_findings(self, case_id: str, today: date | None = None) -> list[Finding]:
        findings: list[Finding] = []
        for report in self.reports(case_id):
            findings += critical.find_critical(
                report, report["attachment_id"], self.settings.lab_result_max_age_days, today
            )
        return findings

    def summaries(self, case_id: str, language: str, today: date | None = None) -> list[dict]:
        """One short summary per report (PDF-05), for the clinician view and the model prompt."""
        return [
            {
                "attachment_id": report["attachment_id"],
                **build_summary(
                    report, language, self.settings.lab_result_max_age_days, pages=report["pages"], today=today
                ),
            }
            for report in self.reports(case_id)
        ]
