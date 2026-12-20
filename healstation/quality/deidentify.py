"""Best-effort removal of direct identifiers from the free text of a problem report (QA-04).

What it removes: e-mail addresses, links, dates, runs of six or more digits (phone, ABHA and Aadhaar numbers, in
any script's digits), and the exact identifiers this case holds (its pseudonym, area, ABHA number).

What it CANNOT remove: a person's name or a village mentioned in passing. Names are not recognisable by rule, in
three scripts, offline. The worker therefore sees the scrubbed text before anything is stored, can edit it, and is
told to take out names; the preview exists for that. The snapshot is also encrypted at rest and expires.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_LINK = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
# 12/03/2026, 12-3-26, 12.03.2026: a date can identify an event. Vitals such as 140/90 are not matched.
_DATE = re.compile(r"(?<!\d)\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}(?!\d)")
# Six or more digits, allowing spaces and dashes between them: phone numbers, ABHA (14), Aadhaar (12).
_LONG_NUMBER = re.compile(r"(?<!\d)(?:\d[\s-]?){5,}\d(?!\d)")

REMOVED = "[removed]"
MAX_KNOWN_LENGTH = 3


def scrub(text: str | None, known: Iterable[str | None] = (), limit: int = 2000) -> str:
    """The text with direct identifiers replaced by ``[removed]``, cut to ``limit`` characters."""
    result = str(text or "").strip()
    for identifier in known:
        value = (identifier or "").strip()
        if len(value) >= MAX_KNOWN_LENGTH:
            result = re.sub(re.escape(value), REMOVED, result, flags=re.IGNORECASE)
    for pattern in (_EMAIL, _LINK, _DATE, _LONG_NUMBER):
        result = pattern.sub(REMOVED, result)
    return result[:limit]
