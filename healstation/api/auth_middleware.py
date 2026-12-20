"""ASGI middleware that applies the access policy and writes the audit log (IAM-02, IAM-03, IAM-05)."""

from __future__ import annotations

import logging
from http.cookies import CookieError, SimpleCookie

import anyio
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from healstation.api.errors import REASON_CODES, error_response
from healstation.runtime import Runtime, runtime_of
from healstation.security.audit import AuditError
from healstation.security.context import current_request_id
from healstation.security.enforce import CSRF_HEADER, SESSION_COOKIE, Decision, authorize
from healstation.security.principal import ANONYMOUS

logger = logging.getLogger("healstation.audit")


def session_cookie(scope: Scope) -> str | None:
    for name, value in scope.get("headers") or []:
        if name == b"cookie":
            try:
                jar = SimpleCookie()
                jar.load(value.decode("latin-1"))
            except CookieError:
                return None
            morsel = jar.get(SESSION_COOKIE)
            return morsel.value if morsel else None
    return None


def _header(scope: Scope, name: str) -> str | None:
    wanted = name.encode()
    for key, value in scope.get("headers") or []:
        if key == wanted:
            return value.decode("latin-1")
    return None


def record_audit(
    runtime: Runtime, action: str, principal, *, ref: str | None, outcome: str, detail: dict | None = None
) -> None:
    try:
        runtime.audit.record(
            action,
            actor=principal.id,
            role=principal.role,
            object_ref=ref,
            outcome=outcome,
            detail=detail,
            request_id=current_request_id() or None,
        )
    except AuditError:
        # A bug: someone passed something that is not a short token. Never write it; say where, not what.
        logger.error("Audit entry refused", extra={"hs": {"audit_action": action}})
    except Exception as error:  # the log must never take the service down
        logger.error("Audit entry not written", extra={"hs": {"error_type": type(error).__name__}})


LOOPBACK = frozenset({"127.0.0.1", "::1"})
PROXY_HEADERS = (b"forwarded", b"x-forwarded-for", b"x-forwarded-host", b"x-forwarded-proto", b"x-real-ip")


def is_direct_local(scope: Scope) -> bool:
    """True for a connection made from this machine that did not come through the reverse proxy.

    The proxy runs on this machine too, so a loopback address alone proves nothing; what separates a local
    scraper from a tablet is that the proxy adds ``X-Forwarded-*`` to every request it passes on (Caddy does,
    and a client cannot remove what the proxy adds)."""
    client = scope.get("client")
    if not client or client[0] not in LOOPBACK:
        return False
    return not any(name in PROXY_HEADERS for name, _ in scope.get("headers") or [])


class AuthMiddleware:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        runtime = scope["app"].state.runtime if getattr(scope["app"].state, "runtime", None) else None
        if runtime is None:
            runtime = await anyio.to_thread.run_sync(runtime_of, scope["app"])
        method, path = scope["method"], scope["path"]
        decision: Decision = await anyio.to_thread.run_sync(
            authorize,
            runtime,
            method,
            path,
            session_cookie(scope),
            _header(scope, CSRF_HEADER),
            is_direct_local(scope),
        )
        state = scope.setdefault("state", {})
        state["principal"] = decision.principal
        state["session_token"] = decision.token

        if not decision.allowed:
            if decision.audit_refusal:
                action = decision.rule.audit if decision.rule and decision.rule.audit else "access.denied"
                await anyio.to_thread.run_sync(
                    lambda: record_audit(runtime, action, decision.principal, ref=decision.object_ref, outcome="denied")
                )
            response = error_response(Request(scope), decision.error, REASON_CODES[decision.error].status)
            await response(scope, receive, send)
            return

        rule = decision.rule
        status = {"code": 0}

        async def send_and_note(message: Message) -> None:
            if message["type"] == "http.response.start":
                status["code"] = message["status"]
            await send(message)

        await self.app(scope, receive, send_and_note)

        if rule is not None and rule.audit:
            code = status["code"]
            ref = state.get("audit_ref") or decision.object_ref
            detail = dict(state.get("audit_detail") or {})
            outcome = "ok" if code < 400 else "failed"
            if outcome == "failed":
                detail["status"] = code
            await anyio.to_thread.run_sync(
                lambda: record_audit(
                    runtime, rule.audit, decision.principal or ANONYMOUS, ref=ref, outcome=outcome, detail=detail
                )
            )
