"""PostgreSQL-backed persistent job queue.

* Claiming uses SELECT ... FOR UPDATE SKIP LOCKED and commits immediately, so no transaction is held
  open during document processing.
* Every worker write is *fenced* on (job id, attempt_id, status='processing'): a worker whose lease
  was lost cannot change state or publish results.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, delete, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker

from app.models import (
    ACTIVE_JOB_STATUSES, Artifact, ConversionJob, ConversionResult, Document, StorageCleanupTask,
)

ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "queued": {"processing", "cancelled"},
    "processing": {"completed", "failed", "queued", "cancelled"},
    "failed": {"queued"},
    "completed": set(),
    "cancelled": set(),
}


def assert_transition(old: str, new: str) -> None:
    if new not in ALLOWED_TRANSITIONS.get(old, set()):
        raise ValueError(f"illegal job transition {old} -> {new}")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def backoff_seconds(attempt: int, base: int, cap: int = 3600) -> int:
    return min(cap, base * (2 ** max(0, attempt - 1)))


class StaleAttempt(Exception):
    """This worker no longer owns the job (lease expired, cancelled, or superseded)."""


@dataclass(frozen=True)
class Claim:
    job_id: uuid.UUID
    attempt_id: uuid.UUID
    owner_id: uuid.UUID
    document_id: uuid.UUID
    options: dict
    attempt_count: int
    max_attempts: int


def _fence(job_id, attempt_id):
    return and_(ConversionJob.id == job_id, ConversionJob.attempt_id == attempt_id,
                ConversionJob.status == "processing")


def recover_expired(sf: sessionmaker[Session], retry_base: int) -> int:
    """Re-queue (or fail) jobs whose worker lease expired, e.g. after a worker crash or restart."""
    n = 0
    with sf.begin() as s:
        rows = s.execute(
            select(ConversionJob).where(ConversionJob.status == "processing", ConversionJob.lease_expires_at < _now())
            .with_for_update(skip_locked=True)
        ).scalars().all()
        for job in rows:
            n += 1
            if job.cancel_requested:
                _settle(s, job, "cancelled", None, None)
            elif job.attempt_count >= job.max_attempts:
                _settle(s, job, "failed", "WORKER_LOST", "The worker stopped responding too many times.")
            else:
                job.status, job.current_stage, job.progress = "queued", "queued", 0
                job.lease_owner = job.lease_expires_at = job.attempt_id = None
                job.next_attempt_at = _now() + timedelta(seconds=backoff_seconds(job.attempt_count, retry_base))
                job.error_code, job.error_message = "WORKER_LOST", "The worker stopped responding; retrying."
    return n


def _settle(s: Session, job: ConversionJob, status: str, code: str | None, message: str | None) -> None:
    assert_transition(job.status, status)
    job.status = status
    job.error_code, job.error_message = code, message
    job.completed_at = _now()
    job.lease_owner = job.lease_expires_at = None
    job.current_stage = status
    if status == "cancelled":
        job.progress = 0
    doc = s.get(Document, job.document_id)
    if doc is not None and doc.status == "processing":
        has_result = s.execute(select(ConversionResult.id).where(ConversionResult.document_id == doc.id).limit(1)).first()
        # an earlier successful conversion keeps the document "converted"
        doc.status = "converted" if has_result else ("failed" if status == "failed" else "uploaded")


def claim_job(sf: sessionmaker[Session], worker_id: str, lease_seconds: int) -> Claim | None:
    now = _now()
    with sf.begin() as s:
        job = s.execute(
            select(ConversionJob).where(ConversionJob.status == "queued", ConversionJob.next_attempt_at <= now)
            .order_by(ConversionJob.created_at).with_for_update(skip_locked=True).limit(1)
        ).scalar_one_or_none()
        if job is None:
            return None
        assert_transition(job.status, "processing")
        job.status = "processing"
        job.attempt_count += 1
        job.attempt_id = uuid.uuid4()
        job.lease_owner = worker_id
        job.lease_expires_at = now + timedelta(seconds=lease_seconds)
        job.started_at = job.started_at or now
        job.current_stage, job.progress = "claimed", 0
        job.error_code = job.error_message = None
        doc = s.get(Document, job.document_id)
        if doc is not None:
            doc.status = "processing"
        claim = Claim(job.id, job.attempt_id, job.owner_id, job.document_id, dict(job.options),
                      job.attempt_count, job.max_attempts)
    return claim  # transaction committed: lease is visible, no lock is held while processing


def heartbeat(sf: sessionmaker[Session], c: Claim, lease_seconds: int) -> bool:
    """Extend the lease. Returns False if this attempt no longer owns the job."""
    with sf.begin() as s:
        res = s.execute(update(ConversionJob).where(_fence(c.job_id, c.attempt_id))
                        .values(lease_expires_at=_now() + timedelta(seconds=lease_seconds)))
        return res.rowcount == 1


def set_stage(sf: sessionmaker[Session], c: Claim, stage: str, progress: int) -> bool:
    with sf.begin() as s:
        res = s.execute(update(ConversionJob).where(_fence(c.job_id, c.attempt_id))
                        .values(current_stage=stage, progress=min(progress, 99)))
        return res.rowcount == 1


def cancel_requested(sf: sessionmaker[Session], c: Claim) -> bool:
    with sf() as s:
        v = s.execute(select(ConversionJob.cancel_requested).where(ConversionJob.id == c.job_id)).scalar_one_or_none()
        return bool(v)


def register_cleanup(sf: sessionmaker[Session], c: Claim, bucket: str, paths: list[str], not_before: datetime) -> None:
    """Record planned artifact objects BEFORE uploading them, so a crash cannot orphan them."""
    with sf.begin() as s:
        for p in paths:
            s.execute(pg_insert(StorageCleanupTask).values(
                bucket=bucket, path=p, reason="attempt", job_id=c.job_id, attempt_id=c.attempt_id, not_before=not_before,
            ).on_conflict_do_nothing(constraint="uq_cleanup_bucket_path"))


def publish_success(sf: sessionmaker[Session], c: Claim, result: dict, artifacts: list[dict]) -> uuid.UUID:
    """Atomically publish the result. Raises StaleAttempt if the attempt no longer owns the job."""
    result = dict(result)
    page_count = result.pop("page_count", None)  # a documents column, not a results column
    with sf.begin() as s:
        job = s.execute(select(ConversionJob).where(ConversionJob.id == c.job_id).with_for_update()).scalar_one_or_none()
        if job is None or job.attempt_id != c.attempt_id or job.status != "processing" or job.cancel_requested:
            raise StaleAttempt()
        res_id = uuid.uuid4()
        inserted = s.execute(
            pg_insert(ConversionResult).values(
                id=res_id, owner_id=c.owner_id, document_id=c.document_id, job_id=c.job_id, **result,
            ).on_conflict_do_nothing(constraint="uq_results_job").returning(ConversionResult.id)
        ).scalar_one_or_none()
        if inserted is None:  # already published by an earlier attempt of this job: keep that one
            res_id = s.execute(select(ConversionResult.id).where(ConversionResult.job_id == c.job_id)).scalar_one()
        else:
            for a in artifacts:
                s.execute(pg_insert(Artifact).values(owner_id=c.owner_id, result_id=res_id, **a)
                          .on_conflict_do_nothing(constraint="uq_artifacts_result_format"))
        job.status, job.current_stage, job.progress = "completed", "completed", 100
        job.completed_at = _now()
        job.lease_owner = job.lease_expires_at = None
        job.error_code = job.error_message = None
        doc = s.get(Document, c.document_id)
        if doc is not None:
            doc.status = "converted"
            if page_count is not None and doc.page_count is None:
                doc.page_count = page_count
        # the attempt's objects are now referenced by the database: stop tracking them for cleanup
        s.execute(delete(StorageCleanupTask).where(StorageCleanupTask.job_id == c.job_id,
                                                   StorageCleanupTask.attempt_id == c.attempt_id))
        return res_id


def finish_failure(sf: sessionmaker[Session], c: Claim, code: str, message: str, retryable: bool, retry_base: int) -> str:
    """Record a failed attempt. Returns the job's new status ('queued' for a retry, else 'failed')."""
    with sf.begin() as s:
        job = s.execute(select(ConversionJob).where(_fence(c.job_id, c.attempt_id)).with_for_update()).scalar_one_or_none()
        if job is None:
            raise StaleAttempt()
        if job.cancel_requested:
            _settle(s, job, "cancelled", None, None)
            return "cancelled"
        if retryable and job.attempt_count < job.max_attempts:
            job.status, job.current_stage, job.progress = "queued", "queued", 0
            job.lease_owner = job.lease_expires_at = job.attempt_id = None
            job.next_attempt_at = _now() + timedelta(seconds=backoff_seconds(job.attempt_count, retry_base))
            job.error_code, job.error_message = code, message
            return "queued"
        _settle(s, job, "failed", code, message)
        return "failed"


