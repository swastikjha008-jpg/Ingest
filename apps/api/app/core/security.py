"""Token verification and API key primitives. Nothing here logs credentials."""
from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time
import uuid
from dataclasses import dataclass, field

import httpx
import jwt
from jwt import PyJWK

from app.core.config import get_settings
from app.core.errors import AppError

ASYMMETRIC_ALGS = {"ES256", "RS256", "EdDSA"}
ALL_SCOPES = frozenset({"read", "upload", "convert"})
API_KEY_PREFIX = "ing"
JWKS_TTL_SECONDS = 600


@dataclass(frozen=True)
class Principal:
    user_id: uuid.UUID
    kind: str  # "user" (Supabase session) or "api_key"
    scopes: frozenset[str] = field(default_factory=lambda: ALL_SCOPES)
    api_key_id: uuid.UUID | None = None

    def has(self, scope: str) -> bool:
        return scope in self.scopes

    @property
    def is_user(self) -> bool:
        return self.kind == "user"


def unauthenticated(msg: str = "Invalid or expired credentials.") -> AppError:
    return AppError("UNAUTHENTICATED", msg, 401)


# ---------------------------------------------------------------- JWKS handling

_jwks_lock = threading.Lock()
_jwks_cache: dict = {"fetched": 0.0, "keys": {}}


def fetch_jwks() -> dict:
    """Fetch the project's public signing keys. Monkeypatched in tests."""
    url = get_settings().supabase_url.rstrip("/") + "/auth/v1/.well-known/jwks.json"
    resp = httpx.get(url, timeout=5.0)
    resp.raise_for_status()
    return resp.json()


def _load_jwks(force: bool = False) -> dict:
    with _jwks_lock:
        fresh = time.monotonic() - _jwks_cache["fetched"] < JWKS_TTL_SECONDS
        if force or not fresh or not _jwks_cache["keys"]:
            data = fetch_jwks()
            _jwks_cache["keys"] = {k["kid"]: k for k in data.get("keys", []) if "kid" in k}
            _jwks_cache["fetched"] = time.monotonic()
        return _jwks_cache["keys"]


def clear_jwks_cache() -> None:
    with _jwks_lock:
        _jwks_cache.update(fetched=0.0, keys={})


def _signing_key(kid: str | None):
    if not kid:
        raise unauthenticated()
    keys = _load_jwks()
    if kid not in keys:
        # Key rotation: refresh once, but never more often than a short cool-down allows.
        if time.monotonic() - _jwks_cache["fetched"] > 30:
            keys = _load_jwks(force=True)
    if kid not in keys:
        raise unauthenticated()
    return PyJWK.from_dict(keys[kid]).key


def verify_access_token(token: str) -> uuid.UUID:
    """Cryptographically verify a Supabase access token and return the user id.

    Validates signature, algorithm, issuer, audience, expiry and subject. Fails closed.
    """
    s = get_settings()
    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError:
        raise unauthenticated() from None
    alg = header.get("alg")
    issuer = s.supabase_url.rstrip("/") + "/auth/v1" if s.supabase_url else None
    try:
        if alg in ASYMMETRIC_ALGS:
            key = _signing_key(header.get("kid"))
        elif alg == "HS256" and s.supabase_jwt_secret:
            key = s.supabase_jwt_secret  # legacy projects only
        else:
            raise unauthenticated()  # includes alg=none and unexpected algorithms
        claims = jwt.decode(
            token, key, algorithms=[alg], audience=s.supabase_jwt_audience, issuer=issuer,
            options={"require": ["exp", "sub", "aud"], "verify_iss": issuer is not None}, leeway=10,
        )
        return uuid.UUID(str(claims["sub"]))
    except AppError:
        raise
    except (jwt.PyJWTError, ValueError, KeyError, httpx.HTTPError):
        raise unauthenticated() from None


# ---------------------------------------------------------------- API keys

def hash_api_key(key: str) -> str:
    # Keys are 256-bit random values, so a fast unsalted hash is appropriate (no dictionary to attack).
    return hashlib.sha256(key.encode()).hexdigest()


def generate_api_key() -> tuple[str, str, str]:
    """Returns (full_key, prefix, hash). The full key is shown to the user exactly once."""
    prefix = secrets.token_urlsafe(6).replace("_", "x").replace("-", "y")[:8]
    secret = secrets.token_urlsafe(32)
    full = f"{API_KEY_PREFIX}_{prefix}_{secret}"
    return full, prefix, hash_api_key(full)


def parse_api_key(token: str) -> str | None:
    parts = token.split("_", 2)
    if len(parts) != 3 or parts[0] != API_KEY_PREFIX or not parts[1] or not parts[2]:
        return None
    return parts[1]


def constant_time_equal(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())
