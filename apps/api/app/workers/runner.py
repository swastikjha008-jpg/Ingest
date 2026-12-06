"""Processes one claimed job: download, run the isolated child, upload artifacts, publish atomically."""
from __future__ import annotations

import json
import logging
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.logging import job_id_var
from app.models import Document
from app.pipelines.export import CONTENT_TYPES, EXTENSIONS
from app.pipelines.canonical import SCHEMA_VERSION
from app.storage.base import StorageError, artifact_path
from app.workers import queue as q

log = logging.getLogger("ingest.worker")

APP_ROOT = Path(__file__).resolve().parents[2]
ENV_ALLOWLIST = (
    "PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "VIRTUAL_ENV", "INGEST_CHILD_PRELOAD", "TIKTOKEN_CACHE_DIR",
    "DATA_GYM_CACHE_DIR", "HF_HOME", "XDG_CACHE_HOME", "MODELSCOPE_CACHE", "OMP_NUM_THREADS",
)
CANCEL_GRACE_SECONDS = 10


def _child_env(settings: Settings) -> dict[str, str]:
    """Credentials (DATABASE_URL, Supabase keys) are deliberately not passed to the child."""
    env = {k: os.environ[k] for k in ENV_ALLOWLIST if k in os.environ}
    env["PYTHONPATH"] = os.pathsep.join([str(APP_ROOT), os.environ.get("PYTHONPATH", "")]).strip(os.pathsep)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def _kill(proc: subprocess.Popen) -> None:
    try:
        os.killpg(proc.pid, signal.SIGKILL)  # the child runs in its own session/process group
    except (ProcessLookupError, PermissionError):
        pass
    proc.wait()


class _ChildResult:
    def __init__(self, kind: str, data: dict | None = None):
        self.kind, self.data = kind, data or {}  # ok | failure | cancelled | timeout | crash


def _run_child(sf, claim, settings: Settings, workdir: Path, job_file: Path) -> _ChildResult:
    proc = subprocess.Popen(
        [sys.executable, "-m", "app.workers.child", str(job_file)], cwd=workdir, env=_child_env(settings),
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
    )
    started = last_hb = time.monotonic()
    cancel_sent: float | None = None
    last_stage: str | None = None
    try:
        while True:
            rc = proc.poll()
            if rc is not None:
                break
            now = time.monotonic()
            if now - started > settings.max_processing_seconds:
                _kill(proc)
                return _ChildResult("timeout")
            if now - last_hb >= settings.heartbeat_seconds:
                last_hb = now
                if not q.heartbeat(sf, claim, settings.lease_seconds):
                    _kill(proc)
                    raise q.StaleAttempt()
                if cancel_sent is None and q.cancel_requested(sf, claim):
                    (workdir / "cancel").touch()
                    cancel_sent = now
            if cancel_sent is not None and now - cancel_sent > CANCEL_GRACE_SECONDS:
                _kill(proc)
                return _ChildResult("cancelled")
            try:
                prog = json.loads((workdir / "progress.json").read_text())
                if prog["stage"] != last_stage:
                    last_stage = prog["stage"]
                    if not q.set_stage(sf, claim, prog["stage"], int(prog["progress"])):
                        _kill(proc)
                        raise q.StaleAttempt()
            except (FileNotFoundError, ValueError, KeyError):
                pass
            time.sleep(0.1)
    except BaseException:
        if proc.poll() is None:
            _kill(proc)
        raise
    if rc == 0:
        return _ChildResult("ok", json.loads((workdir / "result.json").read_text()))
    if rc == 3:
        return _ChildResult("failure", json.loads((workdir / "error.json").read_text()))
    if rc == 4:
        return _ChildResult("cancelled")
    reason = f"signal {-rc}" if rc < 0 else f"exit code {rc}"
    return _ChildResult("crash", {"reason": reason})


def _drop_attempt_objects(sf, storage, claim, bucket: str, paths: list[str]) -> None:
    try:
        storage.delete(bucket, paths)
    except Exception:
        return  # tasks stay registered; the cleanup sweep retries
    from sqlalchemy import delete
    from app.models import StorageCleanupTask

    with sf.begin() as s:
        s.execute(delete(StorageCleanupTask).where(StorageCleanupTask.job_id == claim.job_id,
                                                   StorageCleanupTask.attempt_id == claim.attempt_id))


