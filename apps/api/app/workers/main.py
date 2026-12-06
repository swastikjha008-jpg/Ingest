"""Worker entry point: `python -m app.workers.main` (one worker process, WORKER_CONCURRENCY loops)."""
from __future__ import annotations

import logging
import os
import signal
import socket
import threading
import time
import uuid

from app.core.config import get_settings
from app.core.db import get_session_factory
from app.core.logging import configure_logging
from app.storage import get_storage
from app.workers import queue as q
from app.workers.runner import process_job

log = logging.getLogger("ingest.worker")
MAINTENANCE_INTERVAL = 30.0


def worker_loop(stop: threading.Event, name: str, once: bool = False) -> None:
    settings = get_settings()
    sf = get_session_factory()
    storage = get_storage()
    worker_id = f"{socket.gethostname()}-{os.getpid()}-{name}-{uuid.uuid4().hex[:6]}"
    last_maint = 0.0
    log.info("worker started", extra={"worker_id": worker_id})
    while not stop.is_set():
        try:
            if time.monotonic() - last_maint > MAINTENANCE_INTERVAL:
                last_maint = time.monotonic()
                recovered = q.recover_expired(sf, settings.retry_base_seconds)
                swept = q.sweep_cleanup(sf, storage)
                if recovered or swept:
                    log.info("maintenance", extra={"recovered_jobs": recovered, "cleaned_objects": swept})
            claim = q.claim_job(sf, worker_id, settings.lease_seconds)
            if claim is None:
                if once:
                    return
                stop.wait(settings.worker_poll_seconds)
                continue
            status = process_job(sf, storage, settings, claim)
            log.info("job finished", extra={"job_id": str(claim.job_id), "status": status, "attempt": claim.attempt_count})
        except Exception as exc:  # keep the worker alive; the lease mechanism recovers the job
            log.error("worker loop error", extra={"exc_type": type(exc).__name__})
            stop.wait(settings.worker_poll_seconds)


def start_workers(stop: threading.Event, concurrency: int) -> list[threading.Thread]:
    threads = [threading.Thread(target=worker_loop, args=(stop, f"w{i}"), daemon=True) for i in range(concurrency)]
    for t in threads:
        t.start()
    return threads


def main() -> None:
    configure_logging()
    settings = get_settings()
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    threads = start_workers(stop, settings.worker_concurrency)
    while not stop.is_set() and any(t.is_alive() for t in threads):
        stop.wait(1.0)
    for t in threads:
        t.join(timeout=15)


if __name__ == "__main__":
    main()
