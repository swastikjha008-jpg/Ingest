"""Upload inspection: real file-type detection, archive safety, and PDF checks.

Nothing here executes document content. Office files are opened only as zip archives (never
extracted to disk) and PDFs are only parsed structurally.
"""
from __future__ import annotations

import re
import unicodedata
import zipfile
from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from app.core.config import Settings
from app.core.errors import AppError

FORMATS = {
    "pdf": ("application/pdf", {"pdf"}),
    "docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", {"docx"}),
    "pptx": ("application/vnd.openxmlformats-officedocument.presentationml.presentation", {"pptx"}),
    "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", {"xlsx"}),
    "html": ("text/html", {"html", "htm"}),
    "txt": ("text/plain", {"txt"}),
}
OOXML_MARKERS = {"docx": "word/document.xml", "pptx": "ppt/presentation.xml", "xlsx": "xl/workbook.xml"}
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f‪-‮⁦-⁩]")


@dataclass
class Inspection:
    format: str
    mime_type: str
    page_count: int | None


def sanitize_filename(name: str | None) -> str:
    """A display-safe name: no directories, control or bidi characters, bounded length."""
    name = unicodedata.normalize("NFC", name or "")
    name = name.replace("\\", "/").split("/")[-1]
    name = _CONTROL.sub("", name).strip().strip(".")
    name = re.sub(r"\s+", " ", name)
    if len(name) > 255:
        stem, dot, ext = name.rpartition(".")
        name = (stem[: 250 - len(ext)] + dot + ext) if dot and len(ext) < 10 else name[:255]
    return name or "document"


def extension_of(name: str) -> str:
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def _reject(code: str, message: str, status: int = 422) -> AppError:
    return AppError(code, message, status)


def _inspect_zip(path: Path, fmt: str, s: Settings) -> None:
    try:
        zf = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        raise _reject("CORRUPT_DOCUMENT", "The file is not a valid Office document.") from None
    with zf:
        infos = zf.infolist()
        if len(infos) > s.max_zip_entries:
            raise _reject("ARCHIVE_TOO_LARGE", "The document contains too many internal files.")
        total = 0
        for info in infos:
            n = info.filename
            if n.startswith("/") or ".." in Path(n).parts:
                raise _reject("SUSPICIOUS_DOCUMENT", "The document contains unsafe internal paths.")
            if info.flag_bits & 0x1:
                raise _reject("PASSWORD_PROTECTED", "Password-protected documents are not supported.")
            if "vbaproject" in n.lower():
                raise _reject("SUSPICIOUS_DOCUMENT", "Documents containing macros are not accepted.")
            total += info.file_size
            if total > s.max_zip_uncompressed_mb * 1024 * 1024:
                raise _reject("ARCHIVE_TOO_LARGE", "The document expands to more data than allowed.")
        compressed = max(path.stat().st_size, 1)
        if total / compressed > s.max_zip_ratio:
            raise _reject("ARCHIVE_TOO_LARGE", "The document has a suspicious compression ratio.")
        names = {i.filename for i in infos}
        if OOXML_MARKERS[fmt] not in names:
            raise _reject("FILE_TYPE_MISMATCH", f"The file is not a valid .{fmt} document.")


def _looks_like_text(head: bytes) -> str | None:
    if b"\x00" in head and not head.startswith((b"\xff\xfe", b"\xfe\xff")):
        return None
    for enc in ("utf-8-sig", "utf-16"):
        try:
            return head.decode(enc)
        except UnicodeDecodeError as exc:
            if exc.start >= len(head) - 4:  # truncated multi-byte char at the sample boundary
                return head[: exc.start].decode(enc, errors="ignore")
    return None


def inspect_upload(path: Path, filename: str, s: Settings) -> Inspection:
    ext = extension_of(filename)
    with path.open("rb") as fh:
        head = fh.read(8192)
    if not head:
        raise _reject("EMPTY_FILE", "The uploaded file is empty.")

    if head.startswith(b"%PDF-"):
        fmt = "pdf"
    elif head.startswith(b"PK\x03\x04"):
        fmt = ext if ext in OOXML_MARKERS else None
        if fmt is None:
            raise _reject("UNSUPPORTED_FILE_FORMAT", "The uploaded document format is not supported.")
    elif head.startswith(b"\xd0\xcf\x11\xe0"):
        raise _reject("UNSUPPORTED_FILE_FORMAT",
                      "Legacy or password-protected Office files are not supported. Save as .docx/.pptx/.xlsx.")
    else:
        text = _looks_like_text(head)
        if text is None or ext not in {"txt", "html", "htm"}:
            raise _reject("UNSUPPORTED_FILE_FORMAT", "The uploaded document format is not supported.")
        is_html = bool(re.search(r"<\s*(!doctype html|html|head|body|div|p|h[1-6]|table|ul|ol)\b", text, re.I))
        if ext in {"html", "htm"}:
            if not is_html:
                raise _reject("FILE_TYPE_MISMATCH", "The file does not look like HTML.")
            fmt = "html"
        else:
            fmt = "txt"

    if ext not in FORMATS[fmt][1]:
        raise _reject("FILE_TYPE_MISMATCH", f"The file extension does not match its content (detected {fmt.upper()}).")

    pages: int | None = None
    if fmt in OOXML_MARKERS:
        _inspect_zip(path, fmt, s)
    elif fmt == "pdf":
        try:
            reader = PdfReader(str(path), strict=False)
            if reader.is_encrypted:
                raise _reject("PASSWORD_PROTECTED", "Password-protected documents are not supported.")
            pages = len(reader.pages)
        except AppError:
            raise
        except (PyPdfError, ValueError, KeyError, OSError, RecursionError, TypeError):
            raise _reject("CORRUPT_DOCUMENT", "The PDF is corrupted or unreadable.") from None
        if pages == 0:
            raise _reject("CORRUPT_DOCUMENT", "The PDF has no pages.")
        if pages > s.max_pdf_pages:
            raise _reject("TOO_MANY_PAGES", f"PDFs are limited to {s.max_pdf_pages} pages.", 413)
    return Inspection(format=fmt, mime_type=FORMATS[fmt][0], page_count=pages)
