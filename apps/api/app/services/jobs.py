"""Conversion job creation, cancellation and retry."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.models import ACTIVE_JOB_STATUSES, ConversionJob, Document
from app.pipelines.options import ConversionOptions
from app.pipelines.tokenize import TokenizerError, validate_tokenizer_name
from app.repositories.queries import get_owned
from app.services.capabilities import capabilities
from app.workers.queue import active_job_count, assert_transition


def validate_options(raw: dict, fmt: str, settings: Settings) -> ConversionOptions:
    """Reject anything the deployment cannot honestly deliver, rather than pretending it ran."""
    try:
        opts = ConversionOptions.model_validate(raw)
    except ValidationError as exc:
        msg = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:4])
        raise AppError("INVALID_OPTIONS", msg, 422) from None
    try:
        validate_tokenizer_name(opts.tokenizer)
    except TokenizerError as exc:
        raise AppError("INVALID_TOKENIZER", str(exc), 422) from None
    if not settings.min_chunk_size <= opts.chunk_size <= settings.max_chunk_size:
        raise AppError("INVALID_OPTIONS", f"chunk_size must be between {settings.min_chunk_size} and {settings.max_chunk_size}.", 422)
    cap = capabilities(settings)
    if opts.engine == "full" and not cap["engines"]["full"]["available"]:
        raise AppError("UNSUPPORTED_OPTION", "Full processing is not available on this server. " + (cap["engines"]["full"]["reason_unavailable"] or ""), 422)
    if opts.ocr == "force" and not cap["features"]["ocr"]:
        raise AppError("UNSUPPORTED_OPTION", "OCR is not available on this server (requires Full mode with RapidOCR).", 422)
    if opts.ocr != "off" and fmt != "pdf" and opts.ocr == "force":
        raise AppError("UNSUPPORTED_OPTION", "OCR applies to PDF documents only.", 422)
    if opts.engine == "lite" and opts.ocr == "force":
        raise AppError("UNSUPPORTED_OPTION", "OCR is not available in Lite mode.", 422)
    return opts


def job_out(job: ConversionJob) -> dict:
    d = {c.name: getattr(job, c.name) for c in ConversionJob.__table__.columns}
    d["retryable"] = job.status == "failed" and job.error_code not in NON_RETRYABLE_CODES
    return d


# Failures caused by the document itself: a manual retry cannot help unless options change.
NON_RETRYABLE_CODES = {"CORRUPT_DOCUMENT", "PASSWORD_PROTECTED", "EMPTY_DOCUMENT", "DOCUMENT_MISSING"}


def create_job(db: Session, settings: Settings, owner_id: uuid.UUID, document_id: uuid.UUID,
               raw_options: dict, idempotency_key: str | None) -> tuple[ConversionJob, bool]:
    """Returns (job, created). Serialised per document by a row lock."""
    if idempotency_key is not None and not (1 <= len(idempotency_key) <= 128 and idempotency_key.isprintable()):
        raise AppError("INVALID_IDEMPOTENCY_KEY", "Idempotency-Key must be 1-128 printable characters.", 422)
    doc = get_owned(db, Document, document_id, owner_id, lock=True)
    fmt = {"application/pdf": "pdf"}.get(doc.mime_type) or doc.source_storage_path.rsplit(".", 1)[-1]
    opts = validate_options(raw_options, fmt, settings)
    options = opts.model_dump(mode="json")

    if idempotency_key:
        existing = db.execute(select(ConversionJob).where(
            ConversionJob.owner_id == owner_id, ConversionJob.idempotency_key == idempotency_key)).scalar_one_or_none()
        if existing is not None:
            if existing.document_id != document_id or existing.options != options:
                raise AppError("IDEMPOTENCY_CONFLICT", "This Idempotency-Key was already used with a different request.", 409)
            return existing, False

    if db.execute(select(ConversionJob.id).where(ConversionJob.document_id == document_id,
                                                  ConversionJob.status.in_(ACTIVE_JOB_STATUSES)).limit(1)).first():
        raise AppError("JOB_ALREADY_ACTIVE", "This document already has a conversion in progress.", 409)
    if active_job_count(db, owner_id) >= settings.max_concurrent_jobs_per_user:
        raise AppError("CONCURRENT_JOB_LIMIT", f"You can run {settings.max_concurrent_jobs_per_user} conversion(s) at a time.", 429, True)

    job = ConversionJob(owner_id=owner_id, document_id=document_id, options=options, idempotency_key=idempotency_key,
                        max_attempts=settings.max_job_attempts)
    db.add(job)
    try:
        db.commit()
    except IntegrityError:  # concurrent request with the same idempotency key
        db.rollback()
        existing = db.execute(select(ConversionJob).where(
            ConversionJob.owner_id == owner_id, ConversionJob.idempotency_key == idempotency_key)).scalar_one_or_none()
        if existing is None:
            raise
        return existing, False
    return job, True


def cancel_job(db: Session, owner_id: uuid.UUID, job_id: uuid.UUID) -> ConversionJob:
    job = get_owned(db, ConversionJob, job_id, owner_id, lock=True)
    if job.status == "queued":
        assert_transition(job.status, "cancelled")
        job.status, job.current_stage, job.progress = "cancelled", "cancelled", 0
        job.completed_at = datetime.now(timezone.utc)
        doc = db.get(Document, job.document_id)
        if doc is not None and doc.status == "processing":
            doc.status = "uploaded"
    elif job.status == "processing":
        job.cancel_requested = True  # cooperative: the worker stops between stages / within its next heartbeat
    else:
        raise AppError("JOB_NOT_CANCELLABLE", f"A {job.status} job cannot be cancelled.", 409)
    db.commit()
    return job


def retry_job(db: Session, settings: Settings, owner_id: uuid.UUID, job_id: uuid.UUID) -> ConversionJob:
    job = get_owned(db, ConversionJob, job_id, owner_id, lock=True)
    if job.status != "failed":
        raise AppError("JOB_NOT_RETRYABLE", "Only failed jobs can be retried.", 409)
    if job.error_code in NON_RETRYABLE_CODES:
        raise AppError("JOB_NOT_RETRYABLE", "This failure is caused by the document itself and will not change on retry.", 409)
    get_owned(db, Document, job.document_id, owner_id, lock=True)
    if active_job_count(db, owner_id) >= settings.max_concurrent_jobs_per_user:
        raise AppError("CONCURRENT_JOB_LIMIT", "Another conversion is already running.", 429, True)
    assert_transition("failed", "queued")
    job.status, job.current_stage, job.progress = "queued", "queued", 0
    job.attempt_count, job.attempt_id, job.cancel_requested = 0, None, False
    job.error_code = job.error_message = job.completed_at = None
    job.next_attempt_at = datetime.now(timezone.utc)
    db.execute(update(Document).where(Document.id == job.document_id).values(status="processing"))
    db.commit()
    return job
