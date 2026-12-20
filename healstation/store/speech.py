"""Spoken replies in the encrypted case store (TTS-02, INV-6).

The text-to-speech engine needs a file to write to, so it writes into a private temporary directory that is removed
at once; what is kept is the sealed copy under the case's key, with an expiry (AUDIO_RETENTION_SECONDS, an hour by
default). It is read back only through the case: erasing the case destroys the key and removes the file.
"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import delete, select

from healstation.store.blobs import BlobReader
from healstation.store.cases import CaseStore, new_id
from healstation.store.models import SpokenResponse


class SpokenResponseStore:
    def __init__(self, cases: CaseStore, retention_seconds: int):
        self.cases = cases
        self.retention = timedelta(seconds=max(60, retention_seconds))

    def put(self, case_id: str, assessment_id: str, audio: bytes) -> str:
        """Seal ``audio`` for this assessment, replacing an earlier reply (a retried job)."""
        self._drop(case_id, assessment_id)
        blob_id = new_id()
        self.cases.blobs.write_bytes(case_id, blob_id, self.cases.key(case_id), audio)
        now = self.cases.clock()
        with self.cases.db.session() as session:
            session.add(
                SpokenResponse(
                    id=blob_id,
                    case_id=case_id,
                    assessment_id=assessment_id,
                    size=len(audio),
                    created_at=now,
                    expires_at=now + self.retention,
                )
            )
        return blob_id

    def open(self, case_id: str, assessment_id: str) -> tuple[BlobReader, int] | None:
        """A reader for the sealed reply and its size, or None if there is none, it has expired or the file is gone."""
        with self.cases.db.session() as session:
            row = session.scalars(
                select(SpokenResponse).where(
                    SpokenResponse.case_id == case_id, SpokenResponse.assessment_id == assessment_id
                )
            ).first()
            if row is None or row.expires_at <= self.cases.clock():
                return None
            blob_id, size = row.id, row.size
        if not self.cases.blobs.exists(case_id, blob_id):
            return None
        return self.cases.blobs.reader(case_id, blob_id, self.cases.key(case_id)), size

    def prune(self) -> int:
        """Delete expired replies, rows and files."""
        now = self.cases.clock()
        with self.cases.db.session() as session:
            expired = session.execute(
                select(SpokenResponse.id, SpokenResponse.case_id).where(SpokenResponse.expires_at <= now)
            ).all()
            if expired:
                session.execute(delete(SpokenResponse).where(SpokenResponse.expires_at <= now))
        for blob_id, case_id in expired:
            self.cases.blobs.delete(case_id, blob_id)
        return len(expired)

    def _drop(self, case_id: str, assessment_id: str) -> None:
        with self.cases.db.session() as session:
            old = session.execute(
                select(SpokenResponse.id).where(
                    SpokenResponse.case_id == case_id, SpokenResponse.assessment_id == assessment_id
                )
            ).all()
            if old:
                session.execute(
                    delete(SpokenResponse).where(
                        SpokenResponse.case_id == case_id, SpokenResponse.assessment_id == assessment_id
                    )
                )
        for (blob_id,) in old:
            self.cases.blobs.delete(case_id, blob_id)
