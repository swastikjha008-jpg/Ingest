from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator

T = TypeVar("T")
FORMAT_BY_MIME = {
    "application/pdf": "pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": "pptx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
    "text/html": "html",
    "text/plain": "txt",
}


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int


class JobBrief(ORM):
    id: uuid.UUID
    status: str
    current_stage: str
    progress: int
    error_code: str | None = None
    created_at: datetime


class ResultBrief(BaseModel):
    id: uuid.UUID
    job_id: uuid.UUID
    parser: str
    parser_version: str
    tokenizer: str
    token_count: int
    chunk_count: int


class DocumentOut(BaseModel):
    id: uuid.UUID
    original_filename: str
    mime_type: str
    format: str
    file_size: int
    sha256: str
    page_count: int | None
    status: str
    collection_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
    latest_job: JobBrief | None = None
    latest_result: ResultBrief | None = None


class DocumentPatch(BaseModel):
    original_filename: str = Field(min_length=1, max_length=255)


class MoveRequest(BaseModel):
    collection_id: uuid.UUID | None = None


class JobOut(ORM):
    id: uuid.UUID
    document_id: uuid.UUID
    status: str
    current_stage: str
    progress: int
    options: dict
    attempt_count: int
    max_attempts: int
    cancel_requested: bool
    error_code: str | None
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    retryable: bool = False


class ArtifactOut(ORM):
    id: uuid.UUID
    format: str
    file_size: int
    sha256: str
    created_at: datetime


class ResultOut(BaseModel):
    id: uuid.UUID
    job_id: uuid.UUID
    document_id: uuid.UUID
    parser: str
    parser_version: str
    schema_version: str
    tokenizer: str
    token_count: int
    chunk_count: int
    processing_duration_ms: int
    warnings: list[str]
    created_at: datetime
    artifacts: list[ArtifactOut]


class ArtifactPreview(BaseModel):
    artifact_id: uuid.UUID
    format: str
    size: int
    truncated: bool
    content: str


class DownloadLink(BaseModel):
    url: str
    expires_in: int
    filename: str


_ART = re.compile(r"^[a-z0-9_-]{1,64}$")


class CollectionIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    art_preset: str | None = None

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("name must not be blank")
        return v

    @field_validator("art_preset")
    @classmethod
    def _preset(cls, v: str | None) -> str | None:
        if v is not None and not _ART.match(v):
            raise ValueError("art_preset must be 1-64 chars of a-z, 0-9, '_' or '-'")
        return v


class CollectionPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    art_preset: str | None = None

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str | None) -> str | None:
        if v is not None and not v.strip():
            raise ValueError("name must not be blank")
        return v.strip() if v else v

    @field_validator("art_preset")
    @classmethod
    def _preset(cls, v: str | None) -> str | None:
        if v is not None and not _ART.match(v):
            raise ValueError("art_preset must be 1-64 chars of a-z, 0-9, '_' or '-'")
        return v


class CollectionOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    art_preset: str | None
    document_count: int
    created_at: datetime
    updated_at: datetime


class CollectionDetail(CollectionOut):
    documents: list[DocumentOut]


class ApiKeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    scopes: list[Literal["read", "upload", "convert"]] = Field(min_length=1)
    expires_in_days: int | None = Field(default=None, ge=1, le=3650)


class ApiKeyOut(ORM):
    id: uuid.UUID
    name: str
    key_prefix: str
    scopes: list[str]
    last_used_at: datetime | None
    expires_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime


class ApiKeyCreated(ApiKeyOut):
    key: str  # the only time the full key is ever returned


class UsageOut(BaseModel):
    documents: int
    collections: int
    storage_used_bytes: int
    storage_quota_bytes: int
    conversions_completed: int
    conversions_failed: int
    conversions_active: int
    tokens_processed: int
    chunks_generated: int
    limits: dict
