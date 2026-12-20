"""Database tables (PRD §8). Columns ending in ``_enc`` hold AES-GCM ciphertext
sealed with the case key; everything else is non-clinical metadata.

Schema changes go through an Alembic migration in ``store/migrations/versions``;
``tests/test_store.py`` checks the migrations and these models agree.
"""

from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Index, Integer, LargeBinary, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class CaseKey(Base):
    """A case's data key, wrapped by the KEK. Deleting the row crypto-shreds the case."""

    __tablename__ = "case_keys"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    wrapped_key: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Case(Base):
    __tablename__ = "cases"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    pseudonym: Mapped[str | None] = mapped_column(String(16), unique=True)
    status: Mapped[str] = mapped_column(String(16), default="open")
    language: Mapped[str] = mapped_column(String(8), default="en")
    age: Mapped[int | None] = mapped_column(Integer)
    sex: Mapped[str | None] = mapped_column(String(16))
    area_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    abha_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    created_by: Mapped[str | None] = mapped_column(String(32))
    facility_id: Mapped[str | None] = mapped_column(String(64))
    key_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("case_keys.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    erased_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Follow-up (CASE-04): a date and one of a fixed set of words; neither is clinical text.
    follow_up_on: Mapped[date | None] = mapped_column(Date, index=True)
    outcome: Mapped[str | None] = mapped_column(String(16))
    outcome_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Which de-identified outcome row this case's outcome went into, so a correction updates it. Cleared on erase,
    # which severs the only link between the row and the patient.
    outcome_stat_id: Mapped[str | None] = mapped_column(String(32))


class OutcomeStat(Base):
    """One recorded follow-up outcome, with nothing that identifies a person (CASE-04, QA-03).

    Age is a band, the time is an ISO week, there is no case id, facility or place, and the quality endpoint hides
    any group smaller than a few people. Rows are deleted after ``OUTCOME_STATS_RETENTION_DAYS``.
    """

    __tablename__ = "outcome_stats"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    recorded_on: Mapped[date] = mapped_column(Date, index=True)
    week: Mapped[str] = mapped_column(String(8))  # e.g. 2026-W51
    urgency: Mapped[str] = mapped_column(String(8))  # high | medium | low | unrated
    outcome: Mapped[str] = mapped_column(String(16))
    age_band: Mapped[str] = mapped_column(String(8))
    sex: Mapped[str] = mapped_column(String(16))
    language: Mapped[str] = mapped_column(String(8))


class ProblemReport(Base):
    """A worker's "this assessment looks wrong" note with a scrubbed snapshot of what was asked and answered (QA-04).

    There is no case id, assessment id, pseudonym, facility or user here: the snapshot is sealed with a store-level
    key (not a case key, so erasing the case does not destroy it) and holds no direct identifier. The audit log names
    the report, never its content. Rows are deleted after ``PROBLEM_REPORT_RETENTION_DAYS``.
    """

    __tablename__ = "problem_reports"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    created_on: Mapped[date] = mapped_column(Date, index=True)
    category: Mapped[str] = mapped_column(String(24))
    snapshot_enc: Mapped[bytes] = mapped_column(LargeBinary)


class Visit(Base):
    __tablename__ = "visits"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(32), ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime)


