"""Retention and clean-up (ING-09, PRIV-02).

Runs at startup and every SWEEP_INTERVAL_SECONDS:
- crypto-shreds cases past their expiry;
- removes partial uploads, orphaned blobs and directories of erased cases
  (at startup at once: nothing can still be writing; later only once stale);
- prunes finished jobs and idempotency records after a day;
- deletes spoken-response audio past AUDIO_RETENTION_SECONDS (sealed replies, and the older plain files of v1);
- deletes de-identified follow-up outcomes past OUTCOME_STATS_RETENTION_DAYS;
- deletes problem-report snapshots past PROBLEM_REPORT_RETENTION_DAYS.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from datetime import timedelta
from typing import TYPE_CHECKING

from sqlalchemy import delete, select

from healstation.ingest.service import QUARANTINED, RECEIVING
from healstation.store.blobs import PARTIAL_SUFFIX
from healstation.store.models import Attachment, Derivative, IdempotencyKey, SpokenResponse

if TYPE_CHECKING:
    from healstation.runtime import Runtime

logger = logging.getLogger("healstation.store")

# A file nobody has written to for this long is not an upload in progress.
STALE_FILE_SECONDS = 15 * 60
# An upload row still RECEIVING after this long never finished. Much longer than
# the file window: a 300 MB scan over a rural link can legitimately take a while.
STALE_UPLOAD_SECONDS = 2 * 60 * 60
FINISHED_JOB_DAYS = 1


class Sweeper:
    def __init__(self, runtime: Runtime, audio_cleanup: Callable[[], None] | None = None):
        self.runtime = runtime
        self.audio_cleanup = audio_cleanup

    def sweep(self, *, startup: bool = False) -> dict[str, int]:
        counts = {
            "cases_erased": 0,
            "files_removed": 0,
            "uploads_abandoned": 0,
            "jobs_pruned": 0,
            "outcomes_pruned": 0,
            "reports_pruned": 0,
            "speech_pruned": 0,
        }
        cases = self.runtime.cases
        for case_id in cases.expired_case_ids():
            if cases.erase(case_id):
                counts["cases_erased"] += 1

        counts["uploads_abandoned"] = self._abandoned_uploads(startup)
        counts["files_removed"] = self._orphan_files(startup)

        now = self.runtime.clock()
        counts["jobs_pruned"] = self.runtime.queue.prune(now - timedelta(days=FINISHED_JOB_DAYS))
        with cases.db.session() as session:
            session.execute(delete(IdempotencyKey).where(IdempotencyKey.created_at < now - timedelta(days=1)))
        counts["outcomes_pruned"] = self.runtime.follow_ups.prune(self.runtime.settings.outcome_stats_retention_days)
        counts["reports_pruned"] = self.runtime.problem_reports.prune(
            self.runtime.settings.problem_report_retention_days
        )
        counts["speech_pruned"] = self.runtime.spoken.prune()
        if self.audio_cleanup is not None:
            self.audio_cleanup()
        if any(counts.values()):
            logger.info("Sweep finished", extra={"hs": counts})
        return counts

    def _abandoned_uploads(self, startup: bool) -> int:
        """Uploads still RECEIVING after a restart (or for a long time) never finished."""
        cutoff = self.runtime.clock() - timedelta(seconds=0 if startup else STALE_UPLOAD_SECONDS)
        with self.runtime.db.session() as session:
            rows = session.scalars(
                select(Attachment).where(Attachment.stage == RECEIVING, Attachment.updated_at <= cutoff)
            ).all()
            for row in rows:
                session.delete(row)
            return len(rows)

    def _orphan_files(self, startup: bool) -> int:
        blobs = self.runtime.blobs
        open_cases = self.runtime.cases.open_case_ids()
        with self.runtime.db.session() as session:
            referenced = {
                blob_id
                for blob_id in session.scalars(select(Attachment.raw_blob_id)).all()
                + session.scalars(select(Derivative.blob_id)).all()
                + session.scalars(select(SpokenResponse.id)).all()
                if blob_id
            }
        removed = 0
        stale_before = time.time() - STALE_FILE_SECONDS
        for case_id in list(blobs.iter_case_ids()):
            if case_id not in open_cases:
                blobs.delete_case(case_id)  # erased, expired or never created
                removed += 1
        for _case_id, blob_id, path in list(blobs.iter_files()):
            try:
                fresh = path.stat().st_mtime > stale_before
            except FileNotFoundError:
                continue
            if fresh and not startup:
                continue  # may still be being written
            if path.name.endswith(PARTIAL_SUFFIX) or blob_id not in referenced:
                path.unlink(missing_ok=True)
                removed += 1
        return removed

    def redispatch(self) -> int:
        """Start processing uploads that were left QUARANTINED while the queue was full."""
        with self.runtime.db.session() as session:
            waiting = session.scalars(
                select(Attachment).where(Attachment.stage == QUARANTINED, Attachment.job_id.is_(None))
            ).all()
        started = 0
        for attachment in waiting:
            if self.runtime.dispatch_attachment(attachment) is None:
                break
            started += 1
        return started
