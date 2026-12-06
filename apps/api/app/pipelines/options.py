"""Conversion options, validated against configured limits and actual capabilities."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

OutputFormat = Literal["markdown", "json", "jsonl", "txt"]
ALL_FORMATS: tuple[str, ...] = ("markdown", "json", "jsonl", "txt")
ChunkStrategy = Literal["structural", "fixed_token", "hybrid"]


class ConversionOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    engine: Literal["auto", "lite", "full"] = "auto"
    # auto: OCR only when the PDF has no extractable text. force: always OCR. off: never.
    ocr: Literal["auto", "off", "force"] = "auto"
    ocr_languages: list[str] = Field(default_factory=lambda: ["en"], max_length=5)
    allow_fallback: bool = False  # allow Full -> Lite when Docling is unavailable (never for scanned PDFs)
    formats: list[OutputFormat] = Field(default_factory=lambda: list(ALL_FORMATS))
    tokenizer: str = "cl100k_base"
    chunk_strategy: ChunkStrategy = "hybrid"
    chunk_size: int = 512
    chunk_overlap: int = 64

    @model_validator(mode="after")
    def _check(self) -> "ConversionOptions":
        if not self.formats:
            raise ValueError("formats must not be empty")
        self.formats = [f for f in ALL_FORMATS if f in set(self.formats)]  # dedupe, stable order
        if self.chunk_overlap < 0:
            raise ValueError("chunk_overlap must be non-negative")
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("chunk_overlap must be smaller than chunk_size")
        return self
