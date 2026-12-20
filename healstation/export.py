"""A patient's own data as one file (PRIV-06), and what it would contain (PRIV-08, INV-5).

An export is always an explicit action by a signed-in person, previewed first and audited. It holds the case
record, the consent records, the assessments and what was read from the reports and recordings. It does not
hold the original uploads (those are deleted once read) or image files (the imaging export carries those,
de-identified).
"""

from __future__ import annotations

FORMAT = "healstation-case-export/1"
NOT_INCLUDED = [
    "original uploads (they are deleted as soon as they have been read)",
    "image and scan files (the de-identified imaging export carries those)",
]


def _attachments(runtime, case_id: str) -> list[dict]:
    sealer = runtime.cases.sealer(case_id)
    entries = []
    for attachment in runtime.attachments.list(case_id):
        derivatives = []
        for row in runtime.attachments.derivatives(case_id, attachment.id):
            derivatives.append(
                {"type": row["type"], "model_version": row["model_version"]}
                | ({"file_not_included": True} if row["blob_id"] else {"content": row["content"]})
            )
        entries.append(
            {
                "id": attachment.id,
                "kind": attachment.kind,
                "purpose": attachment.purpose,
                "stage": attachment.stage,
                "reason_code": attachment.reason_code,
                "size_bytes": attachment.size_bytes,
                "created_at": attachment.created_at.isoformat(),
                "original_name": sealer.open_text(
                    "attachments.original_name", attachment.id, attachment.original_name_enc
                ),
                "summary": runtime.attachments.summary(case_id, attachment),
                "derivatives": derivatives,
            }
        )
    return entries


def preview(runtime, case) -> dict:
    """What an export would contain, as counts. Holds no clinical content."""
    attachments = runtime.attachments.list(case.id)
    derivatives = runtime.attachments.derivatives(case.id)
    return {
        "format": FORMAT,
        "pseudonym": case.pseudonym,
        "contains": {
            "case_record": 1,
            "consents": len(runtime.consents.list(case.id)),
            "assessments": len(runtime.assessments.list(case.id)),
            "attachments": len(attachments),
            "reports_and_transcripts": sum(1 for row in derivatives if not row["blob_id"]),
        },
        "not_included": NOT_INCLUDED,
    }


def bundle(runtime, case, exported_at) -> dict:
    """The whole export. ``watermark`` ties the file to the case and the moment it left the device."""
    details = runtime.cases.details(case)
    return {
        "format": FORMAT,
        "watermark": {"case": case.pseudonym, "exported_at": exported_at.isoformat()},
        "case": {
            "pseudonym": case.pseudonym,
            "language": case.language,
            "age": case.age,
            "sex": case.sex,
            "area": details["area"],
            "abha_number": details["abha_number"],
            "created_at": case.created_at.isoformat(),
            "expires_at": case.expires_at.isoformat(),
        },
        "consents": [
            {"method": c.method, "notice_version": c.notice_version, "language": c.language, "at": c.at.isoformat()}
            for c in runtime.consents.list(case.id)
        ],
        "assessments": runtime.assessments.list(case.id),
        "attachments": _attachments(runtime, case.id),
        "not_included": NOT_INCLUDED,
    }
