"""Owner-scoped data access. Every lookup filters on owner_id, so another user's resource is
indistinguishable from a missing one (404, never 403): no IDOR and no existence leak."""
from __future__ import annotations

import uuid
from typing import TypeVar

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models import Artifact, Base, Collection, ConversionJob, ConversionResult, Document

T = TypeVar("T", bound=Base)


def get_owned(db: Session, model: type[T], id_: uuid.UUID, owner_id: uuid.UUID, *, lock: bool = False) -> T:
    stmt = select(model).where(model.id == id_, model.owner_id == owner_id)  # type: ignore[attr-defined]
    if lock:
        stmt = stmt.with_for_update()
    row = db.execute(stmt).scalar_one_or_none()
    if row is None:
        raise AppError("NOT_FOUND", f"{model.__name__} not found.", 404)
    return row


def storage_used_bytes(db: Session, owner_id: uuid.UUID) -> int:
    docs = db.execute(select(func.coalesce(func.sum(Document.file_size), 0)).where(Document.owner_id == owner_id)).scalar_one()
    arts = db.execute(select(func.coalesce(func.sum(Artifact.file_size), 0)).where(Artifact.owner_id == owner_id)).scalar_one()
    return int(docs) + int(arts)


def latest_jobs(db: Session, doc_ids: list[uuid.UUID]) -> dict[uuid.UUID, ConversionJob]:
    if not doc_ids:
        return {}
    rows = db.execute(
        select(ConversionJob).where(ConversionJob.document_id.in_(doc_ids))
        .order_by(ConversionJob.document_id, ConversionJob.created_at.desc())
        .distinct(ConversionJob.document_id)
    ).scalars().all()
    return {r.document_id: r for r in rows}


def latest_results(db: Session, doc_ids: list[uuid.UUID]) -> dict[uuid.UUID, ConversionResult]:
    if not doc_ids:
        return {}
    rows = db.execute(
        select(ConversionResult).where(ConversionResult.document_id.in_(doc_ids))
        .order_by(ConversionResult.document_id, ConversionResult.created_at.desc())
        .distinct(ConversionResult.document_id)
    ).scalars().all()
    return {r.document_id: r for r in rows}


def collection_counts(db: Session, owner_id: uuid.UUID) -> dict[uuid.UUID, int]:
    rows = db.execute(
        select(Document.collection_id, func.count()).where(Document.owner_id == owner_id, Document.collection_id.is_not(None))
        .group_by(Document.collection_id)
    ).all()
    return {cid: n for cid, n in rows}


__all__ = ["get_owned", "storage_used_bytes", "latest_jobs", "latest_results", "collection_counts", "Collection"]
