"""Parser contract shared by Lite (MarkItDown/pypdf) and Full (Docling)."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from app.pipelines.canonical import Block
from app.pipelines.options import ConversionOptions


class ParseError(Exception):
    """A parse failure. `retryable` is True only for transient conditions."""

    def __init__(self, code: str, message: str, retryable: bool = False):
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable


@dataclass
class ParseOutput:
    blocks: list[Block]
    parser: str
    parser_version: str
    page_count: int | None = None
    language: str | None = None
    metadata: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    ocr_used: bool = False


class Parser(Protocol):
    name: str

    def parse(self, path: Path, fmt: str, options: ConversionOptions, max_pages: int) -> ParseOutput: ...
