"""Artifact exporters and validators. All text artifacts are UTF-8."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from app.pipelines.canonical import Block, CanonicalDocument
from app.pipelines.chunk import Chunk, code_text
from app.pipelines.tokenize import Tokenizer, count_tokens

EXTENSIONS = {"markdown": "md", "json": "json", "jsonl": "jsonl", "txt": "txt"}
CONTENT_TYPES = {
    "markdown": "text/markdown; charset=utf-8", "json": "application/json",
    "jsonl": "application/x-ndjson", "txt": "text/plain; charset=utf-8",
}
_RAW_HTML = re.compile(r"<(?=[A-Za-z/!?])")


def _escape_html(text: str) -> str:
    """Stop extracted text from being interpreted as raw HTML by a Markdown renderer."""
    return _RAW_HTML.sub(r"\\<", text)


def to_markdown(doc: CanonicalDocument) -> str:
    parts: list[str] = []
    for b in doc.blocks:
        if b.type == "heading":
            parts.append(f"{'#' * min(max(b.heading_level or 1, 1), 6)} {_escape_html(b.text)}")
        elif b.type == "code":
            parts.append(code_text(b))
        elif b.type == "image_reference":
            parts.append(f"*[Image: {_escape_html(b.text)}]*" if b.text else "*[Image]*")
        else:
            parts.append(_escape_html(b.text))
    return "\n\n".join(parts).strip() + "\n"


def to_plain_text(doc: CanonicalDocument) -> str:
    parts: list[str] = []
    for b in doc.blocks:
        if b.type == "table" and b.structured_data:
            rows = [b.structured_data.get("header", [])] + b.structured_data.get("rows", [])
            parts.append("\n".join("\t".join(r) for r in rows))
        elif b.type == "list" and b.structured_data:
            ordered = b.structured_data.get("ordered")
            parts.append("\n".join(f"{n}. {t}" if ordered else f"- {t}"
                                   for n, t in enumerate(b.structured_data.get("items", []), 1)))
        elif b.type == "image_reference":
            parts.append(f"[Image: {b.text}]" if b.text else "[Image]")
        else:
            parts.append(b.text)
    return "\n\n".join(parts).strip() + "\n"


def to_json(doc: CanonicalDocument) -> str:
    return doc.model_dump_json(indent=2) + "\n"


def to_jsonl(chunks: list[Chunk]) -> str:
    return "".join(json.dumps(c.to_dict(), ensure_ascii=False) + "\n" for c in chunks)


@dataclass
class ArtifactFile:
    format: str
    path: Path
    size: int
    sha256: str


def write_artifact(dir_: Path, fmt: str, content: str) -> ArtifactFile:
    data = content.encode("utf-8")
    path = dir_ / f"output.{EXTENSIONS[fmt]}"
    path.write_bytes(data)
    return ArtifactFile(fmt, path, len(data), hashlib.sha256(data).hexdigest())


def validate_artifact(af: ArtifactFile, tok: Tokenizer, chunk_size: int) -> None:
    """Re-read the file from disk and check it independently of the generator."""
    raw = af.path.read_bytes()
    text = raw.decode("utf-8")  # raises on invalid UTF-8
    if hashlib.sha256(raw).hexdigest() != af.sha256 or len(raw) != af.size:
        raise ValueError(f"{af.format} artifact checksum mismatch")
    if af.format == "json":
        CanonicalDocument.model_validate_json(text)
    elif af.format == "jsonl":
        for line in text.splitlines():
            row = json.loads(line)
            if count_tokens(tok, row["content"]) > chunk_size or row["token_count"] != count_tokens(tok, row["content"]):
                raise ValueError("chunk violates token limit or has wrong token_count")
    elif not text.strip():
        raise ValueError(f"{af.format} artifact is empty")
