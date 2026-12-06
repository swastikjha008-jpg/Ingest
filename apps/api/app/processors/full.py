"""Full mode: Docling for layout-aware extraction and optional RapidOCR."""
from __future__ import annotations

import importlib.metadata as md
import importlib.util
from pathlib import Path

from app.pipelines.canonical import Block, block_id
from app.pipelines.options import ConversionOptions
from app.processors.base import ParseError, ParseOutput
from app.processors.markdown_blocks import neutralize_links


def docling_available() -> bool:
    return importlib.util.find_spec("docling") is not None


def rapidocr_available() -> bool:
    return importlib.util.find_spec("rapidocr") is not None and importlib.util.find_spec("onnxruntime") is not None


def _version() -> str:
    try:
        return md.version("docling")
    except md.PackageNotFoundError:
        return "unknown"


_LABEL_TO_TYPE = {
    "section_header": "heading", "title": "heading", "text": "paragraph", "paragraph": "paragraph",
    "caption": "paragraph", "footnote": "paragraph", "list_item": "list", "code": "code",
    "table": "table", "picture": "image_reference",
}
_SKIP_LABELS = {"page_header", "page_footer"}


class DoclingParser:
    name = "full"

    def parse(self, path: Path, fmt: str, options: ConversionOptions, max_pages: int) -> ParseOutput:
        if not docling_available():
            raise ParseError("FULL_MODE_UNAVAILABLE", "Docling is not installed on this worker.")
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import PdfPipelineOptions
        from docling.document_converter import DocumentConverter, PdfFormatOption

        pdf_opts = PdfPipelineOptions()
        pdf_opts.do_table_structure = True
        pdf_opts.do_ocr = options.ocr != "off"
        if pdf_opts.do_ocr:
            if not rapidocr_available():
                raise ParseError("OCR_UNAVAILABLE", "RapidOCR is not installed on this worker.")
            from docling.datamodel.pipeline_options import RapidOcrOptions

            pdf_opts.ocr_options = RapidOcrOptions(force_full_page_ocr=options.ocr == "force")
        try:
            converter = DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=pdf_opts)})
            result = converter.convert(str(path), max_num_pages=max_pages)
            doc = result.document
        except ImportError:
            raise ParseError("FULL_MODE_UNAVAILABLE", "Full processing is missing an OCR or layout runtime dependency.") from None
        except Exception as exc:
            raise ParseError("CORRUPT_DOCUMENT", f"Docling could not process the document ({type(exc).__name__}).") from None

        blocks: list[Block] = []
        path_stack: list[tuple[int, str]] = []
        warnings: list[str] = []
        pending_list: list[tuple[str, list[int]]] = []

        def pages_of(item) -> list[int]:
            return sorted({p.page_no for p in (getattr(item, "prov", None) or [])})

        def add(type_: str, text: str, level=None, pages=None, data=None) -> None:
            pos = len(blocks) + 1
            blocks.append(Block(id=block_id(pos), type=type_, text=text, heading_level=level,  # type: ignore[arg-type]
                                page_numbers=pages or [], section_path=[t for _, t in path_stack],
                                position=pos, structured_data=data))

        def flush_list() -> None:
            if pending_list:
                pages = sorted({p for _, ps in pending_list for p in ps})
                items = [t for t, _ in pending_list]
                add("list", "\n".join(f"- {t}" for t in items), pages=pages, data={"ordered": False, "items": items})
                pending_list.clear()

        for item, level in doc.iterate_items():
            label = getattr(getattr(item, "label", None), "value", str(getattr(item, "label", "")))
            if label in _SKIP_LABELS:
                continue
            kind = _LABEL_TO_TYPE.get(label)
            if kind is None:
                continue
            if kind == "list":
                pending_list.append((neutralize_links(getattr(item, "text", "") or ""), pages_of(item)))
                continue
            flush_list()
            if kind == "heading":
                lvl = 1 if label == "title" else max(1, min(6, int(getattr(item, "level", 1) or 1)))
                title = neutralize_links(getattr(item, "text", "") or "").strip()
                while path_stack and path_stack[-1][0] >= lvl:
                    path_stack.pop()
                if title:
                    path_stack.append((lvl, title))
                    add("heading", title, lvl, pages_of(item))
            elif kind == "table":
                md_text = item.export_to_markdown(doc)
                data = None
                grid = getattr(getattr(item, "data", None), "grid", None)
                if grid:
                    rows = [[(c.text or "").strip() for c in row] for row in grid]
                    data = {"header": rows[0], "rows": rows[1:]} if rows else None
                add("table", md_text, pages=pages_of(item), data=data)
            elif kind == "code":
                add("code", getattr(item, "text", "") or "", pages=pages_of(item), data={"language": None})
            elif kind == "image_reference":
                add("image_reference", "", pages=pages_of(item), data={"source_omitted": True})
            else:
                text = neutralize_links(getattr(item, "text", "") or "").strip()
                if text:
                    add("paragraph", text, pages=pages_of(item))
        flush_list()

        page_count = len(doc.pages) if getattr(doc, "pages", None) else None
        if fmt not in ("pdf",):
            warnings.append("Page references are only reliable for PDFs.")
        return ParseOutput(
            blocks, "docling", _version(), page_count=page_count, warnings=warnings,
            metadata={"layout_analysis": True, "table_structure": True, "ocr_mode": options.ocr},
            ocr_used=pdf_opts.do_ocr and fmt == "pdf",
        )
