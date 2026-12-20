"""FastAPI application: middleware, routers and the bundled UI."""

import logging
import re
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from config import CORS_ALLOW_ORIGINS, FRONTEND_DIST_DIR, LOG_FORMAT, LOG_LEVEL, MAX_REQUEST_MB
from healstation import __version__, config_check
from healstation.api import v1, v2
from healstation.api.auth_middleware import AuthMiddleware
from healstation.api.errors import envelope, install_error_handlers, request_language, unhandled_response
from healstation.api.middleware import BodySizeLimitMiddleware, RequestContextMiddleware
from healstation.runtime import Runtime
from healstation.security.logs import configure_logging
from healstation.settings import Settings
from healstation.speech import response_audio

configure_logging(getattr(logging, LOG_LEVEL.upper()), LOG_FORMAT)
logger = logging.getLogger("healstation")

MB = 1024 * 1024
# Streaming upload routes enforce their own per-type limits while reading;
# this outer cap only bounds the request as a whole.
_UPLOAD_ROUTE = re.compile(r"^/api/v2/cases/[^/]+/(attachments|transcriptions)$")
_UPLOAD_OVERHEAD_BYTES = 1 * MB


def _max_upload_bytes() -> int:
    s = Settings()
    return max(s.max_audio_bytes, s.max_image_bytes, s.max_pdf_bytes, s.max_dicom_upload_bytes)


def _body_limit(scope) -> int:
    if scope.get("method") == "POST" and _UPLOAD_ROUTE.match(scope.get("path", "")):
        return _max_upload_bytes() + _UPLOAD_OVERHEAD_BYTES
    return MAX_REQUEST_MB * MB


def _too_large_response(scope):
    request = Request(scope)
    if scope.get("path", "").startswith("/api/v2"):
        return JSONResponse(status_code=413, content=envelope("REQUEST_TOO_LARGE", request_language(request)))
    return JSONResponse(status_code=413, content={"detail": f"Request body exceeds {MAX_REQUEST_MB} MB."})


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Recordings from a previous run may hold patient data; purge stale ones.
    response_audio.cleanup_old_audio_files()
    # Created here, not on the first request, so a missing key or unwritable data
    # directory stops the server at launch and interrupted jobs resume at once.
    if getattr(app.state, "runtime", None) is None:
        app.state.runtime = Runtime()
    runtime = app.state.runtime
    for warning in config_check.warnings(runtime.settings):
        logger.warning(warning)
    config_check.require_valid(runtime.settings, has_admin=runtime.auth.has_active_admin)
    app.state.runtime.start()
    yield
    runtime = getattr(app.state, "runtime", None)
    if runtime is not None:
        runtime.stop()


def create_app() -> FastAPI:
    app = FastAPI(
        title="HealStation AI — Emergency Triage API",
        description=(
            "Offline clinical triage powered by Gemma 4 (gemma4:e2b) via Ollama. "
            "Use **/api/v2**; the original **/api** endpoints are deprecated and will be removed in 1.1."
        ),
        version=__version__,
        lifespan=lifespan,
    )
    install_error_handlers(app)

    # Added innermost first: requests pass RequestContext → CORS → access policy → body limit.
    app.add_middleware(
        BodySizeLimitMiddleware,
        limit_for=lambda scope: _body_limit(scope),
        on_too_large=_too_large_response,
    )
    # Before any body is read: who is asking, may they, and the audit entry for it (IAM-02, IAM-03, IAM-05).
    app.add_middleware(AuthMiddleware)
    # CORS: only the configured UI origins may call the API from a browser.
    # A wildcard would let any website the health worker visits read patient
    # triage results from this local server. No cookies are used, so no
    # credentials are allowed either.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=CORS_ALLOW_ORIGINS,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "Accept-Language", "Idempotency-Key", "X-Request-ID", "X-CSRF-Token"],
        expose_headers=["X-Request-ID", "Retry-After"],
    )
    app.add_middleware(
        RequestContextMiddleware, on_error=lambda scope, error: unhandled_response(Request(scope), error)
    )

    frontend_built = (FRONTEND_DIST_DIR / "index.html").is_file()
    if not frontend_built:

        @app.get("/")
        def read_root():
            return {"status": "healthy", "message": "HealStation AI: Doctor Assistant API is running"}

    app.include_router(v1.router)
    app.include_router(v2.router)

    # Serve the built React app (frontend/dist) from the API when it exists, so a
    # deployment is a single offline process. Mounted last: API routes win.
    if frontend_built:
        app.mount("/", StaticFiles(directory=FRONTEND_DIST_DIR, html=True), name="frontend")
    return app
