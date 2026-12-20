"""Stored problem-report snapshots (QA-04).

The snapshot arrives already scrubbed (``healstation.quality``) and is sealed with a store-level key. The row has a
date and a category in the clear for counting and expiry, and nothing else.
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta, timezone

from sqlalchemy import delete, func, select

from healstation.store.cases import CaseStore
from healstation.store.followups import IST
from healstation.store.models import ProblemReport


class ProblemReportStore:
    def __init__(self, cases: CaseStore):
        self.cases = cases

    def today(self) -> date:
        return self.cases.clock().replace(tzinfo=timezone.utc).astimezone(IST).date()

    def create(self, category: str, snapshot: dict) -> str:
        report_id = uuid.uuid4().hex
        with self.cases.db.session() as session:
            session.add(
                ProblemReport(
                    id=report_id,
                    created_on=self.today(),
                    category=category,
                    snapshot_enc=self.cases.keys.seal_report(report_id, snapshot),
                )
            )
        return report_id

    def list(self) -> list[dict]:
        """Newest first, each with its scrubbed snapshot."""
        with self.cases.db.session() as session:
            rows = session.scalars(
                select(ProblemReport).order_by(ProblemReport.created_on.desc(), ProblemReport.id)
            ).all()
        return [
            {
                "report_id": row.id,
                "created_on": row.created_on.isoformat(),
                "category": row.category,
                "snapshot": self.cases.keys.open_report(row.id, row.snapshot_enc),
            }
            for row in rows
        ]

    def count(self) -> int:
        with self.cases.db.session() as session:
            return session.scalar(select(func.count()).select_from(ProblemReport)) or 0

    def delete(self, report_id: str) -> bool:
        with self.cases.db.session() as session:
            return bool(session.execute(delete(ProblemReport).where(ProblemReport.id == report_id)).rowcount)

    def prune(self, days: int) -> int:
        cutoff = self.today() - timedelta(days=days)
        with self.cases.db.session() as session:
            return session.execute(delete(ProblemReport).where(ProblemReport.created_on < cutoff)).rowcount or 0