class Consent(Base):
    """What the patient was told and how they agreed (PRIV-05). Holds no clinical content."""

    __tablename__ = "consents"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(32), ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    notice_version: Mapped[str] = mapped_column(String(32))
    method: Mapped[str] = mapped_column(String(24))  # verbal_recorded | signed | emergency_exception
    language: Mapped[str] = mapped_column(String(8))
    recorded_by: Mapped[str | None] = mapped_column(String(32))
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Attachment(Base):
    __tablename__ = "attachments"
    __table_args__ = (Index("ix_attachments_case_digest", "case_id", "content_digest"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(32), ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # audio | image | pdf | dicom
    purpose: Mapped[str] = mapped_column(String(16), default="attachment")  # attachment | transcription
    stage: Mapped[str] = mapped_column(String(16))
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    reason_code: Mapped[str | None] = mapped_column(String(40))
    detected_type: Mapped[str | None] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    # HMAC-SHA256 of the content under a per-install key (ING-07).
    content_digest: Mapped[str | None] = mapped_column(String(64))
    original_name_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    summary_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    # Blob id of the raw upload while it still exists (deleted after extraction).
    raw_blob_id: Mapped[str | None] = mapped_column(String(32))
    job_id: Mapped[str | None] = mapped_column(String(32))
    # Non-clinical processing options, e.g. {"language": "hi"} for a recording.
    options_json: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class Derivative(Base):
    __tablename__ = "derivatives"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    attachment_id: Mapped[str] = mapped_column(String(32), ForeignKey("attachments.id", ondelete="CASCADE"), index=True)
    case_id: Mapped[str] = mapped_column(String(32), ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    # transcript | text | lab_table | summary | sanitized_image | key_image | observations
    type: Mapped[str] = mapped_column(String(32))
    content_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    blob_id: Mapped[str | None] = mapped_column(String(32))
    model_version: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class SpokenResponse(Base):
    """A generated spoken reply, sealed in the case's blob store (TTS-02). Short-lived: expires after an hour."""

    __tablename__ = "spoken_responses"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # also the blob id
    case_id: Mapped[str] = mapped_column(String(32), ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    assessment_id: Mapped[str] = mapped_column(String(32), index=True)
    size: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)


class Assessment(Base):
    __tablename__ = "assessments"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(32), ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[str | None] = mapped_column(String(32))
    inputs_digest: Mapped[str | None] = mapped_column(String(64))
    fast_path_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    result_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    # The vital signs this assessment was made from (the referral slip prints them). Sealed with the case key.
    vitals_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    # Kept in plaintext for de-identified quality metrics (PRD §8).
    urgency: Mapped[str | None] = mapped_column(String(16))
    sources_json: Mapped[str | None] = mapped_column(Text)
    versions_json: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    type: Mapped[str] = mapped_column(String(32))
    resource: Mapped[str] = mapped_column(String(16))
    case_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    ref_id: Mapped[str | None] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), index=True)
    stage: Mapped[str | None] = mapped_column(String(32))
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=2)
    timeout_s: Mapped[float] = mapped_column(Float)
    deadline_at: Mapped[datetime | None] = mapped_column(DateTime)
    error_code: Mapped[str | None] = mapped_column(String(40))
    payload_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    result_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class IdempotencyKey(Base):
    """Stored responses for retried POSTs (API-04)."""

    __tablename__ = "idempotency_keys"

    scope: Mapped[str] = mapped_column(String(128), primary_key=True)
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    case_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("cases.id", ondelete="CASCADE"))
    status_code: Mapped[int] = mapped_column(Integer)
    response_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    response_plain: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class AuditEvent(Base):
    """One entry of the append-only audit log (IAM-05). Never holds clinical content: every field
    is a short token validated in ``security/audit.py``. Each row's ``hash`` covers the previous
    row's hash, so a changed or removed past entry is detectable."""

    __tablename__ = "audit_events"
    __table_args__ = {"sqlite_autoincrement": True}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime, index=True)
    actor: Mapped[str] = mapped_column(String(64))
    role: Mapped[str] = mapped_column(String(24))
    action: Mapped[str] = mapped_column(String(48), index=True)
    object_ref: Mapped[str | None] = mapped_column(String(96))
    outcome: Mapped[str] = mapped_column(String(16))
    detail_json: Mapped[str | None] = mapped_column(Text)
    request_id: Mapped[str | None] = mapped_column(String(64))
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64), unique=True)


class User(Base):
    """A sign-in account (Mode B). No name, phone or e-mail is stored: a username and a role are enough."""

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(24))  # health_worker | medical_officer | admin
    facility_id: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="active")  # active | disabled
    failed_attempts: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime)


class UserSession(Base):
    """A signed-in browser. Only the SHA-256 of the cookie value is stored, so a copy of the
    database cannot be used to take over a session."""

    __tablename__ = "sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    # Null for the device-lock session of a single-device installation (IAM-04).
    user_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)


class DevicePin(Base):
    """The optional PIN of a single-device installation (IAM-04). One row. It stops casual access to a
    shared device; it is not encryption (the case data is protected by the key-encryption key)."""

    __tablename__ = "device_pin"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pin_hash: Mapped[str] = mapped_column(String(255))
    failed_attempts: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
