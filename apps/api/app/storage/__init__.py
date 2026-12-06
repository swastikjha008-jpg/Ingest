from __future__ import annotations

from app.core.config import get_settings
from app.storage.base import ObjectStorage

_storage: ObjectStorage | None = None


def get_storage() -> ObjectStorage:
    global _storage
    if _storage is None:
        s = get_settings()
        if s.storage_backend == "local":
            from app.storage.local import LocalStorage

            _storage = LocalStorage(s.local_storage_dir, s.local_signing_secret or s.supabase_server_key, s.public_api_url)
        else:
            from app.storage.supabase import SupabaseStorage

            _storage = SupabaseStorage(s.supabase_url, s.supabase_server_key)
    return _storage


def set_storage(storage: ObjectStorage | None) -> None:
    """Test hook: inject a storage implementation (e.g. one that fails on demand)."""
    global _storage
    _storage = storage
