"""A small in-process metrics registry that renders the Prometheus text format (OPS-05).

Why not a client library: the point of this module is a guarantee, and a guarantee is easier to read in
~150 lines than to audit in a dependency. The guarantee: **no label value can be free text.** Every label
of every metric has a closed vocabulary declared below; a value outside it is recorded as ``other``, so a
caller that passes something unexpected (a symptom, a file name, an exception message) puts a counter
under ``other`` and nothing else. Nothing here ever takes a case, user, job or file identifier.

Also deliberate, and the reason some obvious metrics are missing:

* No urgency counter and no per-case or per-user figure. An administrator may read these metrics but, by
  IAM-03, may not read clinical content; a HIGH counter scraped every few seconds on a one-worker clinic
  would tell them when a patient was assessed as an emergency.
* The HTTP counter has the method and the status class only, never the path (paths carry case ids).
"""

from __future__ import annotations

import re
import threading
import time
from collections.abc import Iterable, Mapping

OTHER = "other"
_SAFE_VALUE = re.compile(r"^[A-Za-z0-9_.:+-]{1,48}$")

# Closed vocabularies. A test checks JOB_TYPES against the job types the runtime registers, so adding a
# job type without updating this list fails the build instead of silently reporting it as "other".
JOB_TYPES = frozenset({"assess", "process_image", "process_pdf", "process_dicom", "transcribe", "vision_assist"})
JOB_STATUSES = frozenset({"SUCCEEDED", "FAILED", "TIMED_OUT", "CANCELLED"})
UPLOAD_KINDS = frozenset({"audio", "image", "pdf", "dicom"})
HTTP_METHODS = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE"})
STATUS_CLASSES = frozenset({"2xx", "3xx", "4xx", "5xx"})
BACKUP_OUTCOMES = frozenset({"ok", "failed"})

JOB_BUCKETS = (0.1, 0.5, 1, 2, 5, 10, 30, 60, 120, 300, 600)
FAST_PATH_BUCKETS = (0.001, 0.005, 0.01, 0.05, 0.1, 0.3, 1)


def reason_codes() -> frozenset[str]:
    from healstation.api.errors import REASON_CODES  # imported late: errors imports a lot

    return frozenset(REASON_CODES)


class _Spec:
    def __init__(self, kind: str, help_text: str, labels: Mapping[str, Iterable[str] | None], buckets=()):
        self.kind = kind
        self.help = help_text
        # None means "fetch the vocabulary when needed" (reason codes).
        self.labels = {name: (None if values is None else frozenset(values)) for name, values in labels.items()}
        self.buckets = tuple(buckets)

    def allowed(self, label: str) -> frozenset[str]:
        values = self.labels[label]
        return reason_codes() if values is None else values


SPECS: dict[str, _Spec] = {
    "healstation_http_requests_total": _Spec(
        "counter",
        "API responses, by method and status class.",
        {"method": HTTP_METHODS, "status_class": STATUS_CLASSES},
    ),
    "healstation_jobs_finished_total": _Spec(
        "counter", "Background jobs that reached an end state.", {"job_type": JOB_TYPES, "status": JOB_STATUSES}
    ),
    "healstation_queue_full_total": _Spec(
        "counter", "Jobs refused because the queue was full (HTTP 429).", {"job_type": JOB_TYPES}
    ),
    "healstation_upload_rejections_total": _Spec(
        "counter", "Uploads refused, by file kind and reason code.", {"kind": UPLOAD_KINDS, "reason_code": None}
    ),
    "healstation_backups_total": _Spec(
        "counter", "Backups attempted by the nightly schedule.", {"outcome": BACKUP_OUTCOMES}
    ),
    "healstation_job_duration_seconds": _Spec(
        "histogram", "Time a job spent running.", {"job_type": JOB_TYPES}, JOB_BUCKETS
    ),
    "healstation_fast_path_seconds": _Spec(
        "histogram", "Time the emergency fast path took (RES-01: p95 under 0.3 s).", {}, FAST_PATH_BUCKETS
    ),
}


def _clean(spec: _Spec, labels: Mapping[str, str]) -> tuple[tuple[str, str], ...]:
    """Label values in the declared order; anything outside the vocabulary becomes ``other``."""
    clean = []
    for name in spec.labels:
        value = str(labels.get(name, OTHER))
        clean.append((name, value if value in spec.allowed(name) else OTHER))
    return tuple(clean)


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _line(name: str, labels: tuple[tuple[str, str], ...], value) -> str:
    # Belt and braces: a value that is not a short token never reaches the output, whatever the vocabulary says.
    if not all(_SAFE_VALUE.fullmatch(v) for _, v in labels):
        raise ValueError("metric label is not a short token")  # a bug; never print the value
    body = ",".join(f'{key}="{_escape(val)}"' for key, val in labels)
    return f"{name}{{{body}}} {value}" if body else f"{name} {value}"


class Metrics:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: dict[tuple[str, tuple], float] = {}
        # histogram → (labels) → (bucket counts, sum, count)
        self._histograms: dict[tuple[str, tuple], tuple[list[int], float, int]] = {}
        self.started = time.monotonic()

    def count(self, name: str, **labels: str) -> None:
        spec = SPECS[name]
        assert spec.kind == "counter", name
        key = (name, _clean(spec, labels))
        with self._lock:
            self._counters[key] = self._counters.get(key, 0) + 1

    def observe(self, name: str, seconds: float, **labels: str) -> None:
        spec = SPECS[name]
        assert spec.kind == "histogram", name
        key = (name, _clean(spec, labels))
        with self._lock:
            buckets, total, count = self._histograms.get(key) or ([0] * len(spec.buckets), 0.0, 0)
            for i, bound in enumerate(spec.buckets):
                if seconds <= bound:
                    buckets[i] += 1
            self._histograms[key] = (buckets, total + seconds, count + 1)

    def value(self, name: str, **labels: str) -> float:
        """For tests and the readiness probe: the current count under these labels."""
        return self._counters.get((name, _clean(SPECS[name], labels)), 0)

    # ── rendering ────────────────────────────────────────────────────────────
    def render(self, gauges: Iterable[tuple[str, str, list[tuple[Mapping[str, str], float]]]] = ()) -> str:
        """Prometheus text. ``gauges`` are (name, help, [(labels, value)]) read at scrape time by the caller."""
        out: list[str] = []
        with self._lock:
            counters = dict(self._counters)
            histograms = {k: (list(v[0]), v[1], v[2]) for k, v in self._histograms.items()}
        for name, spec in SPECS.items():
            out += [f"# HELP {name} {spec.help}", f"# TYPE {name} {spec.kind}"]
            if spec.kind == "counter":
                series = sorted((labels, value) for (n, labels), value in counters.items() if n == name)
                out += [_line(name, labels, int(value)) for labels, value in series]
                continue
            for (n, labels), (buckets, total, count) in sorted(histograms.items()):
                if n != name:
                    continue
                for bound, in_bucket in zip(spec.buckets, buckets, strict=True):
                    out.append(_line(f"{name}_bucket", (*labels, ("le", f"{bound:g}")), in_bucket))
                out.append(_line(f"{name}_bucket", (*labels, ("le", "+Inf")), count))
                out.append(_line(f"{name}_sum", labels, f"{total:.6f}"))
                out.append(_line(f"{name}_count", labels, count))
        for name, help_text, samples in gauges:
            out += [f"# HELP {name} {help_text}", f"# TYPE {name} gauge"]
            for labels, value in samples:
                pairs = tuple((key, str(val)) for key, val in labels.items())
                out.append(_line(name, pairs, value))
        return "\n".join(out) + "\n"
