from __future__ import annotations

from fastapi import APIRouter, Depends, Header, Request, Response
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.errors import error_body
from app.core.deps import get_principal
from app.core.security import Principal
from app.models import ConversionJob
from app.services.capabilities import capabilities
from app.storage import get_storage

router = APIRouter(tags=["system"])


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/ready")
def ready(response: Response, db: Session = Depends(get_db)):
    checks = {}
    try:
        db.execute(text("SELECT 1"))
        checks["database"] = True
    except Exception:
        checks["database"] = False
    try:
        checks["storage"] = bool(get_storage().healthy())
    except Exception:
        checks["storage"] = False
    ok = all(checks.values())
    if not ok:
        response.status_code = 503
    return {"status": "ready" if ok else "unavailable", "checks": checks}


@router.get("/capabilities")
def get_capabilities(s: Settings = Depends(get_settings)):
    return capabilities(s)


@router.get("/metrics", include_in_schema=False)
def metrics(authorization: str | None = Header(default=None), db: Session = Depends(get_db), s: Settings = Depends(get_settings)):
    """Operational counters (Prometheus text format). Disabled unless METRICS_TOKEN is set."""
    if not s.metrics_token or authorization != f"Bearer {s.metrics_token}":
        return Response(status_code=404)
    rows = dict(db.execute(select(ConversionJob.status, func.count()).group_by(ConversionJob.status)).all())
    lines = [f'ingest_jobs{{status="{k}"}} {rows.get(k, 0)}' for k in ("queued", "processing", "completed", "failed", "cancelled")]
    parsers = db.execute(text("SELECT parser, count(*) FROM conversion_results GROUP BY parser")).all()
    lines += [f'ingest_conversions_by_parser{{parser="{p}"}} {n}' for p, n in parsers]
    lines.append(f"ingest_storage_bytes {db.execute(text('SELECT coalesce(sum(file_size),0) FROM artifacts')).scalar_one() + db.execute(text('SELECT coalesce(sum(file_size),0) FROM documents')).scalar_one()}")
    lines.append(f"ingest_avg_conversion_ms {int(db.execute(text('SELECT coalesce(avg(processing_duration_ms),0) FROM conversion_results')).scalar_one())}")
    return Response("\n".join(lines) + "\n", media_type="text/plain")
