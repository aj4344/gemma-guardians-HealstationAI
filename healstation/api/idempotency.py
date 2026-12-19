"""Per-request use of idempotency keys (API-04)."""

from __future__ import annotations

from typing import Any

import anyio
from fastapi import Request
from fastapi.responses import JSONResponse

from healstation.api.errors import ApiError
from healstation.runtime import Runtime
from healstation.store.idempotency import KEY_PATTERN


class Idempotent:
    """One request's claim on its key. ``replay`` is set when a stored response should be returned."""

    def __init__(self, runtime: Runtime, scope: str, key: str | None):
        self.runtime = runtime
        self.scope = scope
        self.key = key
        self.replay: JSONResponse | None = None
        self._owned = False

    @classmethod
    async def begin(
        cls, request: Request, runtime: Runtime, scope: str, fingerprint: str, case_id: str | None = None
    ) -> Idempotent:
        key = request.headers.get("idempotency-key")
        idem = cls(runtime, scope, key)
        if key is None:
            return idem  # no key: nothing to deduplicate
        if not KEY_PATTERN.fullmatch(key):
            raise ApiError("INVALID_IDEMPOTENCY_KEY")
        claim = await anyio.to_thread.run_sync(runtime.idempotency.claim, scope, key, fingerprint, case_id)
        if claim.conflict:
            raise ApiError("IDEMPOTENCY_CONFLICT")
        if claim.in_progress:
            raise ApiError("REQUEST_IN_PROGRESS", retry_after_s=2)
        if claim.replay is not None:
            idem.replay = JSONResponse(
                claim.replay.body, status_code=claim.replay.status_code, headers={"Idempotent-Replay": "true"}
            )
        else:
            idem._owned = True
        return idem

    async def complete(self, status_code: int, body: Any) -> None:
        if self._owned:
            await anyio.to_thread.run_sync(self.runtime.idempotency.finish, self.scope, self.key, status_code, body)
            self._owned = False

    async def abandon(self) -> None:
        """The request failed or was refused as retryable: free the key so a retry runs."""
        if self._owned:
            await anyio.to_thread.run_sync(self.runtime.idempotency.release, self.scope, self.key)
            self._owned = False