def process_job(sf: sessionmaker[Session], storage, settings: Settings, claim: q.Claim) -> str:
    """Returns the job's final status for this attempt: completed | failed | queued (retry) | cancelled | stale."""
    job_id_var.set(str(claim.job_id))
    workdir = Path(tempfile.mkdtemp(prefix="ingest-job-"))
    os.chmod(workdir, 0o700)
    retry_base = settings.retry_base_seconds
    try:
        with sf() as s:
            doc = s.get(Document, claim.document_id)
            if doc is None:
                return q.finish_failure(sf, claim, "DOCUMENT_MISSING", "The document no longer exists.", False, retry_base)
            src_path, filename, mime = doc.source_storage_path, doc.original_filename, doc.mime_type
        ext = src_path.rsplit(".", 1)[-1]
        fmt = "html" if ext == "htm" else ext

        q.set_stage(sf, claim, "downloading", 5)
        source = workdir / f"source.{ext}"
        try:
            storage.download_to(settings.originals_bucket, src_path, source)
        except StorageError:
            return q.finish_failure(sf, claim, "STORAGE_ERROR", "The source file could not be retrieved.", True, retry_base)

        job_file = workdir / "job.json"
        job_file.write_text(json.dumps({
            "source": str(source), "document_id": str(claim.document_id), "filename": filename, "mime_type": mime,
            "fmt": fmt, "options": claim.options, "memory_limit_mb": settings.worker_memory_limit_mb,
            "limits": {"processing_mode": settings.processing_mode, "max_pdf_pages": settings.max_pdf_pages},
        }))
        result = _run_child(sf, claim, settings, workdir, job_file)

        if result.kind == "cancelled":
            q.finish_cancelled(sf, claim)
            return "cancelled"
        if result.kind == "timeout":
            return q.finish_failure(sf, claim, "PROCESSING_TIMEOUT",
                                    f"Processing exceeded the {settings.max_processing_seconds}s limit.", False, retry_base)
        if result.kind == "crash":
            log.error("conversion process crashed", extra={"reason": result.data.get("reason")})
            return q.finish_failure(sf, claim, "WORKER_CRASH", "The conversion process stopped unexpectedly.", True, retry_base)
        if result.kind == "failure":
            d = result.data
            return q.finish_failure(sf, claim, d["code"], d["message"], bool(d.get("retryable")), retry_base)

        out = result.data
        q.set_stage(sf, claim, "persisting", 95)
        planned = {a["format"]: artifact_path(claim.owner_id, claim.document_id, claim.job_id, claim.attempt_id,
                                              f"output.{EXTENSIONS[a['format']]}") for a in out["artifacts"]}
        bucket = settings.converted_bucket
        horizon = datetime.now(timezone.utc) + timedelta(seconds=settings.max_processing_seconds + 900)
        q.register_cleanup(sf, claim, bucket, list(planned.values()), horizon)
        try:
            for a in out["artifacts"]:
                storage.put_file(bucket, planned[a["format"]], Path(a["path"]), CONTENT_TYPES[a["format"]])
        except StorageError:
            _drop_attempt_objects(sf, storage, claim, bucket, list(planned.values()))
            return q.finish_failure(sf, claim, "STORAGE_ERROR", "Result files could not be stored.", True, retry_base)

        try:
            q.publish_success(
                sf, claim,
                result=dict(parser=out["parser"], parser_version=out["parser_version"], schema_version=SCHEMA_VERSION,
                            tokenizer=out["tokenizer"], token_count=out["token_count"], chunk_count=out["chunk_count"],
                            processing_duration_ms=out["duration_ms"], warnings=out["warnings"], page_count=out["page_count"]),
                artifacts=[dict(format=a["format"], storage_path=planned[a["format"]], file_size=a["size"], sha256=a["sha256"])
                           for a in out["artifacts"]],
            )
        except q.StaleAttempt:
            _drop_attempt_objects(sf, storage, claim, bucket, list(planned.values()))
            raise
        return "completed"
    except q.StaleAttempt:
        log.warning("attempt superseded; result discarded")
        return "stale"
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
        job_id_var.set(None)
