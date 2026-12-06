"""Convert Markdown (as produced by MarkItDown) and plain text into canonical blocks.

Safety: image sources and non-http(s)/mailto link targets are never carried over, so previews cannot
trigger remote loads or script URLs.
"""
from __future__ import annotations

import re

from app.pipelines.canonical import Block, block_id

_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_FENCE = re.compile(r"^\s*(```|~~~)\s*([\w+-]*)\s*$")
_LIST = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$")
_TABLE = re.compile(r"^\s*\|.*\|\s*$")
_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")
_IMAGE_ONLY = re.compile(r"^\s*!\[([^\]]*)\]\([^)]*\)\s*$")
_IMAGE_INLINE = re.compile(r"!\[([^\]]*)\]\([^)]*\)")
_LINK = re.compile(r"(?<!!)\[([^\]]*)\]\(\s*<?([^)\s>]*)>?[^)]*\)")
_SLIDE = re.compile(r"^\s*<!--\s*Slide number:\s*(\d+)\s*-->\s*$")
_COMMENT = re.compile(r"^\s*<!--.*-->\s*$")


def neutralize_links(text: str) -> str:
    """Keep link text, drop targets that are not http(s)/mailto; drop inline image sources."""
    text = _IMAGE_INLINE.sub(lambda m: f"[Image: {m.group(1)}]" if m.group(1) else "[Image]", text)

    def repl(m: re.Match) -> str:
        label, target = m.group(1), m.group(2)
        if re.match(r"^(https?://|mailto:)", target, re.I):
            return m.group(0)
        return label or target

    return _LINK.sub(repl, text)


def split_table_row(line: str) -> list[str]:
    cells = line.strip().strip("|").split("|")
    return [c.strip() for c in cells]


def markdown_to_blocks(md: str, source_is_paged: bool = False) -> list[Block]:
    lines = md.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks: list[Block] = []
    path: list[tuple[int, str]] = []
    page: int | None = None
    i, n = 0, len(lines)

    def add(type_: str, text: str, level: int | None = None, data: dict | None = None) -> None:
        pos = len(blocks) + 1
        blocks.append(Block(
            id=block_id(pos), type=type_, text=text, heading_level=level,  # type: ignore[arg-type]
            page_numbers=[page] if page else [], section_path=[t for _, t in path], position=pos,
            structured_data=data,
        ))

    para: list[str] = []

    def flush_para() -> None:
        if para:
            text = " ".join(p.strip() for p in para).strip()
            if text:
                add("paragraph", neutralize_links(text))
            para.clear()

    while i < n:
        line = lines[i]
        if not line.strip():
            flush_para(); i += 1; continue
        m = _SLIDE.match(line)
        if m:
            flush_para(); page = int(m.group(1)); i += 1; continue
        if _COMMENT.match(line):
            i += 1; continue
        fm = _FENCE.match(line)
        if fm:
            flush_para()
            fence, lang = fm.group(1), fm.group(2)
            i += 1
            code: list[str] = []
            while i < n and not lines[i].strip().startswith(fence):
                code.append(lines[i]); i += 1
            i += 1
            add("code", "\n".join(code), data={"language": lang or None})
            continue
        hm = _HEADING.match(line)
        if hm:
            flush_para()
            level, title = len(hm.group(1)), neutralize_links(hm.group(2)).strip()
            while path and path[-1][0] >= level:
                path.pop()
            if title:
                path.append((level, title))
                add("heading", title, level)
            i += 1
            continue
        if _TABLE.match(line) and i + 1 < n and _TABLE_SEP.match(lines[i + 1]):
            flush_para()
            rows: list[str] = []
            while i < n and _TABLE.match(lines[i]):
                rows.append(lines[i].strip()); i += 1
            header = split_table_row(rows[0])
            body = [split_table_row(r) for r in rows[2:]]
            if body and not any(header):
                # Tables without header cells (e.g. plain DOCX tables) come out with an empty header row.
                # Promote the first real row instead of exporting a blank header. Nothing is invented.
                header, body = body[0], body[1:]
                rows = [rows[2], rows[1], *rows[3:]]
            add("table", neutralize_links("\n".join(rows)), data={"header": header, "rows": body})
            continue
        im = _IMAGE_ONLY.match(line)
        if im:
            flush_para()
            add("image_reference", im.group(1).strip(), data={"source_omitted": True})
            i += 1
            continue
        lm = _LIST.match(line)
        if lm:
            flush_para()
            items: list[str] = []
            raw: list[str] = []
            ordered = lm.group(2)[0].isdigit()
            while i < n and lines[i].strip() and (_LIST.match(lines[i]) or lines[i].startswith((" ", "\t"))):
                raw.append(lines[i].rstrip())
                m2 = _LIST.match(lines[i])
                if m2:
                    items.append(neutralize_links(m2.group(3).strip()))
                elif items:
                    items[-1] += " " + neutralize_links(lines[i].strip())
                i += 1
            add("list", neutralize_links("\n".join(raw)), data={"ordered": ordered, "items": items})
            continue
        para.append(line)
        i += 1
    flush_para()
    return blocks


def text_to_blocks(text: str) -> list[Block]:
    """Plain text: paragraphs separated by blank lines. No structure is inferred."""
    blocks: list[Block] = []
    for chunk in re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\r", "\n")):
        if chunk.strip():
            pos = len(blocks) + 1
            blocks.append(Block(id=block_id(pos), type="paragraph", text=chunk.strip("\n"), position=pos))
    return blocks
