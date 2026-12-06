"""FastAPI application. CPU-heavy parsing never runs here: it happens in the worker's child process."""
from __future__ import annotations

import logging
import threading
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse

from app.core import ratelimit
from app.core.config import get_settings
from app.core.errors import AppError, error_body, install_error_handlers
from app.core.logging import configure_logging, request_id_var

log = logging.getLogger("ingest.api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging()
    ratelimit.configure(settings.rate_limit_per_minute)
    stop = threading.Event()
    app.state.embedded_worker_stop = stop
    if getattr(app.state, "embedded_worker", False):
        from app.workers.main import start_workers

        start_workers(stop, settings.worker_concurrency)  # optional co-located worker (single-instance demo)
    yield
    stop.set()


def create_app(embedded_worker: bool = False) -> FastAPI:
    import os

    settings = get_settings()  # fails fast on invalid configuration
    app = FastAPI(title="Ingest API", version="0.1.0", lifespan=lifespan,
                  description="Documents in. Context out. Document ingestion infrastructure for AI.",
                  docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)
    app.state.embedded_worker = embedded_worker or os.environ.get("EMBEDDED_WORKER", "").lower() in ("1", "true")
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list, allow_credentials=False,
                       allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
                       allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
                       expose_headers=["X-Request-ID", "Retry-After", "Idempotent-Replayed", "Location"])
    install_error_handlers(app)

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        rid = request.headers.get("x-request-id", "")
        rid = rid if 8 <= len(rid) <= 64 and rid.replace("-", "").isalnum() else str(uuid.uuid4())
        token = request_id_var.set(rid)
        start = time.monotonic()
        try:
            ip = request.client.host if request.client else "unknown"
            try:
                ratelimit.ip_limiter.check(ip)
            except AppError as exc:
                return JSONResponse(error_body(exc.code, exc.message, True), status_code=429,
                                    headers={**getattr(exc, "headers", {}), "X-Request-ID": rid})
            # Reject oversize bodies early from Content-Length (streaming enforcement is in the upload service).
            cl = request.headers.get("content-length")
            if cl and cl.isdigit() and request.url.path.endswith("/documents/upload") \
                    and int(cl) > settings.max_upload_bytes + 1_048_576:
                return JSONResponse(error_body("FILE_TOO_LARGE", f"The file exceeds the {settings.max_upload_size_mb} MB limit."),
                                    status_code=413, headers={"X-Request-ID": rid})
            response = await call_next(request)
            response.headers["X-Request-ID"] = rid
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["Cache-Control"] = "no-store"
            log.info("request", extra={"method": request.method, "path": request.url.path, "status": response.status_code,
                                       "ms": int((time.monotonic() - start) * 1000), "user_id": getattr(request.state, "user_id", None)})
            return response
        finally:
            request_id_var.reset(token)

    from app.routes import artifacts, collections, developer, documents, jobs, system

    for r in (system.router, documents.router, jobs.router, artifacts.router, collections.router, developer.router):
        app.include_router(r, prefix="/api/v1")
    return app


def __getattr__(name: str):  # `uvicorn app.main:app` builds the app lazily so tests can set env first
    if name == "app":
        app = create_app()
        globals()["app"] = app
        return app
    raise AttributeError(name)
