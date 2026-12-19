"""The pictures of one case that the model may look at, and what it said (IMGX-08, IMGX-09).

Nothing here runs unless ``ENABLE_IMAGING_ASSIST`` is on: with it off ``candidates`` is empty, no job is queued and
stored observations (from an earlier run) are ignored, so switching the assist off really switches it off.

A picture is never shown to the model when it might carry identifying text (IMGX-04), is a photographed report
(that goes to OCR and the lab rules instead) or is not a patient picture at all.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from typing import TYPE_CHECKING

from PIL import Image

from config import LOCAL_GEMMA_MODEL
from healstation.evaluation.imaging import signoff_recorded
from healstation.vision import flags, prompts, schema

if TYPE_CHECKING:
    from healstation.ingest.service import AttachmentService
    from healstation.settings import Settings
    from healstation.store.models import Attachment

OBSERVATIONS = "observations"
# What the assist is doing for an upload, in its summary: queued | done | partial | unavailable | not_started
STATES = ("queued", "done", "partial", "unavailable", "not_started")


@dataclass(frozen=True)
class Candidate:
    source: str  # image:<attachment id> | dicom:<series id>
    kind: str  # scan | photo
    facts: dict  # technical attributes only: modality, body part
    blob_id: str
    info: dict  # how to render it (a key image's identity); empty for a photo


def evenly(rows: list[dict], count: int) -> list[dict]:
    """``count`` rows spread across the series (the middle one when only one is wanted)."""
    if count >= len(rows):
        return rows
    if count <= 1:
        return [rows[len(rows) // 2]]
    return [rows[round(i * (len(rows) - 1) / (count - 1))] for i in range(count)]


class CaseVision:
    def __init__(self, attachments: AttachmentService, settings: Settings) -> None:
        self.attachments = attachments
        self.settings = settings

    @property
    def enabled(self) -> bool:
        return self.settings.enable_imaging_assist

    # ── what may be shown to the model ──────────────────────────────────────────
    def candidates(self, attachment: Attachment) -> list[Candidate]:
        if not self.enabled or attachment.stage != "READY":
            return []
        if attachment.kind == "image":
            return self._photo(attachment)
        if attachment.kind == "dicom":
            return self._scan(attachment)
        return []

    def _photo(self, attachment: Attachment) -> list[Candidate]:
        summary = self.attachments.summary(attachment.case_id, attachment) or {}
        if summary.get("photo_kind") != "clinical":
            return []  # a report goes to the lab rules; an unclassified photo is not guessed at
        for row in self.attachments.derivatives(attachment.case_id, attachment.id, type_="sanitized_image"):
            if row["blob_id"]:
                return [Candidate(f"image:{attachment.id}", "photo", {}, row["blob_id"], {})]
        return []

    def _scan(self, attachment: Attachment) -> list[Candidate]:
        from healstation.jobs.imaging import KEY_IMAGE

        by_series: dict[int, list[dict]] = {}
        for row in self.attachments.derivatives(attachment.case_id, attachment.id, type_=KEY_IMAGE):
            info = row["content"]
            if info.get("may_contain_identifying_text") or not row["blob_id"]:
                continue  # IMGX-04: text that may identify a patient never reaches the model
            by_series.setdefault(int(info["series"]), []).append(row)
        if not by_series:
            return []
        quota = max(1, self.settings.imaging_assist_max_images // len(by_series))
        picks: list[Candidate] = []
        for number, rows in sorted(by_series.items()):
            rows.sort(key=lambda row: row["content"]["index"])
            for row in evenly(rows, quota):
                info = row["content"]
                facts = {"modality": info.get("modality"), "body_part": info.get("body_part")}
                picks.append(Candidate(f"dicom:{attachment.id}-{number}", "scan", facts, row["blob_id"], info))
        return picks[: self.settings.imaging_assist_max_images]

    def picture(self, case_id: str, candidate: Candidate) -> bytes:
        """The picture as the model gets it: 8 bits, at most ``imaging_assist_image_edge_px`` on the longest side."""
        from healstation.ingest.dicom import viewer

        cases = self.attachments.cases
        with cases.blobs.reader(case_id, candidate.blob_id, cases.key(case_id)) as reader:
            stored = reader.read()
        if candidate.kind == "scan":
            info = candidate.info
            preset = viewer.default_preset(info.get("modality", ""), info.get("kind", "gray"), info.get("body_part"))
            stored = viewer.render(stored, info, preset=preset)
        edge = self.settings.imaging_assist_image_edge_px
        out = io.BytesIO()
        with Image.open(io.BytesIO(stored)) as picture:
            picture.thumbnail((edge, edge))
            if candidate.kind == "photo":
                picture.convert("RGB").save(out, "JPEG", quality=90)
            else:
                picture.save(out, "PNG")
        return out.getvalue()

    # ── what the model said ────────────────────────────────────────────────────
    def store(self, attachment: Attachment, candidate: Candidate, observation: schema.Observation) -> None:
        self.attachments.add_derivative(
            attachment,
            OBSERVATIONS,
            content={
                "source": candidate.source,
                "kind": candidate.kind,
                **observation.as_dict(),
                "prompt": prompts.PROMPT_VERSION,
                "schema": schema.SCHEMA_VERSION,
            },
            model_version=LOCAL_GEMMA_MODEL,
        )

    def observations(self, case_id: str) -> list[dict]:
        """Every stored observation of the case, oldest first; none while the assist is off."""
        if not self.enabled:
            return []
        out = []
        for row in self.attachments.derivatives(case_id, type_=OBSERVATIONS):
            attachment = self.attachments.get(case_id, row["attachment_id"])
            if attachment is not None and attachment.stage == "READY":
                out.append({**row["content"], "attachment_id": attachment.id})
        return out

    def escalations(self, case_id: str) -> list[flags.Escalation]:
        """The warnings to put to the safety rules: each can only raise the urgency (INV-2)."""
        seen: dict[tuple[str, str], flags.Escalation] = {}
        for item in self.observations(case_id):
            for flag in item["urgent_flags"]:
                seen.setdefault((flag, item["source"]), flags.Escalation(flag, item["source"]))
        return list(seen.values())

    def pending(self, case_id: str) -> int:
        """Uploads whose pictures are still being read: an assessment started now will not include them."""
        if not self.enabled:
            return 0
        return sum(
            1
            for a in self.attachments.list(case_id, purpose="attachment")
            if a.kind in {"image", "dicom"} and (self.attachments.summary(case_id, a) or {}).get("assist") == "queued"
        )

    def set_state(self, attachment: Attachment, state: str) -> None:
        summary = self.attachments.summary(attachment.case_id, attachment) or {}
        self.attachments.set_summary(attachment.case_id, attachment.id, {**summary, "assist": state})

    def describe(self, case_id: str, language: str) -> dict:
        """The observations as the API shows them, each with the label of INV-10."""
        items = []
        for item in self.observations(case_id):
            items.append(
                {
                    "source": item["source"],
                    "attachment_id": item["attachment_id"],
                    "kind": item["kind"],
                    "observations": item["observations"],
                    "urgent_flags": [
                        {"flag": f, "text": flags.flag_text(f, language), "urgency": flags.URGENCY_OF_FLAG[f]}
                        for f in item["urgent_flags"]
                    ],
                    "quality_issues": item["quality_issues"],
                    "confidence": item["confidence"],
                    "label": flags.label(language),
                }
            )
        return {
            "enabled": self.enabled,
            "validated": signoff_recorded(),  # QA-05: false until a validation report has been signed off
            "label": flags.label(language),
            "pending": self.pending(case_id),
            "items": items,
        }
