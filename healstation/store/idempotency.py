"""Idempotency keys for POSTs that create things (API-04).

A client that retries a request after a dropped connection sends the same
``Idempotency-Key``. The first request *claims* the key with an insert (the
primary key makes that atomic, even for simultaneous retries), runs, and stores
its response; a retry gets that stored response back instead of running again.

- Same key, same request → the stored response, marked ``Idempotent-Replay``.
- Same key, different request → IDEMPOTENCY_CONFLICT.
- Same key while the first request is still running → REQUEST_IN_PROGRESS.
- A request that fails, or is refused as retryable (queue full), releases its
  key so the retry actually runs.

Responses for a case are stored encrypted with that case's key. Keys expire
after a day (the sweeper) or with their case.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError

from healstation.store.cases import CaseStore
from healstation.store.models import IdempotencyKey

KEY_PATTERN = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
IN_PROGRESS = 0


def fingerprint_of(*parts: Any) -> str:
    """A stable digest of what makes two requests 'the same request'."""
    encoded = json.dumps(parts, sort_keys=True, ensure_ascii=False, default=str).encode()
    return hashlib.sha256(encoded).hexdigest()


@dataclass
class Replay:
    status_code: int
    body: Any


@dataclass
class Claim:
    """The outcome of trying to claim a key."""

    owned: bool = False
    replay: Replay | None = None
    conflict: bool = False
    in_progress: bool = False


class IdempotencyStore:
    def __init__(self, cases: CaseStore):
        self.cases = cases

    @staticmethod
    def _row_id(scope: str, key: str) -> str:
        return f"{scope}|{key}"

    def claim(self, scope: str, key: str, fingerprint: str, case_id: str | None) -> Claim:
        try:
            with self.cases.db.session() as session:
                session.add(
                    IdempotencyKey(
                        scope=scope, key=key, fingerprint=fingerprint, case_id=case_id, status_code=IN_PROGRESS
                    )
                )
            return Claim(owned=True)
        except IntegrityError:
            pass
        with self.cases.db.session() as session:
            row = session.get(IdempotencyKey, (scope, key))
        if row is None:  # released between the insert and this read: let the client retry
            return Claim(in_progress=True)
        if fingerprint and row.fingerprint and row.fingerprint != fingerprint:
            return Claim(conflict=True)
        if row.status_code == IN_PROGRESS:
            return Claim(in_progress=True)
        return Claim(replay=Replay(row.status_code, self._read_body(row)))

    def _read_body(self, row: IdempotencyKey) -> Any:
        if row.response_enc is not None and row.case_id is not None:
            return self.cases.sealer(row.case_id).open_json(
                "idempotency.response", self._row_id(row.scope, row.key), row.response_enc
            )
        return json.loads(row.response_plain) if row.response_plain else None

    def finish(self, scope: str, key: str, status_code: int, body: Any) -> None:
        with self.cases.db.session() as session:
            row = session.get(IdempotencyKey, (scope, key))
            if row is None:
                return
            row.status_code = status_code
            if row.case_id is not None:
                # Responses can echo patient content (reasons, matched phrases): seal them.
                row.response_enc = self.cases.sealer(row.case_id).seal_json(
                    "idempotency.response", self._row_id(scope, key), body
                )
            else:
                row.response_plain = json.dumps(body, ensure_ascii=False)

    def release(self, scope: str, key: str) -> None:
        with self.cases.db.session() as session:
            session.execute(delete(IdempotencyKey).where(IdempotencyKey.scope == scope, IdempotencyKey.key == key))
