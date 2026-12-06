"""Filesystem storage for local development and tests. Same contract as Supabase storage."""
from __future__ import annotations

import base64
import hashlib
import hmac
import shutil
import time
from pathlib import Path

from app.storage.base import StorageError


class LocalStorage:
    def __init__(self, root: str | Path, signing_secret: str, public_base: str = ""):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.secret = signing_secret.encode() or b"dev-only-secret"
        self.public_base = public_base.rstrip("/")

    def _resolve(self, bucket: str, path: str) -> Path:
        target = (self.root / bucket / path).resolve()
        if not target.is_relative_to((self.root / bucket).resolve()):
            raise StorageError("path escapes bucket")
        return target

    def put_file(self, bucket: str, path: str, file: Path, content_type: str) -> None:
        target = self._resolve(bucket, path)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(file, target)

    def download_to(self, bucket: str, path: str, dest: Path) -> None:
        src = self._resolve(bucket, path)
        if not src.is_file():
            raise StorageError("object not found")
        shutil.copyfile(src, dest)

    def read_bytes(self, bucket: str, path: str, max_bytes: int | None = None) -> tuple[bytes, bool]:
        src = self._resolve(bucket, path)
        if not src.is_file():
            raise StorageError("object not found")
        with src.open("rb") as fh:
            data = fh.read() if max_bytes is None else fh.read(max_bytes + 1)
        if max_bytes is not None and len(data) > max_bytes:
            return data[:max_bytes], True
        return data, False

    def delete(self, bucket: str, paths: list[str]) -> None:
        for p in paths:
            target = self._resolve(bucket, p)
            target.unlink(missing_ok=True)

    def exists(self, bucket: str, path: str) -> bool:
        return self._resolve(bucket, path).is_file()

    # Signed URLs: /api/v1/storage/local/<token>, served by the API for local development only.
    def signed_url(self, bucket: str, path: str, expires_in: int) -> str:
        exp = int(time.time()) + expires_in
        body = base64.urlsafe_b64encode(f"{bucket}|{path}|{exp}".encode()).decode()
        sig = hmac.new(self.secret, body.encode(), hashlib.sha256).hexdigest()
        return f"{self.public_base}/api/v1/storage/local/{body}.{sig}"

    def verify_token(self, token: str) -> tuple[str, str] | None:
        body, _, sig = token.partition(".")
        good = hmac.new(self.secret, body.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, good):
            return None
        try:
            bucket, path, exp = base64.urlsafe_b64decode(body.encode()).decode().split("|")
            return (bucket, path) if int(exp) >= time.time() else None
        except ValueError:
            return None

    def healthy(self) -> bool:
        return self.root.is_dir()
