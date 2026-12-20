"""Accounts and the audit log (IAM-01, IAM-05). Admin only; an admin cannot read clinical content (IAM-03)."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Literal

import anyio
from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field

from healstation.api.deps import audit_object
from healstation.api.errors import ApiError
from healstation.runtime import Runtime, get_runtime
from healstation.security.auth import AuthError, UserView

router = APIRouter(prefix="/api/v2/admin", tags=["admin"])

Role = Literal["health_worker", "medical_officer", "admin"]
_ACTION = re.compile(r"^[a-z][a-z_]{0,23}(\.[a-z][a-z_]{0,23}){1,2}$")


class UserOut(BaseModel):
    id: str
    username: str
    role: Role
    facility_id: str | None
    status: Literal["active", "disabled"]
    locked: bool
    created_at: datetime
    last_login_at: datetime | None


class UserCreate(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=512)
    role: Role
    facility_id: str | None = Field(None, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")


class UserUpdate(BaseModel):
    role: Role | None = None
    facility_id: str | None = Field(None, max_length=64, pattern=r"^[A-Za-z0-9_.-]*$")
    status: Literal["active", "disabled"] | None = None
    password: str | None = Field(None, max_length=512)


def _out(user: UserView) -> UserOut:
    return UserOut(**user.__dict__)


def _require_accounts(runtime: Runtime) -> None:
    if not runtime.settings.is_hub:
        raise ApiError("NOT_AVAILABLE")  # a single-device installation has no accounts


@router.get("/users", response_model=list[UserOut])
async def list_users(runtime: Runtime = Depends(get_runtime)):
    _require_accounts(runtime)
    return [_out(u) for u in await anyio.to_thread.run_sync(runtime.auth.list_users)]


@router.post("/users", status_code=201, response_model=UserOut)
async def create_user(body: UserCreate, request: Request, runtime: Runtime = Depends(get_runtime)):
    _require_accounts(runtime)
    try:
        user = await anyio.to_thread.run_sync(
            runtime.auth.create_user, body.username, body.password, body.role, body.facility_id
        )
    except AuthError as error:
        raise ApiError(error.code) from None
    audit_object(request, f"user:{user.id}", {"role": user.role})
    return _out(user)


@router.patch("/users/{user_id}", response_model=UserOut)
async def update_user(user_id: str, body: UserUpdate, request: Request, runtime: Runtime = Depends(get_runtime)):
    _require_accounts(runtime)
    changed = {name: True for name, value in body.model_dump().items() if value is not None}
    try:
        user = await anyio.to_thread.run_sync(
            lambda: runtime.auth.update_user(
                user_id,
                role=body.role,
                facility_id=body.facility_id,
                status=body.status,
                password=body.password,
            )
        )
    except AuthError as error:
        raise ApiError(error.code) from None
    audit_object(request, f"user:{user_id}", changed)  # which fields changed, never their values
    return _out(user)


@router.post("/users/{user_id}/unlock", status_code=204)
async def unlock_user(user_id: str, request: Request, runtime: Runtime = Depends(get_runtime)):
    _require_accounts(runtime)
    try:
        await anyio.to_thread.run_sync(lambda: runtime.auth.update_user(user_id, unlock=True))
    except AuthError as error:
        raise ApiError(error.code) from None
    return Response(status_code=204)


@router.get("/audit")
async def audit_entries(
    runtime: Runtime = Depends(get_runtime),
    limit: int = Query(100, ge=1, le=500),
    before_id: int | None = Query(None, ge=1),
    action: str | None = Query(None, max_length=48),
):
    if action is not None and not _ACTION.fullmatch(action):
        raise ApiError("VALIDATION_ERROR", extra={"fields": ["action"]})
    entries = await anyio.to_thread.run_sync(
        lambda: runtime.audit.entries(limit=limit, before_id=before_id, action=action)
    )
    return {"entries": entries}


@router.get("/audit/verify")
async def audit_verify(runtime: Runtime = Depends(get_runtime)):
    """Recompute the hash chain. Note ``head`` and ``checked`` somewhere else: a later check that shows fewer
    entries than before means the newest ones were removed, which the chain alone cannot reveal."""
    verdict = await anyio.to_thread.run_sync(runtime.audit.verify)
    return {
        "ok": verdict.ok,
        "checked": verdict.checked,
        "head": verdict.head,
        "broken_at": verdict.broken_at,
        "reason": verdict.reason,
    }
