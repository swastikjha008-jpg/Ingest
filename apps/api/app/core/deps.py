"""Authentication dependencies. Every protected route resolves the user from a verified credential."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import Depends, Request
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import AppError
from app.core.ratelimit import user_limiter
from app.core.security import (
    Principal, constant_time_equal, hash_api_key, parse_api_key, unauthenticated, verify_access_token,
)
from app.models import ApiKey, Profile

LAST_USED_GRANULARITY = timedelta(seconds=60)


def _bearer(request: Request) -> str:
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise unauthenticated("Missing bearer token.")
    return token.strip()


def _ensure_profile(db: Session, user_id) -> None:
    db.execute(pg_insert(Profile).values(id=user_id).on_conflict_do_nothing(index_elements=["id"]))
    db.commit()


def _api_key_principal(db: Session, token: str) -> Principal:
    prefix = parse_api_key(token)
    if prefix is None:
        raise unauthenticated()
    row = db.execute(select(ApiKey).where(ApiKey.key_prefix == prefix)).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if (
        row is None
        or row.revoked_at is not None
        or (row.expires_at is not None and row.expires_at <= now)
        or not constant_time_equal(row.key_hash, hash_api_key(token))
    ):
        raise unauthenticated()
    if row.last_used_at is None or now - row.last_used_at > LAST_USED_GRANULARITY:
        db.execute(update(ApiKey).where(ApiKey.id == row.id).values(last_used_at=now))
        db.commit()
    return Principal(user_id=row.owner_id, kind="api_key", scopes=frozenset(row.scopes), api_key_id=row.id)


def get_principal(request: Request, db: Session = Depends(get_db)) -> Principal:
    token = _bearer(request)
    if token.startswith("ing_"):
        principal = _api_key_principal(db, token)
    else:
        principal = Principal(user_id=verify_access_token(token), kind="user")
        _ensure_profile(db, principal.user_id)
    user_limiter.check(str(principal.user_id))
    request.state.user_id = str(principal.user_id)
    return principal


def require_scope(scope: str):
    def dep(principal: Principal = Depends(get_principal)) -> Principal:
        if not principal.has(scope):
            raise AppError("INSUFFICIENT_SCOPE", f"This credential lacks the '{scope}' scope.", 403)
        return principal

    return dep


def require_user(principal: Principal = Depends(get_principal)) -> Principal:
    """Account-management operations need a signed-in user session, not an API key."""
    if not principal.is_user:
        raise AppError("SESSION_REQUIRED", "This operation requires a signed-in user session.", 403)
    return principal
