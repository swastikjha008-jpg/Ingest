"""Upload and deletion workflows."""
from __future__ import annotations

import hashlib
import logging
import os
import tempfile
import uuid
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.models import ACTIVE_JOB_STATUSES, Artifact, Collection, ConversionJob, ConversionResult, Document, StorageCleanupTask
from app.repositories.queries import get_owned, storage_used_bytes
from app.services.inspect import extension_of, inspect_upload, sanitize_filename
from app.storage.base import StorageError, ObjectStorage, source_path

log = logging.getLogger("ingest.documents")
CHUNK = 1 << 20


def _stream_to_temp(stream: BinaryIO, limit: int) -> tuple[Path, int, str]:
    """Copy the upload into a bounded temp file, enforcing the byte limit while streaming."""
    fd, name = tempfile.mkstemp(prefix="ingest-upload-")
    path = Path(name)
    h = hashlib.sha256()
    size = 0
    try:
        with os.fdopen(fd, "wb") as out:
            while chunk := stream.read(CHUNK):
                size += len(chunk)
                if size > limit:
                    raise AppError("FILE_TOO_LARGE", f"The file exceeds the {limit // (1024 * 1024)} MB limit.", 413)
                h.update(chunk)
                out.write(chunk)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return path, size, h.hexdigest()


def upload_document(db: Session, storage: ObjectStorage, settings: Settings, owner_id: uuid.UUID,
                    filename: str | None, stream: BinaryIO, collection_id: uuid.UUID | None) -> Document:
    if collection_id is not None:
        get_owned(db, Collection, collection_id, owner_id)  # ownership of the target collection
    display = sanitize_filename(filename)
    tmp, size, digest = _stream_to_temp(stream, settings.max_upload_bytes)
    object_path: str | None = None
    try:
        if size == 0:
            raise AppError("EMPTY_FILE", "The uploaded file is empty.", 422)
        info = inspect_upload(tmp, display, settings)
        quota = settings.user_storage_quota_mb * 1024 * 1024
        if storage_used_bytes(db, owner_id) + size > quota:
            raise AppError("STORAGE_QUOTA_EXCEEDED", "Your storage quota is full. Delete documents to free space.", 413)

        doc_id = uuid.uuid4()
        ext = "html" if info.format == "html" else info.format
        object_path = source_path(owner_id, doc_id, ext)
        try:
            storage.put_file(settings.originals_bucket, object_path, tmp, info.mime_type)
        except StorageError:
            object_path = None
            raise AppError("STORAGE_ERROR", "The file could not be stored. Please try again.", 502, True) from None
        try:
            doc = Document(id=doc_id, owner_id=owner_id, collection_id=collection_id, original_filename=display,
                           mime_type=info.mime_type, file_size=size, source_storage_path=object_path, sha256=digest,
                           page_count=info.page_count, status="uploaded")
            db.add(doc)
            db.commit()
        except Exception:
            db.rollback()
            _best_effort_delete(db, storage, settings.originals_bucket, object_path, "failed_upload")
            raise
        return doc
    finally:
        tmp.unlink(missing_ok=True)


def _best_effort_delete(db: Session, storage: ObjectStorage, bucket: str, path: str, reason: str) -> None:
    """Delete now; if storage is down, persist a cleanup task so it is retried."""
    try:
        storage.delete(bucket, [path])
    except Exception:
        try:
            db.execute(pg_insert(StorageCleanupTask).values(bucket=bucket, path=path, reason=reason)
                       .on_conflict_do_nothing(constraint="uq_cleanup_bucket_path"))
            db.commit()
        except Exception:
            db.rollback()
            log.error("could not record storage cleanup task")


def delete_document(db: Session, storage: ObjectStorage, settings: Settings, owner_id: uuid.UUID, doc_id: uuid.UUID) -> None:
    """Row-lock the document, refuse while a conversion is active (no race with workers), then
    delete DB rows and enqueue storage cleanup in ONE transaction. Storage deletion is retried until done."""
    doc = get_owned(db, Document, doc_id, owner_id, lock=True)
    active = db.execute(select(ConversionJob.id).where(
        ConversionJob.document_id == doc.id, ConversionJob.status.in_(ACTIVE_JOB_STATUSES)).limit(1)).first()
    if active:
        raise AppError("CONVERSION_ACTIVE", "Cancel the running conversion before deleting this document.", 409)
    paths = [(settings.originals_bucket, doc.source_storage_path)]
    arts = db.execute(select(Artifact.storage_path).join(ConversionResult, ConversionResult.id == Artifact.result_id)
                      .where(ConversionResult.document_id == doc.id)).scalars().all()
    paths += [(settings.converted_bucket, p) for p in arts]
    for bucket, path in paths:
        db.execute(pg_insert(StorageCleanupTask).values(bucket=bucket, path=path, reason="document_deleted")
                   .on_conflict_do_nothing(constraint="uq_cleanup_bucket_path"))
    db.delete(doc)  # jobs, results and artifacts cascade
    db.commit()
    for bucket, path in paths:  # fast path; the worker sweep retries anything that fails
        try:
            storage.delete(bucket, [path])
            db.execute(StorageCleanupTask.__table__.delete().where(
                StorageCleanupTask.bucket == bucket, StorageCleanupTask.path == path))
            db.commit()
        except Exception:
            db.rollback()
