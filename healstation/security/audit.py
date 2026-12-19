"""Append-only, hash-chained audit log (IAM-05).

What is recorded: who (an account id, or ``local`` on a single device), their role, which action,
which object (a type and an id, never a name), the outcome and a request id. What is never recorded:
anything a person typed or said, file names, or any clinical content (INV-4). Every field is a
short token checked here, so a caller cannot write free text into the log even by mistake.

Each entry's hash is an HMAC (key derived from the key-encryption key) over the previous entry's
hash and the entry itself. Changing or removing a past entry breaks every later hash, and without
the key nobody can recompute a chain that verifies. Removing the *newest* entries is not caught by
the chain alone, so ``verify`` returns the head hash and count for an administrator to note
separately (docs/mode-b.md).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select

from healstation.store.db import Database
from healstation.store.models import AuditEvent, utcnow

GENESIS = "0" * 64

_ACTION = re.compile(r"^[a-z][a-z_]{0,23}(\.[a-z][a-z_]{0,23}){1,2}$")
_OBJECT_REF = re.compile(r"^[a-z_]{1,24}(:[A-Za-z0-9_.-]{1,64})?$")
_TOKEN = re.compile(r"^[A-Za-z0-9_.:/-]{0,64}$")
_DETAIL_KEY = re.compile(r"^[a-z_]{1,32}$")
_ACTOR = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
OUTCOMES = {"ok", "denied", "failed"}
MAX_DETAIL_ITEMS = 8


class AuditError(ValueError):
    """An audit entry that would hold something other than short tokens."""


def _clean_detail(detail: dict | None) -> str | None:
    if not detail:
        return None
    if len(detail) > MAX_DETAIL_ITEMS:
        raise AuditError("too many detail fields")
    cleaned: dict[str, str | int | bool] = {}
    for key, value in detail.items():
        if not _DETAIL_KEY.fullmatch(str(key)):
            raise AuditError("detail key is not a token")
        if isinstance(value, bool) or (isinstance(value, int) and abs(value) < 10**12):
            cleaned[key] = value
        elif isinstance(value, str) and _TOKEN.fullmatch(value):
            cleaned[key] = value
        else:
            raise AuditError("detail value is not a short token")
    return json.dumps(cleaned, sort_keys=True, separators=(",", ":"))


@dataclass(frozen=True)
class AuditVerdict:
    ok: bool
    checked: int
    head: str
    broken_at: int | None = None
    reason: str | None = None


class AuditLog:
    def __init__(self, db: Database, key: bytes, clock: Callable[[], datetime] = utcnow):
        self.db = db
        self._key = key
        self.clock = clock
        self._lock = threading.Lock()  # one writer at a time keeps the chain linear

    # ── hashing ───────────────────────────────────────────────────────────────

    def _digest(self, prev_hash: str, fields: dict) -> str:
        body = json.dumps(fields, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        return hmac.new(self._key, f"{prev_hash}|{body}".encode(), hashlib.sha256).hexdigest()

    @staticmethod
    def _fields(row_or_values) -> dict:
        get = row_or_values.get if isinstance(row_or_values, dict) else lambda name: getattr(row_or_values, name)
        return {
            "at": get("at").isoformat(),
            "actor": get("actor"),
            "role": get("role"),
            "action": get("action"),
            "object_ref": get("object_ref"),
            "outcome": get("outcome"),
            "detail_json": get("detail_json"),
            "request_id": get("request_id"),
        }

    # ── writing ───────────────────────────────────────────────────────────────

    def record(
        self,
        action: str,
        *,
        actor: str,
        role: str,
        object_ref: str | None = None,
        outcome: str = "ok",
        detail: dict | None = None,
        request_id: str | None = None,
    ) -> int:
        """Append one entry and return its id. Raises AuditError for anything but short tokens."""
        if not _ACTION.fullmatch(action):
            raise AuditError("action is not a dotted token")
        if not _ACTOR.fullmatch(actor) or not _ACTOR.fullmatch(role):
            raise AuditError("actor or role is not a token")
        if object_ref is not None and not _OBJECT_REF.fullmatch(object_ref):
            raise AuditError("object reference is not a type:id token")
        if outcome not in OUTCOMES:
            raise AuditError("unknown outcome")
        if request_id is not None and not _ACTOR.fullmatch(request_id):
            raise AuditError("request id is not a token")
        values = {
            "at": self.clock(),
            "actor": actor,
            "role": role,
            "action": action,
            "object_ref": object_ref,
            "outcome": outcome,
            "detail_json": _clean_detail(detail),
            "request_id": request_id,
        }
        with self._lock, self.db.session() as session:
            prev = session.execute(select(AuditEvent.hash).order_by(AuditEvent.id.desc()).limit(1)).scalar()
            prev = prev or GENESIS
            row = AuditEvent(**values, prev_hash=prev, hash=self._digest(prev, self._fields(values)))
            session.add(row)
            session.flush()
            return row.id

    # ── reading ───────────────────────────────────────────────────────────────

    def entries(self, *, limit: int = 100, before_id: int | None = None, action: str | None = None) -> list[dict]:
        """Newest first. The hash chain fields are left out: they matter to ``verify`` only."""
        query = select(AuditEvent).order_by(AuditEvent.id.desc()).limit(max(1, min(limit, 500)))
        if before_id is not None:
            query = query.where(AuditEvent.id < before_id)
        if action is not None:
            query = query.where(AuditEvent.action == action)
        with self.db.session() as session:
            return [
                {
                    "id": row.id,
                    "at": row.at.isoformat(),
                    "actor": row.actor,
                    "role": row.role,
                    "action": row.action,
                    "object_ref": row.object_ref,
                    "outcome": row.outcome,
                    "detail": json.loads(row.detail_json) if row.detail_json else None,
                    "request_id": row.request_id,
                }
                for row in session.execute(query).scalars()
            ]

    def verify(self, batch: int = 500) -> AuditVerdict:
        """Recompute the whole chain. ``ok`` is False at the first entry that does not match."""
        prev = GENESIS
        checked = 0
        last_id = 0
        while True:
            with self.db.session() as session:
                rows = list(
                    session.execute(
                        select(AuditEvent).where(AuditEvent.id > last_id).order_by(AuditEvent.id).limit(batch)
                    ).scalars()
                )
            if not rows:
                return AuditVerdict(True, checked, prev)
            for row in rows:
                if row.prev_hash != prev:
                    return AuditVerdict(False, checked, prev, row.id, "chain link does not match")
                if not hmac.compare_digest(row.hash, self._digest(prev, self._fields(row))):
                    return AuditVerdict(False, checked, prev, row.id, "entry was changed")
                prev = row.hash
                checked += 1
                last_id = row.id
