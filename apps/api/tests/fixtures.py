"""Generate real documents for tests (no mocks of parser output)."""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

LOREM = ("Document ingestion turns ordinary files into structured context. "
         "Each paragraph carries meaning that must survive extraction intact. ")


def make_pdf(path: Path, pages: int = 3, scanned: bool = False) -> Path:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(path), pagesize=A4)
    for p in range(1, pages + 1):
        if scanned:
            c.rect(100, 100, 300, 300, fill=1)  # vector shape only: no text layer at all
        else:
            c.setFont("Helvetica-Bold", 16)
            c.drawString(72, 780, f"Chapter {p}")
            c.setFont("Helvetica", 11)
            y = 750
            for i in range(12):
                c.drawString(72, y, f"{LOREM[:70]} Page {p} line {i}.")
                y -= 16
        c.showPage()
    c.save()
    return path


def make_docx(path: Path) -> Path:
    import docx

    d = docx.Document()
    d.add_heading("Quarterly Report", 1)
    d.add_paragraph(LOREM * 3)
    d.add_heading("Revenue", 2)
    d.add_paragraph("Revenue grew steadily across all regions.")
    t = d.add_table(rows=3, cols=3)
    for r, row in enumerate([("Region", "Q1", "Q2"), ("North", "10", "12"), ("South", "8", "9")]):
        for c, v in enumerate(row):
            t.cell(r, c).text = v
    d.add_paragraph("First point", style="List Bullet")
    d.add_paragraph("Second point", style="List Bullet")
    d.save(path)
    return path


def make_pptx(path: Path) -> Path:
    from pptx import Presentation

    p = Presentation()
    for n in (1, 2):
        s = p.slides.add_slide(p.slide_layouts[1])
        s.shapes.title.text = f"Slide {n} title"
        s.placeholders[1].text = f"Body text for slide {n}. " + LOREM
    p.save(path)
    return path


def make_xlsx(path: Path) -> Path:
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sales"
    ws.append(["Product", "Units", "Price"])
    ws.append(["Widget", 10, 2.5])
    ws.append(["Gadget", 4, 9.99])
    ws2 = wb.create_sheet("Notes")
    ws2.append(["Note"])
    ws2.append(["Check totals"])
    wb.save(path)
    return path


def make_html(path: Path, malicious: bool = False) -> Path:
    extra = (
        "<script>alert(1)</script><img src='http://evil.example/x.png' alt='tracker'>"
        "<a href='javascript:alert(2)'>click</a><iframe src='http://evil.example'></iframe>"
    ) if malicious else ""
    path.write_text(f"<html><head><title>T</title></head><body><h1>Heading</h1><p>{LOREM}</p>"
                    f"<ul><li>one</li><li>two</li></ul>{extra}</body></html>")
    return path


def make_txt(path: Path) -> Path:
    path.write_text("First paragraph of plain text.\n\nSecond paragraph, with more words in it.\n")
    return path


def zip_bomb(path: Path, mb: int = 150) -> Path:
    """A valid .docx-looking archive that expands far beyond the allowed size."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        z.writestr("word/document.xml", "<w:document/>")
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("padding.bin", b"\0" * (mb * 1024 * 1024))
    return path


def macro_docx(path: Path) -> Path:
    make_docx(path)
    buf = io.BytesIO(path.read_bytes())
    with zipfile.ZipFile(buf, "a") as z:
        z.writestr("word/vbaProject.bin", b"fake")
    path.write_bytes(buf.getvalue())
    return path
