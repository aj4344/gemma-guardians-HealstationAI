"""Who may call which endpoint (IAM-03), in one table.

Every route the application serves under ``/api`` (and its API docs) is listed here with the level
of access it needs and, where it matters, the audit action it produces. A request whose path matches
no rule is refused: forgetting to list a new endpoint locks it down instead of leaving it open, and
``tests/test_access_matrix.py`` fails if a registered route has no rule.

Access levels
    public      anyone, signed in or not
    session     any signed-in user
    clinical    health worker or medical officer (not admin)
    case        clinical, and the case in the path must be one the user may open
    job         clinical, and the job's case must be one the user may open
    oversight   medical officer or admin (de-identified quality figures)
    review      medical officer (scrubbed problem-report snapshots: they hold symptom text, so not an admin)
    admin       admin
    metrics     admin, or a request made directly on this machine (a local scraper); never a clinical user alone
"""

from __future__ import annotations

import re
from dataclasses import dataclass

PUBLIC, SESSION, CLINICAL, CASE, JOB, OVERSIGHT, REVIEW, ADMIN, METRICS = (
    "public",
    "session",
    "clinical",
    "case",
    "job",
    "oversight",
    "review",
    "admin",
    "metrics",
)
ACCESS_LEVELS = (PUBLIC, SESSION, CLINICAL, CASE, JOB, OVERSIGHT, REVIEW, ADMIN, METRICS)

_CASE = r"/api/v2/cases/(?P<case_id>[0-9a-zA-Z_-]{1,64})"


@dataclass(frozen=True)
class Rule:
    methods: frozenset[str]
    pattern: re.Pattern
    access: str
    audit: str | None = None  # action recorded in the audit log when the request is handled or refused

    def match(self, method: str, path: str) -> dict | None:
        if method not in self.methods:
            return None
        found = self.pattern.fullmatch(path)
        return None if found is None else found.groupdict()


def _rule(methods: str, pattern: str, access: str, audit: str | None = None) -> Rule:
    return Rule(frozenset(methods.split("|")), re.compile(pattern), access, audit)


