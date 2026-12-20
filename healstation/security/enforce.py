"""The access decision for one request (IAM-02, IAM-03, IAM-04). Blocking: call it in a worker thread.

On a single-device installation (Mode A) the person at the device is the only user, so every request
runs as the local principal — unless they set a PIN, in which case the app must be unlocked first. In
hub mode (Mode B) a request is refused unless the policy table allows it for the signed-in user.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from healstation.runtime import Runtime
from healstation.security import policy
from healstation.security.principal import ANONYMOUS, LOCAL_PRINCIPAL, Principal

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
SESSION_COOKIE = "hs_session"
CSRF_HEADER = "x-csrf-token"


@dataclass
class Decision:
    principal: Principal
    rule: policy.Rule | None = None
    groups: dict = field(default_factory=dict)
    error: str | None = None  # a reason code when the request is refused
    token: str | None = None  # the session cookie value, when one was sent
    # Audit-log entry for a refusal that was an attempt at something sensitive
    audit_refusal: bool = False

    @property
    def allowed(self) -> bool:
        return self.error is None

    @property
    def object_ref(self) -> str | None:
        if "case_id" in self.groups:
            return f"case:{self.groups['case_id']}"
        if "user_id" in self.groups:
            return f"user:{self.groups['user_id']}"
        return None


def authorize(
    runtime: Runtime, method: str, path: str, token: str | None, csrf: str | None, direct_local: bool = False
) -> Decision:
    matched = policy.match(method, path)
    rule, groups = matched if matched else (None, {})

    hub = runtime.settings.is_hub
    # A single device has no accounts, and no sign-in unless its owner set a PIN (IAM-04).
    if not hub and not runtime.auth.pin_enabled():
        return Decision(LOCAL_PRINCIPAL, rule, groups, token=token)

    # Everything that is not the API (the web app's own files) is public: the sign-in screen has to load.
    if rule is None and not policy.is_api_path(path):
        return Decision(ANONYMOUS, None, {}, token=token)

    resolve = runtime.auth.resolve if hub else runtime.auth.resolve_device
    principal = (resolve(token) if token else None) or ANONYMOUS
    decision = Decision(principal, rule, groups, token=token)

    if rule is not None and rule.access == policy.PUBLIC:
        return decision
    # Figures with no patient data may be read by a scraper running on this machine itself (OPS-05).
    if rule is not None and rule.access == policy.METRICS and direct_local:
        return decision
    if not principal.authenticated:
        decision.error = "UNAUTHORIZED"
        return decision
    if rule is None:
        decision.error = "FORBIDDEN"  # an endpoint nobody listed is closed to everyone
        return decision

    # Cookie-authenticated requests that change anything must prove they come from the app (CSRF).
    if method not in SAFE_METHODS and not runtime.auth.csrf_ok(token or "", csrf):
        decision.error = "CSRF_FAILED"
        return decision

    access = rule.access
    allowed = {
        policy.SESSION: True,
        policy.CLINICAL: principal.is_clinical,
        policy.CASE: principal.is_clinical,
        policy.JOB: principal.is_clinical,
        policy.OVERSIGHT: principal.is_oversight,
        policy.REVIEW: principal.is_reviewer,
        policy.ADMIN: principal.is_admin,
        policy.METRICS: principal.is_admin,
    }[access]
    if not allowed:
        decision.error, decision.audit_refusal = "FORBIDDEN", True
        return decision

    if access in (policy.CASE, policy.JOB):
        case_id = groups.get("case_id")
        if access == policy.JOB:
            job = runtime.queue.get(groups["job_id"]) if _plausible(groups["job_id"]) else None
            case_id = job.case_id if job is not None else None
        info = runtime.cases.access_info(case_id) if case_id else None
        if info is None or not principal.may_open_case(*info):
            # The same answer as for a case that does not exist: the response must not reveal which ids are real.
            decision.error, decision.audit_refusal = "NOT_FOUND", True
            if access == policy.JOB:
                decision.groups = {}
    return decision


def _plausible(identifier: str) -> bool:
    return len(identifier) == 32 and all(c in "0123456789abcdef" for c in identifier)
