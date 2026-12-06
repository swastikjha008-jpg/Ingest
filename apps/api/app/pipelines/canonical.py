"""Canonical document schema (v1.0). Every parser maps into this; every JSON artifact validates against it."""
from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field

SCHEMA_VERSION = "1.0"
BlockType = Literal["heading", "paragraph", "list", "table", "code", "image_reference"]


class Block(BaseModel):
    id: str
    type: BlockType
    text: str
    heading_level: int | None = None
    page_numbers: list[int] = Field(default_factory=list)
    section_path: list[str] = Field(default_factory=list)
    position: int
    structured_data: dict | None = None


class CanonicalDocument(BaseModel):
    schema_version: str = SCHEMA_VERSION
    id: uuid.UUID
    source_filename: str
    mime_type: str
    parser: str
    parser_version: str
    page_count: int | None = None
    language: str | None = None
    metadata: dict = Field(default_factory=dict)
    blocks: list[Block]
    warnings: list[str] = Field(default_factory=list)


def block_id(position: int) -> str:
    return f"block_{position:05d}"
