"""Who is making a request, and what each role may do (IAM-01, IAM-03)."""

from __future__ import annotations

from dataclasses import dataclass

HEALTH_WORKER = "health_worker"
MEDICAL_OFFICER = "medical_officer"
ADMIN = "admin"
LOCAL = "local"  # the person at a single-device installation (Mode A)
ROLES = (HEALTH_WORKER, MEDICAL_OFFICER, ADMIN)

# Roles that may read and write patient records. An admin manages accounts and settings but is
# deliberately not here: administering a clinic's tablets does not entitle anyone to its patients.
CLINICAL_ROLES = frozenset({HEALTH_WORKER, MEDICAL_OFFICER, LOCAL})
ADMIN_ROLES = frozenset({ADMIN, LOCAL})
# De-identified quality and fairness figures (IAM-03).
OVERSIGHT_ROLES = frozenset({MEDICAL_OFFICER, ADMIN, LOCAL})
# Scrubbed problem-report snapshots hold symptom text, so they follow the clinical rule, not the oversight one: an
# admin does not read them (QA-04, IAM-03).
REVIEWER_ROLES = frozenset({MEDICAL_OFFICER, LOCAL})


@dataclass(frozen=True)
class Principal:
    id: str
    role: str
    username: str | None = None
    facility_id: str | None = None
    # How the request was authenticated: a user session, the device itself, or not at all.
    kind: str = "anonymous"  # user | local | anonymous

    @property
    def authenticated(self) -> bool:
        return self.kind != "anonymous"

    @property
    def is_clinical(self) -> bool:
        return self.role in CLINICAL_ROLES

    @property
    def is_admin(self) -> bool:
        return self.role in ADMIN_ROLES

    @property
    def is_oversight(self) -> bool:
        return self.role in OVERSIGHT_ROLES

    @property
    def is_reviewer(self) -> bool:
        return self.role in REVIEWER_ROLES

    def may_open_case(self, created_by: str | None, facility_id: str | None) -> bool:
        """Workers open the cases they created; medical officers also open their facility's cases."""
        if not self.is_clinical:
            return False
        if self.kind == "local":
            return True
        if created_by is not None and created_by == self.id:
            return True
        return self.role == MEDICAL_OFFICER and self.facility_id is not None and facility_id == self.facility_id


ANONYMOUS = Principal(id="anonymous", role="anonymous", kind="anonymous")
LOCAL_PRINCIPAL = Principal(id="local", role=LOCAL, username="local", kind="local")
