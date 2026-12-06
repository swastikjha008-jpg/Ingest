from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import require_scope
from app.core.security import Principal
from app.models import Collection, Document
from app.repositories.queries import collection_counts, get_owned
from app.routes.documents import docs_out
from app.schemas import CollectionDetail, CollectionIn, CollectionOut, CollectionPatch

router = APIRouter(tags=["collections"])


def _out(c: Collection, count: int) -> dict:
    return dict(id=c.id, name=c.name, description=c.description, art_preset=c.art_preset,
                document_count=count, created_at=c.created_at, updated_at=c.updated_at)


@router.post("/collections", response_model=CollectionOut, status_code=201)
def create(body: CollectionIn, p: Principal = Depends(require_scope("upload")), db: Session = Depends(get_db)):
    c = Collection(owner_id=p.user_id, name=body.name, description=body.description, art_preset=body.art_preset)
    db.add(c)
    db.commit()
    return _out(c, 0)


@router.get("/collections", response_model=list[CollectionOut])
def list_collections(p: Principal = Depends(require_scope("read")), db: Session = Depends(get_db)):
    rows = db.execute(select(Collection).where(Collection.owner_id == p.user_id).order_by(Collection.created_at, Collection.id)).scalars().all()
    counts = collection_counts(db, p.user_id)
    return [_out(c, counts.get(c.id, 0)) for c in rows]


@router.get("/collections/{collection_id}", response_model=CollectionDetail)
def open_collection(collection_id: uuid.UUID, p: Principal = Depends(require_scope("read")), db: Session = Depends(get_db)):
    c = get_owned(db, Collection, collection_id, p.user_id)
    docs = db.execute(select(Document).where(Document.collection_id == c.id, Document.owner_id == p.user_id)
                      .order_by(Document.created_at.desc(), Document.id)).scalars().all()
    return {**_out(c, len(docs)), "documents": docs_out(db, list(docs))}


@router.patch("/collections/{collection_id}", response_model=CollectionOut)
def update_collection(collection_id: uuid.UUID, body: CollectionPatch, p: Principal = Depends(require_scope("upload")),
                      db: Session = Depends(get_db)):
    c = get_owned(db, Collection, collection_id, p.user_id, lock=True)
    for field in body.model_fields_set:
        setattr(c, field, getattr(body, field))
    db.commit()
    return _out(c, collection_counts(db, p.user_id).get(c.id, 0))


@router.delete("/collections/{collection_id}", status_code=204)
def delete_collection(collection_id: uuid.UUID, p: Principal = Depends(require_scope("upload")), db: Session = Depends(get_db)):
    """Documents are kept and return to 'My Documents' (collection_id becomes NULL)."""
    c = get_owned(db, Collection, collection_id, p.user_id, lock=True)
    db.execute(update(Document).where(Document.collection_id == c.id, Document.owner_id == p.user_id).values(collection_id=None))
    db.delete(c)
    db.commit()
    return Response(status_code=204)
