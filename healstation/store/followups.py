"""Follow-up dates and outcomes (CASE-04).

A worker sets the day to see the patient again and later records how it went. Both are a date and one word from a
fixed list; neither is clinical text. When an outcome is recorded a de-identified row is kept for the quality
figures (QA-03): urgency, outcome, an age band, sex, language and the week, with no case id, place or facility, so
it survives the case being erased without leading back to anyone. Erasing a case clears the only link to its row.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import delete, func, select

from healstation.security.principal import Principal
from healstation.store.cases import CaseNotFound, CaseStore
from healstation.store.models import Assessment, Case, OutcomeStat
from healstation.triage.fast_path import URGENCY_RANK

OUTCOMES = ("admitted", "treated", "referred_on", "died", "unknown")
# India time: the day a worker means by "tomorrow".
IST = timezone(timedelta(hours=5, minutes=30))
# A group smaller than this is hidden in the quality figures, so a figure cannot point at a person.
MIN_CELL = 5
AGE_BANDS = ("0-4", "5-14", "15-44", "45-59", "60+", "unknown")


class FollowUpDateInvalid(ValueError):
    """The date is in the past, or after the day the record is deleted."""

    def __init__(self, earliest: date, latest: date):
        super().__init__("follow-up date out of range")
        self.earliest, self.latest = earliest, latest


@dataclass(frozen=True)
class FollowUp:
    case_id: str
    pseudonym: str | None
    age: int | None
    sex: str | None
    area: str | None
    urgency: str | None
    follow_up_on: date
    overdue: bool
    expires_at: datetime


def age_band(age: int | None) -> str:
    if age is None:
        return "unknown"
    if age < 5:
        return "0-4"
    if age < 15:
        return "5-14"
    if age < 45:
        return "15-44"
    if age < 60:
        return "45-59"
    return "60+"


def final_urgency(levels: Iterable[str | None]) -> str | None:
    """INV-2: the highest urgency any assessment of the case reported; ``None`` when nobody rated it (INV-3)."""
    found = [level for level in levels if level in URGENCY_RANK and level is not None]
    return max(found, key=URGENCY_RANK.__getitem__) if found else None


class FollowUpStore:
    def __init__(self, cases: CaseStore):
        self.cases = cases

    def today(self) -> date:
        return self.cases.clock().replace(tzinfo=timezone.utc).astimezone(IST).date()

    def window(self, case: Case) -> tuple[date, date]:
        latest = case.expires_at.replace(tzinfo=timezone.utc).astimezone(IST).date()
        return self.today(), latest

    def set_date(self, case_id: str, follow_up_on: date | None) -> Case:
        """Set or clear the follow-up day. It must fall between today and the day the record is deleted."""
        with self.cases.db.session() as session:
            case = session.get(Case, case_id)
            if case is None or case.status != "open":
                raise CaseNotFound(case_id)
            if follow_up_on is not None:
                earliest, latest = self.window(case)
                if not earliest <= follow_up_on <= latest:
                    raise FollowUpDateInvalid(earliest, latest)
            case.follow_up_on = follow_up_on
            session.flush()
            session.expunge(case)
            return case

    def record_outcome(self, case_id: str, outcome: str) -> Case:
        if outcome not in OUTCOMES:
            raise ValueError(outcome)
        now = self.cases.clock()
        with self.cases.db.session() as session:
            case = session.get(Case, case_id)
            if case is None or case.status != "open":
                raise CaseNotFound(case_id)
            urgency = final_urgency(session.scalars(select(Assessment.urgency).where(Assessment.case_id == case_id)))
            stat = session.get(OutcomeStat, case.outcome_stat_id) if case.outcome_stat_id else None
            if stat is None:
                stat = OutcomeStat(id=uuid.uuid4().hex)
                session.add(stat)
            today = self.today()
            iso = today.isocalendar()
            stat.recorded_on = today
            stat.week = f"{iso[0]}-W{iso[1]:02d}"
            stat.urgency = urgency or "unrated"
            stat.outcome = outcome
            stat.age_band = age_band(case.age)
            stat.sex = case.sex or "unknown"
            stat.language = case.language
            case.outcome = outcome
            case.outcome_at = now
            case.outcome_stat_id = stat.id
            session.flush()
            session.expunge(case)
            return case

    def pending(self, principal: Principal) -> list[FollowUp]:
        """The caller's follow-ups still waiting for an outcome, soonest first (overdue ones lead)."""
        today = self.today()
        with self.cases.db.session() as session:
            rows = session.scalars(
                select(Case)
                .where(Case.status == "open", Case.follow_up_on.is_not(None), Case.outcome.is_(None))
                .order_by(Case.follow_up_on, Case.created_at)
            ).all()
            visible = [c for c in rows if principal.may_open_case(c.created_by, c.facility_id)]
            levels = {
                case_id: final_urgency(urgencies)
                for case_id, urgencies in self._urgencies(session, [c.id for c in visible]).items()
            }
            for case in visible:
                session.expunge(case)
        result = []
        for case in visible:
            area = self.cases.details(case)["area"]
            result.append(
                FollowUp(
                    case_id=case.id,
                    pseudonym=case.pseudonym,
                    age=case.age,
                    sex=case.sex,
                    area=area,
                    urgency=levels.get(case.id),
                    follow_up_on=case.follow_up_on,
                    overdue=case.follow_up_on < today,
                    expires_at=case.expires_at,
                )
            )
        return result

    @staticmethod
    def _urgencies(session, case_ids: list[str]) -> dict[str, list[str | None]]:
        found: dict[str, list[str | None]] = {}
        if case_ids:
            for case_id, urgency in session.execute(
                select(Assessment.case_id, Assessment.urgency).where(Assessment.case_id.in_(case_ids))
            ):
                found.setdefault(case_id, []).append(urgency)
        return found

    def prune(self, days: int) -> int:
        cutoff = self.today() - timedelta(days=days)
        with self.cases.db.session() as session:
            return session.execute(delete(OutcomeStat).where(OutcomeStat.recorded_on < cutoff)).rowcount or 0

    def summary(self) -> dict:
        """Counts for medical officers and admins. Every group smaller than ``MIN_CELL`` is hidden (``None``)."""
        today = self.today()
        with self.cases.db.session() as session:
            table: dict[tuple[str, str], int] = {}
            for urgency, outcome, count in session.execute(
                select(OutcomeStat.urgency, OutcomeStat.outcome, func.count()).group_by(
                    OutcomeStat.urgency, OutcomeStat.outcome
                )
            ):
                table[(urgency, outcome)] = count
            waiting = session.scalar(
                select(func.count()).where(
                    Case.status == "open", Case.follow_up_on.is_not(None), Case.outcome.is_(None)
                )
            )
            overdue = session.scalar(
                select(func.count()).where(
                    Case.status == "open",
                    Case.follow_up_on.is_not(None),
                    Case.outcome.is_(None),
                    Case.follow_up_on < today,
                )
            )

        def shown(count: int) -> int | None:
            return count if count >= MIN_CELL else None

        urgencies = ("high", "medium", "low", "unrated")
        outcomes = {
            # No row total: with one hidden group, a total would give its size away by subtraction.
            urgency: {outcome: shown(table.get((urgency, outcome), 0)) for outcome in OUTCOMES}
            for urgency in urgencies
        }
        return {
            "min_group_size": MIN_CELL,
            "waiting_for_outcome": shown(waiting or 0),
            "overdue": shown(overdue or 0),
            "outcomes_by_urgency": outcomes,
        }
