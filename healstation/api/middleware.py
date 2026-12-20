"""ASGI middleware: request ids, response headers (API-03), body-size limits (INV-9)."""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Callable

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from healstation.security.context import (
    begin_sensitive_scope,
    end_sensitive_scope,
    mark_sensitive,
    reset_request_id,
    set_request_id,
)

# No external origins: the UI, its fonts and its scripts are all served locally.
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; media-src 'self' blob:; font-src 'self' data:; "
    "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'"
)
SECURITY_HEADERS = {
    "Content-Security-Policy": CONTENT_SECURITY_POLICY,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Permissions-Policy": "camera=(self), microphone=(self), geolocation=(self), payment=(), usb=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}
REVALIDATED_PATHS = frozenset({"/", "/index.html", "/sw.js", "/manifest.webmanifest"})
_CLIENT_REQUEST_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")


MAX_JSON_SCAN_BYTES = 1024 * 1024


def _mark_json_strings(value, depth: int = 0) -> None:
    if depth > 8:
        return
    if isinstance(value, str):
        mark_sensitive(value)
    elif isinstance(value, dict):
        for item in value.values():
            _mark_json_strings(item, depth + 1)
    elif isinstance(value, list):
        for item in value[:200]:
            _mark_json_strings(item, depth + 1)


def _count_response(scope: Scope, status: int) -> None:
    """One count per API response: method and status class only, never the path (OPS-05)."""
    runtime = getattr(scope["app"].state, "runtime", None) if scope.get("app") is not None else None
    if runtime is not None:
        runtime.metrics.count(
            "healstation_http_requests_total", method=scope.get("method", ""), status_class=f"{status // 100}xx"
        )


class RequestContextMiddleware:
    """Assigns a request id and adds no-store and security headers to every response."""

    def __init__(self, app: ASGIApp, on_error: Callable[[Scope, BaseException], ASGIApp] | None = None):
        self.app = app
        # Builds the response for an unhandled exception. It is sent from here, still inside the
        # request's redaction scope and through the header wrapper below, so a 500 gets the same
        # request id, no-store and security headers as any other response.
        self.on_error = on_error

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        supplied = dict(scope.get("headers") or []).get(b"x-request-id", b"").decode("latin-1")
        request_id = supplied if _CLIENT_REQUEST_ID.fullmatch(supplied) else uuid.uuid4().hex
        token = set_request_id(request_id)
        sensitive_token = begin_sensitive_scope()
        path = scope.get("path", "")
        is_api = path.startswith("/api")

        response_started = False

        async def send_with_headers(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
                if is_api:
                    _count_response(scope, message["status"])
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                for name, value in SECURITY_HEADERS.items():
                    headers.setdefault(name, value)
                if is_api:
                    # Responses carry patient data: never store them in any cache.
                    headers["Cache-Control"] = "no-store"
                    headers["Pragma"] = "no-cache"
                elif path in REVALIDATED_PATHS:
                    # The page, the app-shell worker and the manifest name the hashed files of one build: a copy
                    # kept past an update would ask for files that are gone. Revalidation still answers 304.
                    headers.setdefault("Cache-Control", "no-cache")
            await send(message)

        # Every string in a JSON body is patient content until proven otherwise: register it
        # for log redaction here, so no endpoint can forget to (PRIV-04).
        headers = dict(scope.get("headers") or [])
        scan_json = headers.get(b"content-type", b"").startswith(b"application/json")
        chunks: list[bytes] = []
        scanned = 0

        async def scanning_receive() -> Message:
            nonlocal scanned
            message = await receive()
            if scan_json and message["type"] == "http.request":
                scanned += len(message.get("body", b""))
                if scanned <= MAX_JSON_SCAN_BYTES:
                    chunks.append(message.get("body", b""))
                    if not message.get("more_body", False):
                        try:
                            _mark_json_strings(json.loads(b"".join(chunks)))
                        except ValueError:
                            pass  # not JSON: the endpoint will reject it
            return message

        try:
            try:
                await self.app(scope, scanning_receive, send_with_headers)
            except Exception as error:
                if self.on_error is None or response_started:
                    raise
                await self.on_error(scope, error)(scope, receive, send_with_headers)
        finally:
            end_sensitive_scope(sensitive_token)
            reset_request_id(token)


class BodySizeLimitMiddleware:
    """Refuses bodies over the route's limit — declared or streamed (chunked).

    A declared Content-Length over the limit is refused before reading. A
    streamed body is cut off at the limit: the app sees the body end early,
    and whatever it answers is replaced with the 413 response.
    """

    def __init__(self, app: ASGIApp, limit_for: Callable[[Scope], int], on_too_large: Callable[[Scope], ASGIApp]):
        self.app = app
        self.limit_for = limit_for
        self.on_too_large = on_too_large

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = self.limit_for(scope)
        declared = dict(scope.get("headers") or []).get(b"content-length")
        if declared is not None and declared.isdigit() and int(declared) > limit:
            await self.on_too_large(scope)(scope, receive, send)
            return

        received = 0
        too_large = False

        async def counting_receive() -> Message:
            nonlocal received, too_large
            if too_large:
                return {"type": "http.disconnect"}
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    too_large = True
                    return {"type": "http.request", "body": b"", "more_body": False}
            return message

        async def guarded_send(message: Message) -> None:
            if not too_large:
                await send(message)

        await self.app(scope, counting_receive, guarded_send)
        if too_large:
            await self.on_too_large(scope)(scope, receive, send)
