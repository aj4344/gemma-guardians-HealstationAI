"""Log hygiene (PRIV-04, INV-4): no patient content in logs, whatever code logs it.

Redaction happens when a record is *created* (a log-record factory), not in a
handler, so every handler — console, files, test capture — only ever sees the
redacted record:

1. Patient strings registered for the current request or job (see
   ``security.context``) are replaced in the message, its arguments and any
   traceback. A middleware registers every string in a JSON request body, so
   an endpoint cannot forget to.
2. Patterns that identify a person (ABHA and Aadhaar numbers, phone numbers,
   e-mail addresses, coordinate pairs) are replaced wherever they appear.
3. Structured fields (``extra={"hs": {...}}``) are allowlisted by name, and
   their values must be short tokens or numbers: free text never passes.
4. The query string is removed from access-log lines, because GET parameters
   may carry symptoms or locations.
"""

from __future__ import annotations

import functools
import json
import logging
import re
import sys
from typing import Any

from healstation.security.context import WINDOW, current_request_id, sensitive_now, tokenize

REDACTED = "[redacted]"

# Names that may appear as structured fields. Keep this list to non-clinical facts.
ALLOWED_FIELDS = frozenset(
    {
        "event", "kind", "purpose", "stage", "status", "reason_code", "error_type", "job_type", "attempts",
        "size_bytes", "duration_ms", "queue_depth", "kek_source", "key_check", "mode", "method", "route", "status_code",
        "cases_erased", "files_removed", "uploads_abandoned", "jobs_pruned", "count", "stt_model", "device",
    }
)  # fmt: skip
_SAFE_TOKEN = re.compile(r"^[A-Za-z0-9_.:/+-]{0,64}$")

_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),  # e-mail
    re.compile(r"(?<!\d)\d{2}-\d{4}-\d{4}-\d{4}(?!\d)"),  # ABHA number, formatted
    re.compile(r"(?<!\d)\d{14}(?!\d)"),  # ABHA number, plain
    re.compile(r"(?<!\d)\d{4}[ -]\d{4}[ -]\d{4}(?!\d)"),  # Aadhaar-style, grouped
    re.compile(r"(?<![\w.])(?:\+?91[-\s]?)?[6-9]\d{9}(?!\d)"),  # Indian mobile number
    re.compile(r"-?\d{1,3}\.\d{4,}\s*[,;/ ]\s*-?\d{1,3}\.\d{4,}"),  # latitude, longitude
)

_original_factory = logging.getLogRecordFactory()
_installed = False


@functools.lru_cache(maxsize=2048)
def _fragment_regex(fragment: str) -> re.Pattern[str]:
    words = [re.escape(word) for word in fragment.split()]
    return re.compile(r"\s+".join(words), re.IGNORECASE)


def _redact_windows(text: str, windows: frozenset[tuple[str, ...]]) -> str:
    """Replace every run of words covered by a registered three-word window."""
    tokens = tokenize(text)
    if len(tokens) < WINDOW:
        return text
    covered = [False] * len(tokens)
    for i in range(len(tokens) - WINDOW + 1):
        if tuple(token for token, _, _ in tokens[i : i + WINDOW]) in windows:
            for j in range(i, i + WINDOW):
                covered[j] = True
    if not any(covered):
        return text
    out, cursor, i = [], 0, 0
    while i < len(tokens):
        if not covered[i]:
            i += 1
            continue
        j = i
        while j + 1 < len(tokens) and covered[j + 1]:
            j += 1
        out += [text[cursor : tokens[i][1]], REDACTED]
        cursor = tokens[j][2]
        i = j + 1
    out.append(text[cursor:])
    return "".join(out)


def redact(text: str) -> str:
    """Remove registered patient strings and identifying patterns from ``text``."""
    if not text:
        return text
    sensitive = sensitive_now()
    if sensitive.windows:
        text = _redact_windows(text, sensitive.windows)
    for phrase in sensitive.phrases:
        text = _fragment_regex(phrase).sub(REDACTED, text)
    for pattern in _PATTERNS:
        text = pattern.sub(REDACTED, text)
    return text


def _clean_fields(fields: Any) -> dict[str, Any]:
    if not isinstance(fields, dict):
        return {}
    clean: dict[str, Any] = {}
    for name, value in fields.items():
        if name not in ALLOWED_FIELDS:
            continue
        if isinstance(value, bool) or value is None or isinstance(value, (int, float)):
            clean[name] = value
        elif isinstance(value, str) and _SAFE_TOKEN.fullmatch(value):
            clean[name] = value
    return clean


def _strip_query(args: Any) -> Any:
    """uvicorn access lines: (client, method, path?query, http version, status)."""
    if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str):
        path = args[2].split("?", 1)[0]
        return (*args[:2], path, *args[3:])
    return args


def _record_factory(*args, **kwargs) -> logging.LogRecord:
    record = _original_factory(*args, **kwargs)
    if record.name == "uvicorn.access":
        record.args = _strip_query(record.args)
    # Format first, then redact the result: arguments may be exceptions or objects.
    try:
        message = record.getMessage()
    except Exception:
        message = str(record.msg)
    redacted = redact(message)
    if redacted != message or record.args:
        record.msg, record.args = redacted, ()
    if record.exc_info and record.exc_info[0] is not None and not record.exc_text:
        # Traceback text, formatted once here so no handler formats an unredacted one.
        record.exc_text = redact(logging.Formatter().formatException(record.exc_info))
    if record.stack_info:
        record.stack_info = redact(record.stack_info)
    return record


_original_make_record = logging.Logger.makeRecord


def _make_record(self, *args, **kwargs) -> logging.LogRecord:
    """``extra`` fields are merged into the record after the factory has run, so the
    structured fields are checked here, once they are on the record."""
    record = _original_make_record(self, *args, **kwargs)
    record.hs = _clean_fields(getattr(record, "hs", None))
    return record


class HygieneFormatter(logging.Formatter):
    """``time [LEVEL] logger [request id] message key=value ...``"""

    def format(self, record: logging.LogRecord) -> str:
        record.request_id = current_request_id()
        text = super().format(record)
        fields = getattr(record, "hs", None)
        if fields:
            text += " " + " ".join(f"{name}={value}" for name, value in fields.items())
        return text


class JsonFormatter(logging.Formatter):
    """One JSON object per line, for log shippers."""

    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = {
            "time": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "request_id": current_request_id(),
            "message": record.getMessage(),
        }
        entry.update(getattr(record, "hs", None) or {})
        if record.exc_info and record.exc_text:
            entry["exception"] = record.exc_text
        return json.dumps(entry, ensure_ascii=False)


_TEXT_FORMAT = "%(asctime)s [%(levelname)s] %(name)s [%(request_id)s]: %(message)s"


def configure_logging(level: int = logging.INFO, fmt: str = "text", stream=None) -> None:
    """Install redaction and a console handler. Safe to call more than once."""
    global _installed
    if not _installed:
        logging.setLogRecordFactory(_record_factory)
        logging.Logger.makeRecord = _make_record  # type: ignore[method-assign]
        _installed = True
    root = logging.getLogger()
    root.setLevel(level)
    if not any(getattr(h, "_healstation", False) for h in root.handlers):
        handler = logging.StreamHandler(stream or sys.stderr)
        handler._healstation = True  # type: ignore[attr-defined]
        handler.setFormatter(JsonFormatter() if fmt == "json" else HygieneFormatter(_TEXT_FORMAT, datefmt="%H:%M:%S"))
        root.addHandler(handler)
    # uvicorn would install its own, unredacted-format handlers; let it propagate to ours instead.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True
