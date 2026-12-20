"""What goes on a referral slip (CASE-03), as plain, already-translated text.

Kept apart from the drawing (``pdf.py``) so the content can be tested line by line, and so a field that is not in
this module cannot end up on paper. The slip holds exactly: case pseudonym, age and sex, time, urgency, reasons
with where each came from, vital signs, abnormal lab values, de-identified scan images, the advised actions, who
referred and to where. It does **not** hold the symptom text, the area, the ABHA number, or any name.
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any

from PIL import Image

from healstation import __version__
from healstation.ingest.dicom import viewer
from healstation.ingest.dicom.keyimages import key_images, scan_attachments
from healstation.labs import summary as lab_summary
from healstation.labs.catalogue import name_in
from healstation.referral.strings import source_label, words
from healstation.vision import flags as image_flags

if TYPE_CHECKING:
    from healstation.runtime import Runtime
    from healstation.store.models import Case

MAX_IMAGES = 4  # in all, across every scan
IMAGES_PER_SERIES = 2
THUMBNAIL_PX = 360
MAX_LAB_ROWS = 30
MAX_ACTIONS = 20  # the schema allows 8 from the assessment and the emergency block adds a few; none may be cut
MAX_DESTINATION = 120
IST = timezone(timedelta(hours=5, minutes=30), "IST")


class NoAssessment(Exception):
    """There is nothing to put on a slip: the patient has not been assessed (INV-3)."""


@dataclass
class SlipImage:
    caption: str
    png: bytes = field(repr=False)


@dataclass
class Slip:
    language: str
    pseudonym: str
    when: str
    urgency: str
    complete: bool
    age: str | None
    sex: str
    reasons: list[dict[str, Any]]
    vitals: list[tuple[str, str]]
    labs: list[dict[str, str]]
    actions: list[str]
    images: list[SlipImage]
    image_label: str | None
    referred_by: str | None
    destination: str | None
    footer: str

    def as_dict(self) -> dict[str, Any]:
        """Everything printed, without the picture bytes. The golden-file tests compare this."""
        data = {name: getattr(self, name) for name in self.__dataclass_fields__ if name != "images"}
        data["images"] = [image.caption for image in self.images]
        data["vitals"] = [list(pair) for pair in self.vitals]
        return data


def _when(now: datetime) -> str:
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return now.astimezone(IST).strftime("%Y-%m-%d %H:%M IST")


def _reasons(raw: list, language: str) -> tuple[list[dict[str, Any]], bool]:
    """The reasons with their sources in words, and whether any came from a picture."""
    reasons, from_picture = [], False
    for item in raw:
        text, sources = (item, []) if isinstance(item, str) else (item.get("text", ""), item.get("sources") or [])
        if not text:
            continue
        from_picture = from_picture or any(s.startswith(("image:", "dicom:")) for s in sources)
        labels = list(dict.fromkeys(source_label(s, language) for s in sources))
        reasons.append({"text": text, "sources": labels})
    return reasons, from_picture


def _vitals(given: dict, language: str) -> list[tuple[str, str]]:
    text = words(language)
    rows: list[tuple[str, str]] = []

    def number(value: Any) -> str:
        return f"{value:g}" if isinstance(value, float) else str(value)

    if given.get("heart_rate") is not None:
        rows.append((text["pulse"], f"{number(given['heart_rate'])} {text['per_min']}"))
    systolic, diastolic = given.get("bp_systolic"), given.get("bp_diastolic")
    if systolic is not None or diastolic is not None:
        both = (
            f"{number(systolic) if systolic is not None else '?'}/{number(diastolic) if diastolic is not None else '?'}"
        )
        rows.append((text["bp"], f"{both} mmHg"))
    if given.get("spo2") is not None:
        rows.append((text["spo2"], f"{number(given['spo2'])} %"))
    if given.get("temperature") is not None:
        rows.append((text["temperature"], f"{number(given['temperature'])} °C"))
    if given.get("respiratory_rate") is not None:
        rows.append((text["resp"], f"{number(given['respiratory_rate'])} {text['per_min']}"))
    return rows


def _labs(runtime: Runtime, case_id: str, language: str) -> list[dict[str, str]]:
    text = words(language)
    max_age = runtime.settings.lab_result_max_age_days
    rows: list[tuple[bool, str, dict[str, str]]] = []
    for report in runtime.labs.reports(case_id):
        old = lab_summary.is_old(report.get("report_date"), max_age)
        days = lab_summary.age_days(report.get("report_date"))
        for result in report.get("results", []):
            flag = result.get("flag")
            if not (result.get("critical") or flag in {"high", "low", "abnormal"}):
                continue
            value = f"{result.get('qualifier') or ''}{result['value_text']}"
            if result.get("unit"):
                value += f" {result['unit']}"
            where = [text["report_page"].format(page=result.get("page") or "?")]
            if report.get("report_date"):
                where.append(report["report_date"])
            if old:
                where.append(text["old_result"].format(days=days))
            rows.append(
                (
                    not result.get("critical"),
                    result["key"],
                    {
                        "test": name_in(result["key"], language),
                        "result": value,
                        "range": result.get("ref_text") or "",
                        "flag": text["critical"] if result.get("critical") else text.get(flag, flag),
                        "from": ", ".join(where),
                        "note": text["unclear"] if result.get("verify") else "",
                    },
                )
            )
    rows.sort(key=lambda row: (row[0], row[1]))
    return [row[2] for row in rows[:MAX_LAB_ROWS]]


def _images(runtime: Runtime, case_id: str, language: str) -> list[SlipImage]:
    """A few de-identified key images. Pictures that may carry identifying text are never included (INV-7)."""
    text = words(language)
    chosen: list[tuple[str, dict, int, int, dict]] = []
    key = runtime.cases.key(case_id)
    for attachment in scan_attachments(runtime, case_id):
        for number, rows in sorted(key_images(runtime, case_id, attachment.id).items()):
            usable = [row for row in rows if not row["content"]["may_contain_identifying_text"]]
            if not usable:
                continue
            step = max(1, len(usable) // IMAGES_PER_SERIES)
            for row in usable[::step][:IMAGES_PER_SERIES]:
                chosen.append((attachment.id, row, number, len(rows), row["content"]))
    pictures: list[SlipImage] = []
    for _attachment_id, row, number, total, content in chosen[:MAX_IMAGES]:
        with runtime.cases.blobs.reader(case_id, row["blob_id"], key) as reader:
            stored = reader.read()
        preset = viewer.default_preset(content["modality"], content["kind"], content.get("body_part"))
        full = viewer.render(stored, content, preset=preset)
        with Image.open(io.BytesIO(full)) as picture:
            picture = picture.convert("L")
            picture.thumbnail((THUMBNAIL_PX, THUMBNAIL_PX))
            out = io.BytesIO()
            picture.save(out, format="PNG", optimize=True)
        caption = text["image_caption"].format(
            modality=content["modality"], series=number + 1, n=content["index"] + 1, total=total
        )
        pictures.append(SlipImage(caption=caption, png=out.getvalue()))
    return pictures


def _actions(result: dict | None, fast: dict, urgency: str) -> list[str]:
    block = (result or {}).get("emergency_action_block") or fast.get("emergency_action_block") or {}
    listed = list(((result or {}).get("actions")) or [])
    first = list(block.get("immediate_actions") or []) if urgency == "high" else []
    merged = list(dict.fromkeys([*first, *listed]))
    return merged[:MAX_ACTIONS]


def build(
    runtime: Runtime,
    case: Case,
    *,
    assessment_id: str | None = None,
    language: str | None = None,
    destination: str | None = None,
    referred_by: str | None = None,
    now: datetime | None = None,
) -> Slip:
    """The slip for this case's latest assessment (or the one named). Raises ``NoAssessment`` when there is none."""
    language = language if language in ("en", "hi", "mr") else case.language
    assessments = runtime.assessments.list(case.id)
    if assessment_id:
        chosen = next((a for a in assessments if a["assessment_id"] == assessment_id), None)
        if chosen is None:
            raise LookupError(assessment_id)
    else:
        chosen = assessments[-1] if assessments else None
    if chosen is None:
        raise NoAssessment
    result, fast = chosen["result"], chosen["fast_path"] or {}
    complete = result is not None
    urgency = (result or {}).get("urgency") if complete else fast.get("urgency")
    if urgency not in ("high", "medium", "low"):
        raise NoAssessment  # no rule fired and no assessment finished: nobody has rated this patient (INV-3)

    text = words(language)
    reasons, from_picture = _reasons((result or fast).get("reasons") or [], language)
    sex = case.sex if case.sex in ("female", "male", "other") else "unknown"
    now = now or runtime.cases.clock()
    when = _when(now)
    versions = (result or {}).get("versions") or {}
    model = (versions.get("model") or {}).get("tag")
    footer = " · ".join(part for part in (case.pseudonym, when, f"HealStation AI {__version__}", model) if part)
    images = _images(runtime, case.id, language)
    return Slip(
        language=language,
        pseudonym=case.pseudonym,
        when=when,
        urgency=urgency,
        complete=complete,
        age=text["years"].format(n=case.age) if case.age is not None else None,
        sex=text[f"sex_{sex}"],
        reasons=reasons,
        vitals=_vitals(chosen.get("vitals") or {}, language),
        labs=_labs(runtime, case.id, language),
        actions=_actions(result, fast, urgency),
        images=images,
        image_label=image_flags.label(language) if from_picture else None,
        referred_by=referred_by or None,
        destination="".join(ch for ch in (destination or "") if ch.isprintable()).strip()[:MAX_DESTINATION] or None,
        footer=footer,
    )
