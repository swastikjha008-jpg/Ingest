"""Supabase Storage over its REST API, using the server key (never sent to browsers)."""
from __future__ import annotations

import urllib.parse
from pathlib import Path

import httpx

from app.storage.base import StorageError


class SupabaseStorage:
    def __init__(self, url: str, server_key: str, timeout: float = 60.0):
        self.base = url.rstrip("/") + "/storage/v1"
        self.headers = {"apikey": server_key}
        if not server_key.startswith("sb_secret_"):
            self.headers["Authorization"] = f"Bearer {server_key}"
        self.timeout = timeout

    def _obj(self, bucket: str, path: str) -> str:
        return f"{self.base}/object/{bucket}/{urllib.parse.quote(path, safe='/')}"

    def put_file(self, bucket: str, path: str, file: Path, content_type: str) -> None:
        try:
            with file.open("rb") as fh:
                r = httpx.post(
                    self._obj(bucket, path), content=fh,
                    headers={**self.headers, "Content-Type": content_type, "x-upsert": "true"},
                    timeout=self.timeout,
                )
            r.raise_for_status()
        except httpx.HTTPError as exc:
            raise StorageError(f"upload failed ({type(exc).__name__})") from None

    def download_to(self, bucket: str, path: str, dest: Path) -> None:
        try:
            with httpx.stream("GET", self._obj(bucket, path), headers=self.headers, timeout=self.timeout) as r:
                r.raise_for_status()
                with dest.open("wb") as fh:
                    for chunk in r.iter_bytes(1 << 20):
                        fh.write(chunk)
        except httpx.HTTPError as exc:
            raise StorageError(f"download failed ({type(exc).__name__})") from None

    def read_bytes(self, bucket: str, path: str, max_bytes: int | None = None) -> tuple[bytes, bool]:
        buf = bytearray()
        truncated = False
        try:
            with httpx.stream("GET", self._obj(bucket, path), headers=self.headers, timeout=self.timeout) as r:
                r.raise_for_status()
                for chunk in r.iter_bytes(1 << 16):
                    buf += chunk
                    if max_bytes is not None and len(buf) > max_bytes:
                        truncated = True
                        break
        except httpx.HTTPError as exc:
            raise StorageError(f"read failed ({type(exc).__name__})") from None
        if truncated and max_bytes is not None:
            return bytes(buf[:max_bytes]), True
        return bytes(buf), False

    def delete(self, bucket: str, paths: list[str]) -> None:
        if not paths:
            return
        try:
            r = httpx.request(
                "DELETE", f"{self.base}/object/{bucket}", json={"prefixes": paths},
                headers=self.headers, timeout=self.timeout,
            )
            r.raise_for_status()
        except httpx.HTTPError as exc:
            raise StorageError(f"delete failed ({type(exc).__name__})") from None

    def signed_url(self, bucket: str, path: str, expires_in: int) -> str:
        try:
            r = httpx.post(
                f"{self.base}/object/sign/{bucket}/{urllib.parse.quote(path, safe='/')}",
                json={"expiresIn": expires_in}, headers=self.headers, timeout=self.timeout,
            )
            r.raise_for_status()
            signed = r.json()["signedURL"]
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            raise StorageError(f"signing failed ({type(exc).__name__})") from None
        if signed.startswith(("http://", "https://", "/storage/v1/")):
            return urllib.parse.urljoin(self.base, signed)
        return urllib.parse.urljoin(self.base + "/", signed.lstrip("/"))

    def healthy(self) -> bool:
        try:
            return httpx.get(f"{self.base}/bucket", headers=self.headers, timeout=5.0).status_code == 200
        except httpx.HTTPError:
            return False
