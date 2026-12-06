"""Honest capability reporting: what this deployment can actually do right now."""
from __future__ import annotations

from app.core.config import Settings
from app.pipelines.tokenize import available_tokenizers
from app.processors.full import docling_available, rapidocr_available


def capabilities(s: Settings) -> dict:
    full = s.processing_mode == "full" and docling_available()
    ocr = full and rapidocr_available()
    return {
        "processing_mode": s.processing_mode,
        "engines": {
            "lite": {"available": True, "parser": "markitdown + pypdf",
                     "limitations": ["No OCR (scanned PDFs are rejected with OCR_REQUIRED).",
                                     "No layout analysis or reading-order recovery for PDFs.",
                                     "Table fidelity depends on the input format."]},
            "full": {"available": full, "parser": "docling",
                     "reason_unavailable": None if full else (
                         "PROCESSING_MODE is not 'full'." if s.processing_mode != "full"
                         else "Docling is not installed on this server (install the 'full' extra).")},
        },
        "features": {"ocr": ocr, "layout_analysis": full, "table_structure": full, "page_provenance": full,
                     "pdf_text_extraction": True, "office_formats": True},
        "formats": ["pdf", "docx", "pptx", "xlsx", "html", "txt"],
        "output_formats": ["markdown", "json", "jsonl", "txt"],
        "chunk_strategies": ["structural", "fixed_token", "hybrid"],
        "tokenizers": available_tokenizers(),
        "limits": {
            "max_upload_size_mb": s.max_upload_size_mb, "max_pdf_pages": s.max_pdf_pages,
            "max_concurrent_jobs_per_user": s.max_concurrent_jobs_per_user,
            "max_processing_seconds": s.max_processing_seconds,
            "chunk_size": {"min": s.min_chunk_size, "max": s.max_chunk_size, "default": 512},
            "user_storage_quota_mb": s.user_storage_quota_mb,
        },
        "defaults": {"chunk_size": 512, "chunk_overlap": 64, "tokenizer": "cl100k_base", "chunk_strategy": "hybrid"},
    }
