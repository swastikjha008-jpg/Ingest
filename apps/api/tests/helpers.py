from __future__ import annotations

import uuid
from pathlib import Path

from app.core.config import get_settings
from app.core.db import get_session_factory
from app.storage import get_storage
from app.workers import queue as q
from app.workers.runner import process_job


def upload(client, headers, path: Path, name: str | None = None, **form):
    with path.open("rb") as fh:
        return client.post("/api/v1/documents/upload", headers=headers, files={"file": (name or path.name, fh)}, data=form)


def run_worker_once(settings=None) -> tuple[str, q.Claim] | None:
    """Claim and fully process one queued job, exactly as the worker loop does."""
    s = settings or get_settings()
    sf = get_session_factory()
    claim = q.claim_job(sf, "test-worker", s.lease_seconds)
    if claim is None:
        return None
    return process_job(sf, get_storage(), s, claim), claim


def upload_and_convert(client, headers, path: Path, options: dict | None = None):
    r = upload(client, headers, path)
    assert r.status_code == 201, r.text
    doc = r.json()
    j = client.post(f"/api/v1/documents/{doc['id']}/convert", headers=headers, json=options or {})
    assert j.status_code == 202, j.text
    return doc, j.json()


def new_id() -> uuid.UUID:
    return uuid.uuid4()
