from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest

# Environment must be set before the app modules read settings.
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("STORAGE_BACKEND", "local")
os.environ.setdefault("SUPABASE_URL", "https://test-project.supabase.co")
os.environ.setdefault("SUPABASE_SERVER_KEY", "test-server-key")
os.environ.setdefault("DATABASE_URL", "postgresql://placeholder/placeholder")
os.environ.setdefault("LOCAL_STORAGE_DIR", tempfile.mkdtemp(prefix="ingest-test-storage-"))
os.environ["INGEST_CHILD_PRELOAD"] = "tests.preload"

from tests import preload  # noqa: E402,F401  (registers the stand-in tokenizer if needed)


@pytest.fixture(scope="session")
def pg_url():
    import pgserver

    d = tempfile.mkdtemp(prefix="ingest-pg-")
    server = pgserver.get_server(d)
    url = server.get_uri()
    yield url
    server.cleanup()


@pytest.fixture(scope="session")
def migrated_engine(pg_url):
    """Real schema, created by running the Alembic migration (so the migration is tested)."""
    from alembic import command
    from alembic.config import Config

    os.environ["DATABASE_URL"] = pg_url
    from app.core import config, db

    config.reset_settings_cache()
    db.dispose_engine()
    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    cfg.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    command.upgrade(cfg, "head")
    yield db.get_engine()
    db.dispose_engine()


@pytest.fixture()
def db_session(migrated_engine):
    from app.core.db import get_session_factory

    with get_session_factory()() as s:
        yield s
    # clean tables between tests (children first)
    with migrated_engine.begin() as c:
        c.exec_driver_sql(
            "TRUNCATE storage_cleanup_tasks, artifacts, conversion_results, conversion_jobs, "
            "documents, collections, api_keys, profiles CASCADE"
        )


@pytest.fixture()
def tmp(tmp_path) -> Path:
    return tmp_path


# ---------------------------------------------------------------- API-level fixtures
import time  # noqa: E402
import uuid  # noqa: E402

import jwt  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402

_KEY = ec.generate_private_key(ec.SECP256R1())
_KID = "test-kid-1"


def _jwk(key, kid):
    from jwt.algorithms import ECAlgorithm
    import json

    d = json.loads(ECAlgorithm.to_jwk(key.public_key()))
    d.update(kid=kid, alg="ES256", use="sig")
    return d


@pytest.fixture()
def make_token(monkeypatch):
    from app.core import security

    security.clear_jwks_cache()
    monkeypatch.setattr(security, "fetch_jwks", lambda: {"keys": [_jwk(_KEY, _KID)]})

    def make(user_id=None, *, key=_KEY, kid=_KID, alg="ES256", aud="authenticated", exp=3600, iss=None, sub=True):
        uid = user_id or uuid.uuid4()
        claims = {"aud": aud, "exp": int(time.time()) + exp, "iss": iss or "https://test-project.supabase.co/auth/v1"}
        if sub:
            claims["sub"] = str(uid)
        return jwt.encode(claims, key, algorithm=alg, headers={"kid": kid}), uid

    return make


@pytest.fixture()
def client(db_session, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app.core import config, ratelimit
    from app.main import create_app
    from app.storage import set_storage
    from app.storage.local import LocalStorage

    monkeypatch.setenv("LOCAL_STORAGE_DIR", str(tmp_path / "store"))
    config.reset_settings_cache()
    ratelimit.ip_limiter.reset(); ratelimit.user_limiter.reset()
    ratelimit.ip_limiter.limit = ratelimit.user_limiter.limit = 10_000
    set_storage(LocalStorage(tmp_path / "store", "secret", public_base="http://testserver"))
    app = create_app()
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c
    set_storage(None)
    config.reset_settings_cache()


@pytest.fixture()
def auth(make_token):
    def headers(user_id=None):
        tok, uid = make_token(user_id)
        return {"Authorization": f"Bearer {tok}"}, uid

    return headers
