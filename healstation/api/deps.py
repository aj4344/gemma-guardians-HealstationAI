"""Helpers shared by the v2 routers: the caller, and what to put in the audit log."""

from __future__ import annotations

from fastapi import Request

from healstation.security.principal import ANONYMOUS, Principal


def current_principal(request: Request) -> Principal:
    """The caller, as decided by the access middleware (the local principal in a single-device installation)."""
    return getattr(request.state, "principal", None) or ANONYMOUS


def session_token(request: Request) -> str | None:
    return getattr(request.state, "session_token", None)


def audit_object(request: Request, ref: str, detail: dict | None = None) -> None:
    """Name the object a request acted on, for the audit entry the middleware writes afterwards.
    ``ref`` is a type and an id (``case:<id>``), never a name or any text a person entered."""
    request.state.audit_ref = ref
    if detail:
        request.state.audit_detail = detail
