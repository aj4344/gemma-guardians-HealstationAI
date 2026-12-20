"""Process-wide services for the v2 API: the case store, the job queue, the sweeper.

One Runtime per process (ADR-002). The app starts it at startup; tests build
their own with a temporary data directory and key.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from datetime import datetime

from fastapi import Request

from healstation.backup import BackupService, backup_key
from healstation.evaluation.imaging import signoff_recorded
from healstation.ingest.malware import build_scanner
from healstation.ingest.service import QUARANTINED, AttachmentService, StorageGuard
from healstation.jobs.queue import JobQueue, QueueFull
from healstation.labs.service import CaseLabs
from healstation.observability.metrics import Metrics
from healstation.security.audit import AuditLog
from healstation.security.auth import AuthService
from healstation.settings import Settings
from healstation.speech import response_audio
from healstation.store.assessments import AssessmentStore
from healstation.store.blobs import BlobStore
from healstation.store.cases import CaseStore
from healstation.store.consents import ConsentStore
from healstation.store.crypto import KekSettings, load_kek
from healstation.store.db import Database
from healstation.store.followups import FollowUpStore
from healstation.store.idempotency import IdempotencyStore
from healstation.store.keycheck import verify_key
from healstation.store.keys import KeyService
from healstation.store.models import utcnow
from healstation.store.problem_reports import ProblemReportStore
from healstation.store.retention import Sweeper
from healstation.store.speech import SpokenResponseStore
from healstation.vision.service import CaseVision

logger = logging.getLogger("healstation")


class Runtime:
    def __init__(
        self,
        settings: Settings | None = None,
        *,
        kek: bytes | None = None,
        clock: Callable[[], datetime] = utcnow,
        password_hasher=None,
    ):
        self.settings = settings or Settings()
        self.clock = clock
        self.settings.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        if kek is None:
            kek, source = load_kek(
                KekSettings(
                    env_value=self.settings.kek_env,
                    file=self.settings.kek_file,
                    use_keyring=self.settings.kek_use_keyring,
                    auto_create=self.settings.kek_auto_create,
                )
            )
            logger.info("Key-encryption key loaded", extra={"hs": {"kek_source": source}})
        self.db = Database(self.settings.db_path)
        self.db.migrate()
        key_state = verify_key(self.settings.data_dir, self.db, kek)  # raises KeyMismatchError for the wrong key
        logger.info("Key checked against the data", extra={"hs": {"key_check": key_state}})
        self.keys = KeyService(kek)
        self.audit = AuditLog(self.db, self.keys.audit_key, clock=clock)
        self.auth = AuthService(self.db, kek, self.settings, clock=clock, hasher=password_hasher)
        self.blobs = BlobStore(self.settings.data_dir)
        self.cases = CaseStore(self.db, self.keys, self.blobs, self.settings, clock=clock)
        self.storage = StorageGuard(self.settings, self.blobs.usage_bytes)
        self.metrics = Metrics()
        self.attachments = AttachmentService(self.cases, self.settings, self.storage)
        self.attachments.metrics = self.metrics
        self.assessments = AssessmentStore(self.cases)
        self.consents = ConsentStore(self.cases)
        self.follow_ups = FollowUpStore(self.cases)
        self.problem_reports = ProblemReportStore(self.cases)
        self.spoken = SpokenResponseStore(self.cases, self.settings.audio_retention_seconds)
        self.labs = CaseLabs(self.attachments, self.settings)
        self.vision = CaseVision(self.attachments, self.settings)
        self.idempotency = IdempotencyStore(self.cases)
        self.queue = JobQueue(
            self.cases, self.settings.pools, self.settings.max_queue_depth, clock=clock, metrics=self.metrics
        )
        self.malware_scanner = build_scanner(self.settings)
        self.sweeper = Sweeper(self, audio_cleanup=response_audio.cleanup_old_audio_files)
        self.backups = BackupService(self.settings, backup_key(kek), metrics=self.metrics, audit=self.audit)
        self._stop_event = threading.Event()
        self._maintenance: threading.Thread | None = None
        self.cases.before_erase.append(self.queue.cancel_case)
        self._register_jobs()
        self.attachments.on_quarantined = self.dispatch_attachment
        self.attachments.processors = set(self.ATTACHMENT_JOBS)
        self._started = False

    # (attachment kind, purpose) → job type that processes it
    ATTACHMENT_JOBS = {
        ("image", "attachment"): "process_image",
        ("pdf", "attachment"): "process_pdf",
        ("dicom", "attachment"): "process_dicom",
        ("audio", "transcription"): "transcribe",
    }

    def _register_jobs(self) -> None:
        from healstation.jobs.assessment import assessment_spec
        from healstation.jobs.attachments import image_spec, transcription_spec
        from healstation.jobs.documents import pdf_spec
        from healstation.jobs.imaging import dicom_spec
        from healstation.jobs.vision import assist_spec

        self.queue.register("assess", assessment_spec(self))
        self.queue.register("process_image", image_spec(self))
        self.queue.register("process_pdf", pdf_spec(self))
        self.queue.register("process_dicom", dicom_spec(self))
        self.queue.register("transcribe", transcription_spec(self))
        self.queue.register("vision_assist", assist_spec(self))

    def dispatch_attachment(self, attachment) -> str | None:
        """Start processing a quarantined upload. When the queue is full it stays
        QUARANTINED and the maintenance loop dispatches it later."""
        job_type = self.ATTACHMENT_JOBS.get((attachment.kind, attachment.purpose))
        if job_type is None or job_type not in self.queue.specs:
            return None
        try:
            job_id = self.queue.submit(
                job_type, attachment.case_id, {"attachment_id": attachment.id}, ref_id=attachment.id
            )
        except QueueFull:
            return None
        self.attachments.set_stage(attachment.id, QUARANTINED, job_id=job_id)
        attachment.job_id = job_id
        return job_id

    def dispatch_assist(self, case_id: str, attachment_id: str) -> None:
        """Queue the model's reading of a finished photo or scan, when the assist is on (IMGX-08).

        With the assist off this does nothing at all: no job, no model call. The assist is optional, so a full
        queue or any error here never affects the upload, which is already READY."""
        if not self.vision.enabled:
            return
        try:
            attachment = self.attachments.get(case_id, attachment_id)
            if attachment is None or not self.vision.candidates(attachment):
                return
            self.vision.set_state(attachment, "queued")
            try:
                self.queue.submit("vision_assist", case_id, {"attachment_id": attachment_id}, ref_id=attachment_id)
            except QueueFull:
                self.vision.set_state(attachment, "not_started")
        except Exception as error:  # e.g. the case was erased meanwhile
            logger.warning("Picture reading not started", extra={"hs": {"error_type": type(error).__name__}})

    def start(self) -> None:
        if self._started:
            return
        if self.vision.enabled and not signoff_recorded():
            logger.warning(
                "ENABLE_IMAGING_ASSIST is on, but the validation required by PRD QA-05 has not been signed off "
                "(eval/imaging/README.md). Its observations are unvalidated."
            )
        # Nothing can still be writing at startup: remove what a crash left behind first (ING-09).
        self.sweeper.sweep(startup=True)
        self.queue.start()
        self.sweeper.redispatch()
        self._stop_event.clear()
        self._maintenance = threading.Thread(target=self._maintain, name="hs-maintenance", daemon=True)
        self._maintenance.start()
        self._started = True

    def _maintain(self) -> None:
        while not self._stop_event.wait(self.settings.sweep_interval_seconds):
            try:
                self.sweeper.sweep()
                self.sweeper.redispatch()
                if self.backups.due():
                    # Its own thread: a large backup must not hold up the next expiry sweep (the lock inside
                    # BackupService keeps two from overlapping).
                    threading.Thread(target=self.backups.run, name="hs-backup", daemon=True).start()
            except Exception as error:  # keep the loop alive; the next pass retries
                logger.error("Maintenance pass failed", extra={"hs": {"error_type": type(error).__name__}})

    def stop(self) -> None:
        self._stop_event.set()
        if self._maintenance is not None:
            self._maintenance.join(timeout=2)
        self.queue.stop()
        self._started = False
        self.db.dispose()


_runtime_lock = threading.Lock()


def runtime_of(app) -> Runtime:
    """The process runtime of an application, created on first use."""
    runtime = getattr(app.state, "runtime", None)
    if runtime is None:
        with _runtime_lock:
            runtime = getattr(app.state, "runtime", None)
            if runtime is None:
                runtime = Runtime()
                runtime.start()
                app.state.runtime = runtime
    return runtime


def get_runtime(request: Request) -> Runtime:
    """FastAPI dependency. Creates the process runtime on first use."""
    return runtime_of(request.app)
