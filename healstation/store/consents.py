"""Consent records (PRIV-05): who agreed, to which notice, how, and when."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select

from healstation.consent.notice import EMERGENCY_EXCEPTION, METHODS
from healstation.store.cases import CaseStore, new_id
from healstation.store.models import Consent


@dataclass(frozen=True)
class ConsentView:
    method: str
    notice_version: str
    language: str
    recorded_by: str | None
    at: datetime


def _view(row: Consent) -> ConsentView:
    return ConsentView(row.method, row.notice_version, row.language, row.recorded_by, row.at)


class ConsentStore:
    def __init__(self, cases: CaseStore) -> None:
        self.cases = cases

    def record(
        self, case_id: str, *, method: str, notice_version: str, language: str, recorded_by: str | None
    ) -> ConsentView:
        """A person recorded that the patient agreed. The emergency exception is not theirs to record."""
        if method not in METHODS:
            raise ValueError(f"unknown consent method {method!r}")
        return self._add(case_id, method, notice_version, language, recorded_by)

    def record_emergency_exception(
        self, case_id: str, *, notice_version: str, language: str, recorded_by: str | None
    ) -> ConsentView:
        """The safety rules found an emergency, so the assessment went ahead without consent (vital interest).
        Recorded once per case: the audit log has one entry per assessment."""
        for existing in self.list(case_id):
            if existing.method == EMERGENCY_EXCEPTION:
                return existing
        return self._add(case_id, EMERGENCY_EXCEPTION, notice_version, language, recorded_by)

    def _add(self, case_id, method, notice_version, language, recorded_by) -> ConsentView:
        row = Consent(
            id=new_id(),
            case_id=case_id,
            notice_version=notice_version,
            method=method,
            language=language,
            recorded_by=recorded_by,
            at=self.cases.clock(),
        )
        with self.cases.db.session() as session:
            session.add(row)
            session.flush()
            return _view(row)

    def list(self, case_id: str) -> list[ConsentView]:
        with self.cases.db.session() as session:
            rows = session.scalars(select(Consent).where(Consent.case_id == case_id).order_by(Consent.at, Consent.id))
            return [_view(row) for row in rows]

    def has_consent(self, case_id: str) -> bool:
        """A person recorded the patient's agreement (the emergency exception does not count)."""
        return any(view.method in METHODS for view in self.list(case_id))

    def status(self, case_id: str) -> str:
        """``recorded``, ``emergency_exception`` or ``missing``."""
        views = self.list(case_id)
        if any(view.method in METHODS for view in views):
            return "recorded"
        if any(view.method == EMERGENCY_EXCEPTION for view in views):
            return EMERGENCY_EXCEPTION
        return "missing"
