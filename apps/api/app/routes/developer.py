from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.deps import require_scope, require_user
from app.core.errors import AppError
from app.core.security import Principal, generate_api_key
from app.models import ApiKey, Collection, ConversionJob, ConversionResult, Document
from app.repositories.queries import get_owned, storage_used_bytes
from app.schemas import ApiKeyCreate, ApiKeyCreated, ApiKeyOut, UsageOut

router = APIRouter(tags=["developer"])
MAX_KEYS_PER_USER = 20


@router.post("/api-keys", response_model=ApiKeyCreated, status_code=201)
def create_key(body: ApiKeyCreate, p: Principal = Depends(require_user), db: Session = Depends(get_db)):
    """The full key is returned once, here. Only its SHA-256 hash and a short prefix are stored."""
    live = db.execute(select(func.count()).select_from(ApiKey).where(ApiKey.owner_id == p.user_id, ApiKey.revoked_at.is_(None))).scalar_one()
    if live >= MAX_KEYS_PER_USER:
        raise AppError("API_KEY_LIMIT", f"You can have at most {MAX_KEYS_PER_USER} active API keys.", 409)
    full, prefix, digest = generate_api_key()
    expires = datetime.now(timezone.utc) + timedelta(days=body.expires_in_days) if body.expires_in_days else None
    row = ApiKey(owner_id=p.user_id, name=body.name.strip(), key_prefix=prefix, key_hash=digest,
                 scopes=sorted(set(body.scopes)), expires_at=expires)
    db.add(row)
    db.commit()
    return ApiKeyCreated(**ApiKeyOut.model_validate(row).model_dump(), key=full)


@router.get("/api-keys", response_model=list[ApiKeyOut])
def list_keys(p: Principal = Depends(require_user), db: Session = Depends(get_db)):
    return db.execute(select(ApiKey).where(ApiKey.owner_id == p.user_id).order_by(ApiKey.created_at.desc())).scalars().all()


@router.delete("/api-keys/{key_id}", status_code=204)
def revoke_key(key_id: uuid.UUID, p: Principal = Depends(require_user), db: Session = Depends(get_db)):
    k = get_owned(db, ApiKey, key_id, p.user_id, lock=True)
    if k.revoked_at is None:
        k.revoked_at = datetime.now(timezone.utc)  # effective immediately: every request re-reads the key row
        db.commit()
    return Response(status_code=204)


@router.get("/usage", response_model=UsageOut)
def usage(p: Principal = Depends(require_scope("read")), db: Session = Depends(get_db), s: Settings = Depends(get_settings)):
    def count(model, *where):
        return db.execute(select(func.count()).select_from(model).where(*where)).scalar_one()

    by_status = dict(db.execute(select(ConversionJob.status, func.count()).where(ConversionJob.owner_id == p.user_id)
                                .group_by(ConversionJob.status)).all())
    sums = db.execute(select(func.coalesce(func.sum(ConversionResult.token_count), 0),
                             func.coalesce(func.sum(ConversionResult.chunk_count), 0))
                      .where(ConversionResult.owner_id == p.user_id)).one()
    return UsageOut(
        documents=count(Document, Document.owner_id == p.user_id), collections=count(Collection, Collection.owner_id == p.user_id),
        storage_used_bytes=storage_used_bytes(db, p.user_id), storage_quota_bytes=s.user_storage_quota_mb * 1024 * 1024,
        conversions_completed=by_status.get("completed", 0), conversions_failed=by_status.get("failed", 0),
        conversions_active=by_status.get("queued", 0) + by_status.get("processing", 0),
        tokens_processed=int(sums[0]), chunks_generated=int(sums[1]),
        limits={"max_upload_size_mb": s.max_upload_size_mb, "max_pdf_pages": s.max_pdf_pages,
                "max_concurrent_jobs": s.max_concurrent_jobs_per_user},
    )
