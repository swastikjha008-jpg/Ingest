"""Object storage abstraction. Buckets are private; access is via short-lived signed URLs."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Protocol

_SAFE_SEGMENT = re.compile(r"^[A-Za-z0-9._-]+$")


class StorageError(Exception):
    """Raised when the storage backend fails. Messages never contain object content."""


def safe_path(*segments: str) -> str:
    """Join path segments, refusing anything that could traverse or escape the prefix."""
    for seg in segments:
        if not seg or seg in {".", ".."} or not _SAFE_SEGMENT.match(seg):
            raise StorageError("unsafe storage path segment")
    return "/".join(segments)


def source_path(owner_id, document_id, extension: str) -> str:
    return safe_path(str(owner_id), str(document_id), f"source.{extension}")


def artifact_path(owner_id, document_id, job_id, attempt_id, filename: str) -> str:
    return safe_path(str(owner_id), str(document_id), str(job_id), str(attempt_id), filename)


class ObjectStorage(Protocol):
    def put_file(self, bucket: str, path: str, file: Path, content_type: str) -> None: ...
    def download_to(self, bucket: str, path: str, dest: Path) -> None: ...
    def read_bytes(self, bucket: str, path: str, max_bytes: int | None = None) -> tuple[bytes, bool]: ...
    def delete(self, bucket: str, paths: list[str]) -> None: ...
    def signed_url(self, bucket: str, path: str, expires_in: int) -> str: ...
    def healthy(self) -> bool: ...
