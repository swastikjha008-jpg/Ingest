"""Normalization: conservative clean-up into the canonical structure. Never rewrites or summarizes."""
from __future__ import annotations

import re
import unicodedata

from app.pipelines.canonical import Block, block_id

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_INVISIBLE = re.compile(r"[​‌‍⁠﻿­]")
_BIDI = re.compile(r"[‪-‮⁦-⁩]")
_HYPHEN_WRAP = re.compile(r"(?<=[a-z])-\n(?=[a-z])")
_INLINE_WS = re.compile(r"[ \t ]+")


def _clean(text: str, preserve_lines: bool) -> str:
    text = unicodedata.normalize("NFC", text)
    text = _CONTROL.sub("", _INVISIBLE.sub("", _BIDI.sub("", text)))
    lines = [l.rstrip() for l in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    if preserve_lines:  # code and tables: keep layout, only trim trailing space
        return "\n".join(lines).strip("\n")
    text = "\n".join(_INLINE_WS.sub(" ", l).strip() for l in lines)
    text = _HYPHEN_WRAP.sub("", text)  # "inter-\nnational" -> "international", only before lowercase
    return re.sub(r"\n+", " ", text).strip()  # single line breaks inside a paragraph are wrapping artifacts


def normalize_blocks(blocks: list[Block]) -> list[Block]:
    out: list[Block] = []
    path: list[tuple[int, str]] = []
    for b in blocks:
        if b.type in ("code", "table"):
            text = _clean(b.text, preserve_lines=True)
        elif b.type == "list":
            text = "\n".join(_INLINE_WS.sub(" ", l).rstrip() if l.strip() else "" for l in
                             unicodedata.normalize("NFC", _CONTROL.sub("", _INVISIBLE.sub("", b.text))).split("\n")).strip("\n")
        else:
            text = _clean(b.text, preserve_lines=False)
        if not text and b.type != "image_reference":
            continue
        level = b.heading_level
        if b.type == "heading":
            level = level or 1
            while path and path[-1][0] >= level:
                path.pop()
            path.append((level, text))
        pos = len(out) + 1
        data = b.structured_data
        if data and b.type == "list":
            data = {**data, "items": [_clean(i, False) for i in data.get("items", [])]}
        out.append(b.model_copy(update={
            "id": block_id(pos), "position": pos, "text": text, "heading_level": level,
            "section_path": [t for _, t in path], "structured_data": data,
            "page_numbers": sorted(set(b.page_numbers)),
        }))
    return out
