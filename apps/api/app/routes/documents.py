from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, Header, Query, Response, UploadFile
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.deps import require_scope
from app.core.errors import AppError
from app.core.security import Principal
from app.models import ACTIVE_JOB_STATUSES, Collection, ConversionJob, Document
from app.repositories.queries import get_owned, latest_jobs, latest_results
from app.schemas import (
    FORMAT_BY_MIME, DocumentOut, DocumentPatch, JobBrief, JobOut, MoveRequest, Page, ResultBrief,
)
from app.services import documents as svc
from app.services import jobs as jobs_svc
from app.services.inspect import sanitize_filename
from app.storage import get_storage

router = APIRouter(tags=["documents"])


def doc_out(d: Document, job=None, result=None) -> DocumentOut:
    return DocumentOut(
        id=d.id, original_filename=d.original_filename, mime_type=d.mime_type,
        format=FORMAT_BY_MIME.get(d.mime_type, "unknown"), file_size=d.file_size, sha256=d.sha256,
        page_count=d.page_count, status=d.status, collection_id=d.collection_id, created_at=d.created_at,
        updated_at=d.updated_at,
        latest_job=JobBrief.model_validate(job) if job else None,
        latest_result=ResultBrief(id=result.id, job_id=result.job_id, parser=result.parser,
                                  parser_version=result.parser_version, tokenizer=result.tokenizer,
                                  token_count=result.token_count, chunk_count=result.chunk_count) if result else None,
    )


def docs_out(db: Session, docs: list[Document]) -> list[DocumentOut]:
    ids = [d.id for d in docs]
    jobs, results = latest_jobs(db, ids), latest_results(db, ids)
    return [doc_out(d, jobs.get(d.id), results.get(d.id)) for d in docs]


@router.post("/documents/upload", response_model=DocumentOut, status_code=201)
def upload(file: UploadFile = File(...), collection_id: uuid.UUID | None = Form(default=None),
           p: Principal = Depends(require_scope("upload")), db: Session = Depends(get_db),
           settings: Settings = Depends(get_settings)):
    doc = svc.upload_document(db, get_storage(), settings, p.user_id, file.filename, file.file, collection_id)
    return doc_out(doc)


@router.get("/documents", response_model=Page[DocumentOut])
def list_documents(
    q: str | None = Query(default=None, max_length=100), format: str | None = Query(default=None, pattern="^(pdf|docx|pptx|xlsx|html|txt)$"),
    status: str | None = Query(default=None, pattern="^(uploaded|processing|converted|failed)$"),
    collection_id: uuid.UUID | None = None, unfiled: bool = False,
    page: int = Query(default=1, ge=1), page_size: int = Query(default=20, ge=1, le=100),
    sort: Literal["created_desc", "created_asc", "name"] = "created_desc",
    p: Principal = Depends(require_scope("read")), db: Session = Depends(get_db),
):
    stmt = select(Document).where(Document.owner_id == p.user_id)
    if q:
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        stmt = stmt.where(Document.original_filename.ilike(like, escape="\\"))
    if format:
        mime = next(m for m, f in FORMAT_BY_MIME.items() if f == format)
        stmt = stmt.where(Document.mime_type == mime)
    if status:
        stmt = stmt.where(Document.status == status)
    if collection_id:
        stmt = stmt.where(Document.collection_id == collection_id)
    if unfiled:
        stmt = stmt.where(Document.collection_id.is_(None))
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    order = {"created_desc": Document.created_at.desc(), "created_asc": Document.created_at.asc(), "name": Document.original_filename}[sort]
    rows = db.execute(stmt.order_by(order, Document.id).limit(page_size).offset((page - 1) * page_size)).scalars().all()
    return Page(items=docs_out(db, list(rows)), total=total, page=page, page_size=page_size)


@router.get("/documents/{document_id}", response_model=DocumentOut)
def get_document(document_id: uuid.UUID, p: Principal = Depends(require_scope("read")), db: Session = Depends(get_db)):
    d = get_owned(db, Document, document_id, p.user_id)
    return docs_out(db, [d])[0]


@router.patch("/documents/{document_id}", response_model=DocumentOut)
def rename_document(document_id: uuid.UUID, body: DocumentPatch, p: Principal = Depends(require_scope("upload")),
                    db: Session = Depends(get_db)):
    d = get_owned(db, Document, document_id, p.user_id)
    d.original_filename = sanitize_filename(body.original_filename)
    db.commit()
    return docs_out(db, [d])[0]


@router.delete("/documents/{document_id}", status_code=204)
def delete_document(document_id: uuid.UUID, p: Principal = Depends(require_scope("upload")), db: Session = Depends(get_db),
                    settings: Settings = Depends(get_settings)):
    svc.delete_document(db, get_storage(), settings, p.user_id, document_id)
    return Response(status_code=204)


@router.put("/documents/{document_id}/collection", response_model=DocumentOut)
def move_document(document_id: uuid.UUID, body: MoveRequest, p: Principal = Depends(require_scope("upload")),
                  db: Session = Depends(get_db)):
    """Move into a collection, or out of any collection with {"collection_id": null}. One transaction."""
    d = get_owned(db, Document, document_id, p.user_id, lock=True)
    if body.collection_id is not None:
        get_owned(db, Collection, body.collection_id, p.user_id)
    d.collection_id = body.collection_id
    db.commit()
    return docs_out(db, [d])[0]


@router.post("/documents/{document_id}/convert", response_model=JobOut, status_code=202)
def convert(document_id: uuid.UUID, response: Response, body: dict | None = None,
            idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
            p: Principal = Depends(require_scope("convert")), db: Session = Depends(get_db),
            settings: Settings = Depends(get_settings)):
    job, created = jobs_svc.create_job(db, settings, p.user_id, document_id, body or {}, idempotency_key)
    if not created:
        response.headers["Idempotent-Replayed"] = "true"
    response.headers["Location"] = f"/api/v1/jobs/{job.id}"
    return jobs_svc.job_out(job)