RULES: tuple[Rule, ...] = (
    # ── no sign-in needed ────────────────────────────────────────────────────
    _rule("GET", r"/api", PUBLIC),
    _rule("GET", r"/api/v2/health/live", PUBLIC),
    _rule("POST", r"/api/v2/auth/login", PUBLIC),
    _rule("GET", r"/api/v2/auth/me", PUBLIC),
    _rule("POST", r"/api/v2/auth/unlock", PUBLIC),
    # ── any signed-in user ───────────────────────────────────────────────────
    _rule("GET", r"/api/v2/health/ready", SESSION),
    _rule("POST", r"/api/v2/auth/logout", SESSION, "user.logout"),
    _rule("POST", r"/api/v2/auth/lock", SESSION, "device.lock"),
    _rule("POST", r"/api/v2/auth/password", SESSION, "user.password_change"),
    _rule("GET", r"/api/v2/consent/notice", SESSION),
    _rule("GET", r"/api/v2/first-aid", SESSION),
    _rule("GET", r"/api/v2/follow-ups", CLINICAL),
    # ── cases ────────────────────────────────────────────────────────────────
    _rule("POST", r"/api/v2/cases", CLINICAL, "case.create"),
    _rule("GET", _CASE, CASE, "case.view"),
    _rule("DELETE", _CASE, CASE, "case.erase"),
    _rule("GET", _CASE + r"/consent", CASE),
    _rule("POST", _CASE + r"/consent", CASE, "consent.record"),
    _rule("GET", _CASE + r"/export/preview", CASE),
    _rule("POST", _CASE + r"/export", CASE, "export.case"),
    _rule("GET", _CASE + r"/referral/preview", CASE),
    _rule("POST", _CASE + r"/referral", CASE, "referral.export"),
    _rule("POST", _CASE + r"/assess", CASE, "case.assess"),
    _rule("GET", _CASE + r"/assessments", CASE, "assessment.view"),
    _rule("GET", _CASE + r"/assessments/[0-9a-zA-Z_-]{1,64}/speech", CASE),
    _rule("POST", _CASE + r"/assessments/[0-9a-zA-Z_-]{1,64}/problem-report/preview", CASE),
    _rule("POST", _CASE + r"/assessments/[0-9a-zA-Z_-]{1,64}/problem-report", CASE, "problem_report.create"),
    _rule("GET", _CASE + r"/assist", CASE),
    _rule("GET", _CASE + r"/first-aid", CASE),
    _rule("PUT", _CASE + r"/follow-up", CASE, "followup.set"),
    _rule("PUT", _CASE + r"/outcome", CASE, "outcome.record"),
    _rule("GET", _CASE + r"/attachments", CASE),
    _rule("POST", _CASE + r"/attachments", CASE, "attachment.upload"),
    _rule("GET", _CASE + r"/attachments/[0-9a-zA-Z_-]{1,64}", CASE),
    _rule("DELETE", _CASE + r"/attachments/[0-9a-zA-Z_-]{1,64}", CASE, "attachment.delete"),
    _rule("GET", _CASE + r"/attachments/[0-9a-zA-Z_-]{1,64}/labs", CASE),
    _rule("GET", _CASE + r"/imaging", CASE),
    _rule("GET", _CASE + r"/imaging/[0-9a-zA-Z_-]{1,64}/export", CASE, "export.imaging"),
    _rule("GET", _CASE + r"/imaging/[0-9a-zA-Z_-]{1,64}/slices/[0-9]{1,6}", CASE),
    _rule("POST", _CASE + r"/transcriptions", CASE, "recording.upload"),
    # ── jobs ─────────────────────────────────────────────────────────────────
    _rule("GET", r"/api/v2/jobs/(?P<job_id>[0-9a-zA-Z_-]{1,64})", JOB),
    _rule("GET", r"/api/v2/jobs/(?P<job_id>[0-9a-zA-Z_-]{1,64})/events", JOB),
    # ── quality figures: not for health workers (IAM-03) ─────────────────────
    _rule("GET", r"/api/v2/quality/fairness", OVERSIGHT),
    _rule("GET", r"/api/v2/quality/outcomes", OVERSIGHT),
    _rule("GET", r"/api/v2/quality/problem-reports", REVIEW, "problem_report.view"),
    _rule("GET", r"/api/v2/quality/problem-reports/export", REVIEW, "problem_report.export"),
    _rule("DELETE", r"/api/v2/quality/problem-reports/[0-9a-f]{32}", REVIEW, "problem_report.delete"),
    # ── administration: accounts, the audit log, the API documentation ───────
    _rule("GET", r"/api/v2/admin/users", ADMIN),
    _rule("POST", r"/api/v2/admin/users", ADMIN, "user.create"),
    _rule("PATCH", r"/api/v2/admin/users/(?P<user_id>[0-9a-f]{32})", ADMIN, "user.update"),
    _rule("POST", r"/api/v2/admin/users/(?P<user_id>[0-9a-f]{32})/unlock", ADMIN, "user.unlock"),
    _rule("GET", r"/api/v2/admin/audit", ADMIN),
    _rule("GET", r"/api/v2/admin/audit/verify", ADMIN, "audit.verify"),
    _rule("GET", r"/api/v2/metrics", METRICS),
    _rule("GET", r"/docs|/docs/oauth2-redirect|/redoc|/openapi\.json", ADMIN),
    # ── the original /api endpoints (deprecated; removed in 1.1) ─────────────
    _rule("GET", r"/api/(stt-health|ollama-status|ollama-health|health-check|emergency-info)", SESSION),
    _rule(
        "POST",
        r"/api/(transcribe-audio|get-doctor-response|emergency-triage|emergency-triage/quick|emergency-hospitals"
        r"|search-doctors|search-doctors-by-city)",
        CLINICAL,
    ),
    _rule("GET", r"/api/(emergency-triage/quick|voices|audio/[^/]+|audio-status/[^/]+)", CLINICAL),
)


def is_api_path(path: str) -> bool:
    return path == "/api" or path.startswith("/api/")


def match(method: str, path: str) -> tuple[Rule, dict] | None:
    """The rule for this request, or None (which the caller must treat as 'refuse')."""
    method = "GET" if method == "HEAD" else method
    for rule in RULES:
        groups = rule.match(method, path)
        if groups is not None:
            return rule, groups
    return None