def finish_cancelled(sf: sessionmaker[Session], c: Claim) -> None:
    with sf.begin() as s:
        job = s.execute(select(ConversionJob).where(_fence(c.job_id, c.attempt_id)).with_for_update()).scalar_one_or_none()
        if job is None:
            raise StaleAttempt()
        _settle(s, job, "cancelled", None, None)


def sweep_cleanup(sf: sessionmaker[Session], storage, batch: int = 50) -> int:
    """Delete objects whose cleanup is due. Rows are removed only after storage confirms deletion."""
    done = 0
    with sf() as s:
        tasks = s.execute(
            select(StorageCleanupTask).where(StorageCleanupTask.not_before <= _now())
            .order_by(StorageCleanupTask.not_before).limit(batch)
        ).scalars().all()
    for t in tasks:
        # An attempt's objects that were published are no longer tracked; anything still tracked is orphaned.
        try:
            storage.delete(t.bucket, [t.path])
        except Exception:
            with sf.begin() as s:
                s.execute(update(StorageCleanupTask).where(StorageCleanupTask.id == t.id)
                          .values(attempts=StorageCleanupTask.attempts + 1,
                                  not_before=_now() + timedelta(seconds=min(3600, 30 * 2 ** min(t.attempts, 7)))))
            continue
        with sf.begin() as s:
            s.execute(delete(StorageCleanupTask).where(StorageCleanupTask.id == t.id))
        done += 1
    return done


def active_job_count(s: Session, owner_id) -> int:
    from sqlalchemy import func

    return s.execute(select(func.count()).select_from(ConversionJob).where(
        ConversionJob.owner_id == owner_id, ConversionJob.status.in_(ACTIVE_JOB_STATUSES))).scalar_one()
