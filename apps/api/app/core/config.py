"""Application settings, validated at startup."""
from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    app_env: Literal["development", "test", "production"] = "development"

    # Supabase (server side only; the server key must never reach the frontend)
    supabase_url: str = ""
    supabase_server_key: str = ""
    supabase_jwt_audience: str = "authenticated"
    # Only for legacy projects that still sign with a shared HS256 secret.
    supabase_jwt_secret: str = ""

    database_url: str = ""
    cors_origins: str = "http://localhost:3000"

    processing_mode: Literal["lite", "full"] = "lite"
    max_upload_size_mb: int = 10
    max_pdf_pages: int = 50
    max_processing_seconds: int = 300
    worker_concurrency: int = 1
    user_storage_quota_mb: int = 200

    # Not in the original variable list, but needed to run without Supabase Storage.
    storage_backend: Literal["supabase", "local"] = "supabase"
    local_storage_dir: str = "./.data/storage"
    local_signing_secret: str = ""
    public_api_url: str = "http://localhost:8000"  # used to build absolute local signed-download URLs
    originals_bucket: str = "original-documents"
    converted_bucket: str = "converted-documents"

    max_concurrent_jobs_per_user: int = 1
    max_job_attempts: int = 3
    retry_base_seconds: int = 10
    lease_seconds: int = 60
    heartbeat_seconds: int = 10
    worker_poll_seconds: float = 2.0
    worker_memory_limit_mb: int = 0  # 0 = no RLIMIT_AS

    max_zip_uncompressed_mb: int = 100
    max_zip_ratio: int = 100
    max_zip_entries: int = 5000

    max_chunk_size: int = 8192
    min_chunk_size: int = 32
    preview_max_bytes: int = 512 * 1024
    signed_url_seconds: int = 120

    rate_limit_per_minute: int = 120
    metrics_token: str = ""

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def sqlalchemy_url(self) -> str:
        url = self.database_url
        if url.startswith("postgres://"):
            url = "postgresql://" + url[len("postgres://"):]
        if url.startswith("postgresql://"):
            url = "postgresql+psycopg://" + url[len("postgresql://"):]
        return url

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @model_validator(mode="after")
    def _validate(self) -> "Settings":
        problems: list[str] = []
        if not self.database_url:
            problems.append("DATABASE_URL is required")
        if self.storage_backend == "supabase" or self.app_env == "production":
            if not self.supabase_url:
                problems.append("SUPABASE_URL is required")
            if not self.supabase_server_key:
                problems.append("SUPABASE_SERVER_KEY is required")
        if self.app_env != "test" and not (self.supabase_url or self.supabase_jwt_secret):
            problems.append("SUPABASE_URL is required to verify access tokens")
        if self.app_env == "production" and "*" in self.cors_origin_list:
            problems.append("CORS_ORIGINS must list explicit origins in production")
        if self.storage_backend == "local" and self.app_env != "test" and len(self.local_signing_secret) < 32:
            problems.append("LOCAL_SIGNING_SECRET must contain at least 32 characters for local storage")
        if self.max_upload_size_mb < 1 or self.max_pdf_pages < 1 or self.worker_concurrency < 1:
            problems.append("size, page and concurrency limits must be positive")
        if problems:
            raise ValueError("Invalid configuration: " + "; ".join(problems))
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]


def reset_settings_cache() -> None:
    get_settings.cache_clear()
