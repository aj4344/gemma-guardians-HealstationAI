"""Sign in, sign out and who am I (IAM-01, IAM-02)."""

from __future__ import annotations

import anyio
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field

from healstation.api.deps import audit_object, current_principal, session_token
from healstation.api.errors import ApiError
from healstation.runtime import Runtime, get_runtime
from healstation.security.audit import AuditError
from healstation.security.auth import AuthError
from healstation.security.context import current_request_id
from healstation.security.enforce import SESSION_COOKIE
from healstation.security.principal import Principal

router = APIRouter(prefix="/api/v2/auth", tags=["auth"])


class LoginBody(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=512)


class PinBody(BaseModel):
    pin: str = Field(max_length=16)


class PasswordBody(BaseModel):
    current_password: str = Field(max_length=512)
    new_password: str = Field(max_length=512)


def principal_view(principal: Principal) -> dict:
    return {
        "id": principal.id,
        "username": principal.username,
        "role": principal.role,
        "facility_id": principal.facility_id,
    }


def _secure_cookie(request: Request, runtime: Runtime) -> bool:
    # Behind the TLS proxy the app sees https via X-Forwarded-Proto. In hub mode the cookie is Secure even
    # if the proxy forgot to say so, so a misconfigured proxy fails loudly (the browser drops the cookie).
    return request.url.scheme == "https" or (runtime.settings.is_hub and not runtime.settings.allow_insecure_lan)


def _set_cookie(response: Response, request: Request, runtime: Runtime, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=runtime.settings.session_absolute_hours * 3600,
        httponly=True,
        samesite="strict",
        secure=_secure_cookie(request, runtime),
        path="/",
    )


def _clear_cookie(response: Response, request: Request, runtime: Runtime) -> None:
    response.delete_cookie(
        SESSION_COOKIE, path="/", httponly=True, samesite="strict", secure=_secure_cookie(request, runtime)
    )


def _audit(runtime: Runtime, action: str, principal: Principal, outcome: str, detail: dict | None = None) -> None:
    try:
        runtime.audit.record(
            action,
            actor=principal.id,
            role=principal.role,
            outcome=outcome,
            detail=detail,
            request_id=current_request_id() or None,
        )
    except AuditError:
        pass


@router.post("/login")
async def login(body: LoginBody, request: Request, response: Response, runtime: Runtime = Depends(get_runtime)):
    if not runtime.settings.is_hub:
        raise ApiError("NOT_AVAILABLE")
    try:
        result = await anyio.to_thread.run_sync(runtime.auth.login, body.username, body.password)
    except AuthError as error:
        if error.code == "INVALID_CREDENTIALS":
            # No username in the entry: people sometimes type their password into that box.
            await anyio.to_thread.run_sync(
                _audit, runtime, "user.login", Principal("anonymous", "anonymous"), "denied", {"reason": error.code}
            )
        raise ApiError(error.code, retry_after_s=error.retry_after_s) from None
    # A cookie the browser sent along is ignored, not reused: every sign-in starts a new session.
    previous = session_token(request)
    if previous:
        await anyio.to_thread.run_sync(runtime.auth.logout, previous)
    await anyio.to_thread.run_sync(_audit, runtime, "user.login", result.principal, "ok")
    _set_cookie(response, request, runtime, result.token)
    return {"user": principal_view(result.principal), "csrf_token": result.csrf}


@router.post("/unlock")
async def unlock(body: PinBody, request: Request, response: Response, runtime: Runtime = Depends(get_runtime)):
    """Single device with a PIN: open the app."""
    if runtime.settings.is_hub or not await anyio.to_thread.run_sync(runtime.auth.pin_enabled):
        raise ApiError("NOT_AVAILABLE")
    try:
        result = await anyio.to_thread.run_sync(runtime.auth.unlock, body.pin)
    except AuthError as error:
        if error.code == "INVALID_CREDENTIALS":
            await anyio.to_thread.run_sync(
                _audit, runtime, "device.unlock", Principal("anonymous", "anonymous"), "denied", {"reason": error.code}
            )
        raise ApiError(error.code, retry_after_s=error.retry_after_s) from None
    previous = session_token(request)
    if previous:
        await anyio.to_thread.run_sync(runtime.auth.logout, previous)
    await anyio.to_thread.run_sync(_audit, runtime, "device.unlock", result.principal, "ok")
    _set_cookie(response, request, runtime, result.token)
    return {"user": principal_view(result.principal), "csrf_token": result.csrf}


@router.post("/lock", status_code=204)
async def lock(request: Request, runtime: Runtime = Depends(get_runtime)):
    """Single device with a PIN: lock the app now (it also locks itself after DEVICE_LOCK_IDLE_MINUTES)."""
    if runtime.settings.is_hub:
        raise ApiError("NOT_AVAILABLE")
    response = Response(status_code=204)
    token = session_token(request)
    if token:
        await anyio.to_thread.run_sync(runtime.auth.logout, token)
    _clear_cookie(response, request, runtime)
    return response


@router.post("/logout", status_code=204)
async def logout(request: Request, runtime: Runtime = Depends(get_runtime)):
    response = Response(status_code=204)
    token = session_token(request)
    if token:
        await anyio.to_thread.run_sync(runtime.auth.logout, token)
    _clear_cookie(response, request, runtime)
    return response


@router.post("/password", status_code=204)
async def change_password(body: PasswordBody, request: Request, runtime: Runtime = Depends(get_runtime)):
    principal = current_principal(request)
    if principal.kind != "user":
        raise ApiError("NOT_AVAILABLE")
    audit_object(request, f"user:{principal.id}")
    try:
        await anyio.to_thread.run_sync(
            runtime.auth.change_password, principal.id, body.current_password, body.new_password
        )
    except AuthError as error:
        raise ApiError(error.code) from None
    response = Response(status_code=204)
    _clear_cookie(response, request, runtime)  # every session of this account ended, including this one
    return response


@router.get("/me")
async def me(request: Request, runtime: Runtime = Depends(get_runtime)):
    """What the sign-in screen needs: the mode, whether the caller is signed in, and the CSRF token to send."""
    principal = current_principal(request)
    token = session_token(request)
    hub = runtime.settings.is_hub
    pin = (not hub) and await anyio.to_thread.run_sync(runtime.auth.pin_enabled)
    idle = runtime.settings.session_idle_minutes if hub else runtime.settings.device_lock_idle_minutes
    return {
        "mode": runtime.settings.deployment_mode,
        "login_required": hub,
        "pin_lock": pin,
        "authenticated": principal.authenticated,
        "user": principal_view(principal) if principal.authenticated else None,
        # The token goes with a session cookie (accounts, or an unlocked device); without one there is nothing to protect.
        "csrf_token": runtime.auth.csrf_for(token) if token and principal.authenticated and (hub or pin) else None,
        "idle_timeout_s": idle * 60,
    }
