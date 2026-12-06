from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.deps import require_scope
from app.core.errors import AppError
from app.core.security import Principal
from app.models import Artifact, ConversionJob, ConversionResult
from app.repositories.queries import get_owned
from app.schemas import ArtifactOut, JobOut, Page, ResultOut
from app.services import jobs as svc

router = APIRouter(tags=["jobs"])


@router.get("/jobs", response_model=Page[JobOut])
def list_jobs(status: str | None = Query(default=None, pattern="^(queued|processing|completed|failed|cancelled)$"),
              document_id: uuid.UUID | None = None, page: int = Query(default=1, ge=1),
              page_size: int = Query(default=20, ge=1, le=100),
              p: Principal = Depends(require_scope("read")), db: Session = Depends(get_db)):
    stmt = select(ConversionJob).where(ConversionJob.owner_id == p.user_id)
    if status:
        stmt = stmt.where(ConversionJob.status == status)
    if document_id:
        stmt = stmt.where(ConversionJob.document_id == document_id)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(stmt.order_by(ConversionJob.created_at.desc(), ConversionJob.id)
                      .limit(page_size).offset((page - 1) * page_size)).scalars().all()
    return Page(items=[svc.job_out(j) for j in rows], total=total, page=page, page_size=page_size)


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: uuid.UUID, p: Principal = Depends(require_scope("read")), db: Session = Depends(get_db)):
    return svc.job_out(get_owned(db, ConversionJob, job_id, p.user_id))


@router.post("/jobs/{job_id}/cancel", response_model=JobOut)
def cancel(job_id: uuid.UUID, p: Principal = Depends(require_scope("convert")), db: Session = Depends(get_db)):
    return svc.job_out(svc.cancel_job(db, p.user_id, job_id))


@router.post("/jobs/{job_id}/retry", response_model=JobOut, status_code=202)
def retry(job_id: uuid.UUID, p: Principal = Depends(require_scope("convert")), db: Session = Depends(get_db),
          settings: Settings = Depends(get_settings)):
    return svc.job_out(svc.retry_job(db, settings, p.user_id, job_id))


@router.get("/jobs/{job_id}/result", response_model=ResultOut)
def result(job_id: uuid.UUID, p: Principal = Depends(require_scope("read")), db: Session = Depends(get_db)):
    job = get_owned(db, ConversionJob, job_id, p.user_id)
    if job.status != "completed":
        raise AppError("RESULT_NOT_READY", f"The job is {job.status}; no result is available.", 409, job.status in ("queued", "processing"))
    r = db.execute(select(ConversionResult).where(ConversionResult.job_id == job.id, ConversionResult.owner_id == p.user_id)).scalar_one_or_none()
    if r is None:
        raise AppError("NOT_FOUND", "Result not found.", 404)
    arts = db.execute(select(Artifact).where(Artifact.result_id == r.id, Artifact.owner_id == p.user_id)).scalars().all()
    return ResultOut(id=r.id, job_id=r.job_id, document_id=r.document_id, parser=r.parser, parser_version=r.parser_version,
                     schema_version=r.schema_version, tokenizer=r.tokenizer, token_count=r.token_count,
                     chunk_count=r.chunk_count, processing_duration_ms=r.processing_duration_ms, warnings=list(r.warnings),
                     created_at=r.created_at, artifacts=[ArtifactOut.model_validate(a) for a in arts])
