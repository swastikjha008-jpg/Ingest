"""End-to-end conversion of one source file into artifacts.

Runs inside an isolated child process (see app/workers/child.py). It deliberately does not import
application settings, database or storage code: the child never sees credentials.
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from pypdf import PdfReader

from app.pipelines.canonical import SCHEMA_VERSION, CanonicalDocument
from app.pipelines.chunk import ChunkingError, chunk_document
from app.pipelines.export import ArtifactFile, to_json, to_jsonl, to_markdown, to_plain_text, validate_artifact, write_artifact
from app.pipelines.normalize import normalize_blocks
from app.pipelines.options import ConversionOptions
from app.pipelines.tokenize import TokenizerError, count_tokens, get_tokenizer
from app.processors.base import ParseError, ParseOutput
from app.processors.full import DoclingParser, docling_available
from app.processors.lite import LiteParser

# Stage -> progress. Progress only moves at real stage boundaries; no invented percentages.
STAGE_PROGRESS = {"inspecting": 10, "parsing": 30, "normalizing": 60, "tokenizing": 70, "chunking": 80, "exporting": 90}


class Cancelled(Exception):
    pass


class ConversionFailure(Exception):
    def __init__(self, code: str, message: str, retryable: bool = False):
        super().__init__(message)
        self.code, self.message, self.retryable = code, message, retryable


@dataclass
class Limits:
    processing_mode: str = "lite"
    max_pdf_pages: int = 50


@dataclass
class Outcome:
    artifacts: list[ArtifactFile]
    parser: str
    parser_version: str
    tokenizer: str
    token_count: int
    chunk_count: int
    page_count: int | None
    duration_ms: int
    warnings: list[str] = field(default_factory=list)
    engine: str = "lite"
    ocr_used: bool = False


def full_available(limits: Limits) -> bool:
    return limits.processing_mode == "full" and docling_available()


def pdf_text_coverage(path: Path, sample: int = 20) -> tuple[int, int]:
    """(pages with extractable text, pages sampled)."""
    try:
        reader = PdfReader(str(path), strict=False)
        pages = list(reader.pages)[:sample]
        return sum(1 for p in pages if (p.extract_text() or "").strip()), len(pages)
    except Exception:
        return 0, 0


def select_engine(fmt: str, options: ConversionOptions, limits: Limits) -> str:
    if options.engine == "lite":
        engine = "lite"
    elif options.engine == "full":
        if not full_available(limits):
            raise ConversionFailure("FULL_MODE_UNAVAILABLE", "Full processing mode is not available on this worker.")
        engine = "full"
    else:
        engine = "full" if full_available(limits) and fmt != "txt" else "lite"
    if engine == "lite" and options.ocr == "force":
        raise ConversionFailure("UNSUPPORTED_OPTION", "OCR is not available in Lite mode.")
    return engine


def run_conversion(
    *, source: Path, out_dir: Path, document_id: uuid.UUID, filename: str, mime_type: str, fmt: str,
    options: ConversionOptions, limits: Limits,
    on_stage: Callable[[str, int], None] = lambda s, p: None,
    should_cancel: Callable[[], bool] = lambda: False,
) -> Outcome:
    started = time.monotonic()

    def stage(name: str) -> None:
        if should_cancel():
            raise Cancelled()
        on_stage(name, STAGE_PROGRESS[name])

    try:
        tok = get_tokenizer(options.tokenizer)
    except TokenizerError as exc:
        raise ConversionFailure("TOKENIZER_UNAVAILABLE", str(exc), retryable=False) from None

    # 1. inspect ----------------------------------------------------------------
    stage("inspecting")
    warnings: list[str] = []
    engine = select_engine(fmt, options, limits)
    effective = options
    text_pages = None
    if fmt == "pdf":
        text_pages = pdf_text_coverage(source)
        if engine == "full" and options.ocr == "auto" and text_pages[1] and text_pages[0] == text_pages[1]:
            effective = options.model_copy(update={"ocr": "off"})  # every sampled page has a text layer: skip OCR cost

    # 2-3. parse (+OCR inside Docling) --------------------------------------------
    stage("parsing")
    parsed: ParseOutput
    try:
        if engine == "full":
            try:
                parsed = DoclingParser().parse(source, fmt, effective, limits.max_pdf_pages)
            except ParseError as exc:
                scanned = text_pages is not None and text_pages[0] == 0
                if exc.code in {"FULL_MODE_UNAVAILABLE", "OCR_UNAVAILABLE"} and options.allow_fallback \
                        and not scanned and options.ocr != "force":
                    warnings.append(f"Full mode failed ({exc.code}); fell back to Lite mode as allowed by options.")
                    parsed = LiteParser().parse(source, fmt, effective, limits.max_pdf_pages)
                else:
                    raise
        else:
            parsed = LiteParser().parse(source, fmt, effective, limits.max_pdf_pages)
    except ParseError as exc:
        raise ConversionFailure(exc.code, exc.message, exc.retryable) from None
    warnings = parsed.warnings + warnings

    # 4. normalize ----------------------------------------------------------------
    stage("normalizing")
    blocks = normalize_blocks(parsed.blocks)
    if not blocks:
        raise ConversionFailure("EMPTY_DOCUMENT", "No text could be extracted from this document.")

    # 5. tokenize -----------------------------------------------------------------
    stage("tokenizing")
    per_section: dict[tuple[str, ...], int] = {}
    total = 0
    for b in blocks:
        n = count_tokens(tok, b.text)
        total += n
        per_section[tuple(b.section_path)] = per_section.get(tuple(b.section_path), 0) + n
    meta = {
        **parsed.metadata,
        "engine": engine,
        "ocr_used": parsed.ocr_used,
        "tokens": {
            "tokenizer": tok.name, "total": total,
            "note": f"Counts are specific to the '{tok.name}' tokenizer and are not universal across models.",
            "sections": [{"section_path": list(k), "tokens": v} for k, v in per_section.items()],
        },
    }
    if text_pages:
        meta["pdf_text_layer_pages"] = {"with_text": text_pages[0], "sampled": text_pages[1]}
    doc = CanonicalDocument(
        id=document_id, source_filename=filename, mime_type=mime_type, parser=parsed.parser,
        parser_version=parsed.parser_version, page_count=parsed.page_count, language=parsed.language,
        metadata=meta, blocks=blocks, warnings=warnings,
    )

    # 6. chunk --------------------------------------------------------------------
    stage("chunking")
    try:
        chunks = chunk_document(doc, tok, options.chunk_size, options.chunk_overlap, options.chunk_strategy)
    except ChunkingError as exc:
        raise ConversionFailure("CHUNKING_FAILED", str(exc)) from None

    # 7. export + validate --------------------------------------------------------
    stage("exporting")
    out_dir.mkdir(parents=True, exist_ok=True)
    files: list[ArtifactFile] = []
    for fmt_name in options.formats:
        sub = out_dir / fmt_name
        sub.mkdir(exist_ok=True)
        content = {"markdown": lambda: to_markdown(doc), "json": lambda: to_json(doc),
                   "jsonl": lambda: to_jsonl(chunks), "txt": lambda: to_plain_text(doc)}[fmt_name]()
        af = write_artifact(sub, fmt_name, content)
        try:
            validate_artifact(af, tok, options.chunk_size)
        except Exception as exc:
            raise ConversionFailure("ARTIFACT_INVALID", f"Generated {fmt_name} artifact failed validation ({type(exc).__name__}).") from None
        files.append(af)

    if should_cancel():
        raise Cancelled()
    return Outcome(
        artifacts=files, parser=parsed.parser, parser_version=parsed.parser_version, tokenizer=tok.name,
        token_count=total, chunk_count=len(chunks), page_count=parsed.page_count,
        duration_ms=int((time.monotonic() - started) * 1000), warnings=warnings, engine=engine,
        ocr_used=parsed.ocr_used,
    )


SCHEMA = SCHEMA_VERSION
