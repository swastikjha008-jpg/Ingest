from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.deps import require_scope
from app.core.errors import AppError
from app.core.security import Principal
from app.models import Artifact, Document
from app.models import ConversionResult
from app.pipelines.export import EXTENSIONS
from app.repositories.queries import get_owned
from app.schemas import ArtifactPreview, DownloadLink
from app.storage import get_storage
from app.storage.base import StorageError

router = APIRouter(tags=["artifacts"])


def _owned_artifact(db: Session, artifact_id: uuid.UUID, owner_id: uuid.UUID) -> Artifact:
    return get_owned(db, Artifact, artifact_id, owner_id)


@router.get("/artifacts/{artifact_id}/preview", response_model=ArtifactPreview)
def preview(artifact_id: uuid.UUID, p: Principal = Depends(require_scope("read")), db: Session = Depends(get_db),
            settings: Settings = Depends(get_settings)):
    """Returns raw text as JSON data. It is never served as HTML; clients must render it as text or
    sanitized Markdown (remote images and scripts are stripped by the extraction pipeline too)."""
    a = _owned_artifact(db, artifact_id, p.user_id)
    try:
        data, truncated = get_storage().read_bytes(settings.converted_bucket, a.storage_path, settings.preview_max_bytes)
    except StorageError:
        raise AppError("STORAGE_ERROR", "The artifact could not be read.", 502, True) from None
    return ArtifactPreview(artifact_id=a.id, format=a.format, size=a.file_size, truncated=truncated,
                           content=data.decode("utf-8", errors="ignore"))


@router.get("/artifacts/{artifact_id}/download", response_model=DownloadLink)
def download(artifact_id: uuid.UUID, p: Principal = Depends(require_scope("read")), db: Session = Depends(get_db),
             settings: Settings = Depends(get_settings)):
    """Returns a short-lived signed URL (buckets are private)."""
    a = _owned_artifact(db, artifact_id, p.user_id)
    doc_name = db.query(Document.original_filename).join(ConversionResult, ConversionResult.document_id == Document.id) \
        .filter(ConversionResult.id == a.result_id).scalar() or "document"
    stem = doc_name.rsplit(".", 1)[0][:80]
    try:
        url = get_storage().signed_url(settings.converted_bucket, a.storage_path, settings.signed_url_seconds)
    except StorageError:
        raise AppError("STORAGE_ERROR", "A download link could not be created.", 502, True) from None
    return DownloadLink(url=url, expires_in=settings.signed_url_seconds, filename=f"{stem}.{EXTENSIONS[a.format]}")


@router.get("/storage/local/{token}", include_in_schema=False)
def local_file(token: str, settings: Settings = Depends(get_settings)):
    """Local-development signed downloads (STORAGE_BACKEND=local). Disabled with Supabase storage."""
    from app.storage.local import LocalStorage

    storage = get_storage()
    if not isinstance(storage, LocalStorage):
        raise AppError("NOT_FOUND", "Not found.", 404)
    target = storage.verify_token(token)
    if target is None:
        raise AppError("NOT_FOUND", "Link expired or invalid.", 404)
    try:
        data, _ = storage.read_bytes(*target)
    except StorageError:
        raise AppError("NOT_FOUND", "Not found.", 404) from None
    return Response(data, media_type="application/octet-stream", headers={
        "Content-Disposition": "attachment", "X-Content-Type-Options": "nosniff"})
