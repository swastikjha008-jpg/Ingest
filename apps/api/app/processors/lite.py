"""Lite mode: MarkItDown for Office/HTML, pypdf for text PDFs, plain decoding for TXT.

No heavy models are ever imported here. Capabilities that need Full mode are reported as warnings
or rejected; nothing is simulated.
"""
from __future__ import annotations

import importlib.metadata as md
import io
import re
from pathlib import Path

from bs4 import BeautifulSoup
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from app.pipelines.canonical import Block, block_id
from app.pipelines.options import ConversionOptions
from app.processors.base import ParseError, ParseOutput
from app.processors.markdown_blocks import markdown_to_blocks, neutralize_links, text_to_blocks

_DANGEROUS_TAGS = ("script", "style", "iframe", "object", "embed", "link", "meta", "noscript", "form")


def _ver(pkg: str) -> str:
    try:
        return md.version(pkg)
    except md.PackageNotFoundError:
        return "unknown"


def _decode_text(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-16"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ParseError("CORRUPT_DOCUMENT", "The text file is not valid UTF-8 or UTF-16.")


def _sanitize_html(raw: bytes) -> str:
    """Remove executable/remote content before conversion. Nothing referenced by the HTML is fetched."""
    soup = BeautifulSoup(_decode_text(raw), "html.parser")
    for tag in soup(_DANGEROUS_TAGS):
        tag.decompose()
    for tag in soup.find_all(True):
        for attr in list(tag.attrs):
            if attr.lower().startswith("on") or attr.lower() == "srcset":
                del tag.attrs[attr]
        if tag.name == "a":
            href = (tag.get("href") or "").strip()
            if href and not re.match(r"^(https?://|mailto:|#)", href, re.I):
                del tag.attrs["href"]
    return str(soup)


class LiteParser:
    name = "lite"

    def parse(self, path: Path, fmt: str, options: ConversionOptions, max_pages: int) -> ParseOutput:
        if fmt == "pdf":
            return self._pdf(path, options, max_pages)
        if fmt == "txt":
            blocks = text_to_blocks(_decode_text(path.read_bytes()))
            return ParseOutput(blocks, "plaintext", "builtin", warnings=[
                "Plain text has no structure; headings and pagination are not inferred."])
        return self._markitdown(path, fmt)

    def _markitdown(self, path: Path, fmt: str) -> ParseOutput:
        from markitdown import MarkItDown  # imported lazily: keeps API start-up light

        raw = path.read_bytes()
        data = _sanitize_html(raw).encode() if fmt == "html" else raw
        try:
            # Local streams only: MarkItDown's URI/URL converters are never used, so nothing is fetched.
            result = MarkItDown(enable_plugins=False).convert_stream(io.BytesIO(data), file_extension=f".{fmt}")
        except Exception as exc:  # parser errors vary widely by format
            raise ParseError("CORRUPT_DOCUMENT", f"The {fmt.upper()} file could not be parsed ({type(exc).__name__}).") from None
        blocks = markdown_to_blocks(result.markdown or "")
        warnings = ["Lite mode: advanced layout analysis and OCR are unavailable; embedded images are referenced, not read."]
        if fmt == "xlsx":
            warnings.append("Spreadsheet sheets are exported as tables; formulas are not evaluated, cached values are used.")
        meta: dict = {}
        if fmt == "pptx":
            pages = sorted({p for b in blocks for p in b.page_numbers})
            meta["pagination"] = "slides"
            page_count = max(pages) if pages else None
        else:
            page_count = None
            warnings.append(f"{fmt.upper()} has no reliable pagination; page references are empty.")
        return ParseOutput(blocks, "markitdown", _ver("markitdown"), page_count=page_count, metadata=meta, warnings=warnings)

    def _pdf(self, path: Path, options: ConversionOptions, max_pages: int) -> ParseOutput:
        try:
            reader = PdfReader(str(path), strict=False)
            if reader.is_encrypted:
                raise ParseError("PASSWORD_PROTECTED", "Password-protected documents are not supported.")
            total = len(reader.pages)
            if total > max_pages:
                raise ParseError("TOO_MANY_PAGES", f"PDFs are limited to {max_pages} pages.")
            blocks: list[Block] = []
            empty_pages: list[int] = []
            for idx, page in enumerate(reader.pages, start=1):
                text = (page.extract_text() or "").strip()
                if not text:
                    empty_pages.append(idx)
                    continue
                for para in re.split(r"\n\s*\n", text):
                    para = para.strip()
                    if para:
                        pos = len(blocks) + 1
                        blocks.append(Block(id=block_id(pos), type="paragraph", text=neutralize_links(para),
                                            page_numbers=[idx], position=pos))
            meta = {k.lstrip("/"): str(v) for k, v in (reader.metadata or {}).items() if k in ("/Title", "/Author", "/Subject")}
        except ParseError:
            raise
        except (PyPdfError, ValueError, KeyError, OSError, RecursionError, TypeError):
            raise ParseError("CORRUPT_DOCUMENT", "The PDF is corrupted or unreadable.") from None

        if not blocks:
            raise ParseError(
                "OCR_REQUIRED",
                "This PDF has no extractable text (it looks scanned). Scanned documents need Full mode with OCR, "
                "which is not available in Lite mode.",
            )
        warnings = ["Lite mode: reading order, headings, tables and columns are not analysed for PDFs; text is extracted per page."]
        if empty_pages:
            shown = ", ".join(map(str, empty_pages[:10])) + ("…" if len(empty_pages) > 10 else "")
            warnings.append(f"{len(empty_pages)} page(s) contained no extractable text and were skipped (no OCR in Lite mode): {shown}.")
        return ParseOutput(blocks, "pypdf", _ver("pypdf"), page_count=total, metadata=meta, warnings=warnings)
