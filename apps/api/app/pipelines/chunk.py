"""Deterministic, structure-aware, token-bounded chunking.

This is rule-based splitting on document structure, NOT embedding-based semantic chunking.

Guarantees (enforced and tested):
  * every chunk's real token count (measured on the final exported text) is <= chunk_size;
  * splitting happens on word boundaries (or characters for unbroken text), never inside a character;
  * with overlap 0 no source text is lost; with overlap > 0 only overlap text is repeated;
  * progress is guaranteed (no infinite loops), and output is deterministic.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from functools import lru_cache

from app.pipelines.canonical import Block, CanonicalDocument
from app.pipelines.tokenize import Tokenizer

_ATOM = re.compile(r"\s*\S+\s*|\s+")
_SEP = "\n\n"
_MARGIN = 2  # tokens reserved for BPE merge effects at joins; real counts are verified afterwards


class ChunkingError(ValueError):
    pass


@dataclass
class Chunk:
    chunk_id: str
    document_id: str
    index: int
    content: str
    token_count: int
    source: str
    page_numbers: list[int] = field(default_factory=list)
    section_path: list[str] = field(default_factory=list)
    block_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "chunk_id": self.chunk_id, "document_id": self.document_id, "index": self.index,
            "content": self.content, "token_count": self.token_count,
            "metadata": {"source": self.source, "page_numbers": self.page_numbers,
                         "section_path": self.section_path, "block_ids": self.block_ids},
        }


def code_text(b: Block) -> str:
    lang = (b.structured_data or {}).get("language") or ""
    return f"```{lang}\n{b.text}\n```"


def block_text(b: Block) -> str:
    if b.type == "code":
        return code_text(b)
    if b.type == "image_reference":
        return f"[Image: {b.text}]" if b.text else "[Image]"
    return b.text


class _Counter:
    def __init__(self, tok: Tokenizer):
        self.tok = tok
        self._cache = lru_cache(maxsize=50_000)(lambda s: len(tok.encode(s)) if s else 0)

    def __call__(self, s: str) -> int:
        return self._cache(s)


# ------------------------------------------------------------------ span splitting

def _split_by_chars(text: str, start: int, budget: int, count: _Counter) -> list[tuple[int, int]]:
    spans, pos, n = [], 0, len(text)
    while pos < n:
        lo, hi, best = 1, n - pos, 0
        while lo <= hi:
            mid = (lo + hi) // 2
            if count(text[pos:pos + mid]) <= budget:
                best, lo = mid, mid + 1
            else:
                hi = mid - 1
        if best == 0:
            raise ChunkingError("chunk_size is too small to hold a single character of this document")
        spans.append((start + pos, start + pos + best))
        pos += best
    return spans


def split_spans(text: str, budget: int, overlap: int, count: _Counter) -> list[tuple[int, int]]:
    """Cover `text` with windows of <= budget tokens, overlapping by <= overlap tokens."""
    if budget < 1:
        raise ChunkingError("no token budget left for content")
    if count(text) <= budget:
        return [(0, len(text))] if text else []
    atoms = [(m.start(), m.end()) for m in _ATOM.finditer(text)]
    tc = [count(text[a:b]) for a, b in atoms]
    spans: list[tuple[int, int]] = []
    i, n = 0, len(atoms)
    while i < n:
        j, total = i, 0
        while j < n and total + tc[j] <= budget:
            total += tc[j]
            j += 1
        if j == i:  # one unbroken atom exceeds the budget (URL, CJK text, ...)
            spans.extend(_split_by_chars(text[atoms[i][0]:atoms[i][1]], atoms[i][0], budget, count))
            i += 1
            continue
        while j - i > 1 and count(text[atoms[i][0]:atoms[j - 1][1]]) > budget:
            j -= 1
        if count(text[atoms[i][0]:atoms[j - 1][1]]) > budget:
            spans.extend(_split_by_chars(text[atoms[i][0]:atoms[i][1]], atoms[i][0], budget, count))
            i += 1
            continue
        spans.append((atoms[i][0], atoms[j - 1][1]))
        if j >= n:
            break
        k, ov = j, 0
        while k > i + 1 and ov + tc[k - 1] <= overlap:
            k -= 1
            ov += tc[k]
        i = k  # k >= i + 1: always advances
    return spans


def split_text(text: str, budget: int, overlap: int, count: _Counter) -> list[str]:
    return [text[a:b] for a, b in split_spans(text, budget, overlap, count)]


def tail_text(text: str, overlap: int, count: _Counter) -> str:
    """Trailing whole words of `text` totalling <= overlap tokens."""
    if overlap <= 0:
        return ""
    atoms = [m.group(0) for m in _ATOM.finditer(text)]
    out: list[str] = []
    total = 0
    for a in reversed(atoms):
        c = count(a)
        if total + c > overlap:
            break
        out.append(a)
        total += c
    return "".join(reversed(out)).strip()


# ------------------------------------------------------------------ block explosion

def _explode_table(b: Block, budget: int, count: _Counter) -> list[str]:
    lines = b.text.split("\n")
    has_header = len(lines) >= 2 and re.match(r"^\s*\|?\s*:?-{3,}", lines[1]) is not None
    header = "\n".join(lines[:2]) if has_header else ""
    rows = lines[2:] if has_header else lines
    if header and count(header) > budget // 2:
        return split_text(b.text, budget, 0, count)
    h = (header + "\n") if header else ""
    pieces: list[str] = []
    cur: list[str] = []
    for row in rows:
        if count(h + row) > budget:  # a single row is too large: split inside it
            if cur:
                pieces.append(h + "\n".join(cur)); cur = []
            for part in split_text(row, budget - count(h), 0, count):
                pieces.append(h + part)
            continue
        if cur and count(h + "\n".join(cur + [row])) > budget:
            pieces.append(h + "\n".join(cur)); cur = []
        cur.append(row)
    if cur:
        pieces.append(h + "\n".join(cur))
    return pieces


def _explode_code(b: Block, budget: int, count: _Counter) -> list[str]:
    lang = (b.structured_data or {}).get("language") or ""
    wrap = lambda s: f"```{lang}\n{s}\n```"  # noqa: E731
    inner = max(1, budget - count(wrap("")) - 1)
    pieces: list[str] = []
    cur: list[str] = []
    for line in b.text.split("\n"):
        if count(line) > inner:
            if cur:
                pieces.append(wrap("\n".join(cur))); cur = []
            pieces.extend(wrap(p) for p in split_text(line, inner, 0, count))
            continue
        if cur and count(wrap("\n".join(cur + [line]))) > budget:
            pieces.append(wrap("\n".join(cur))); cur = []
        cur.append(line)
    if cur:
        pieces.append(wrap("\n".join(cur)))
    return pieces


def _units(b: Block, budget: int, overlap: int, count: _Counter) -> list[str]:
    text = block_text(b)
    if count(text) <= budget:
        return [text]
    if b.type == "table":
        return _explode_table(b, budget, count)
    if b.type == "code":
        return _explode_code(b, budget, count)
    return split_text(text, budget, overlap, count)


# ------------------------------------------------------------------ prefix (heading context)

def heading_prefix(path: list[str], size: int, count: _Counter) -> str:
    """'[A > B]' context line. Shortened from the left so it never dominates the chunk."""
    if not path:
        return ""
    cap = max(4, size // 4)
    use = list(path)
    while use:
        p = f"[{' > '.join(use)}]{_SEP}"
        if count(p) <= cap:
            return p
        use.pop(0)
    title = path[-1]
    short = split_text(title, max(1, cap - 4), 0, count)[0].strip()
    return f"[{short}…]{_SEP}"


# ------------------------------------------------------------------ main entry

@dataclass
class _Seg:
    path: list[str]
    blocks: list[Block] = field(default_factory=list)
    heading_only: Block | None = None


def _segments(blocks: list[Block]) -> list[_Seg]:
    segs: list[_Seg] = []
    cur: _Seg | None = None
    n = len(blocks)

    def covered(idx: int) -> bool:
        h = blocks[idx]
        if idx + 1 < n and blocks[idx + 1].type == "heading" and (blocks[idx + 1].heading_level or 1) > (h.heading_level or 1):
            return True
        for j in range(idx + 1, n):
            if blocks[j].type == "heading":
                if (blocks[j].heading_level or 1) <= (h.heading_level or 1):
                    return False
            else:
                return True
        return False

    for idx, b in enumerate(blocks):
        if b.type == "heading":
            cur = None
            if not covered(idx):
                segs.append(_Seg(path=list(b.section_path), heading_only=b))
            continue
        if cur is None or cur.path != b.section_path:
            cur = _Seg(path=list(b.section_path))
            segs.append(cur)
        cur.blocks.append(b)
    return segs


def chunk_document(doc: CanonicalDocument, tok: Tokenizer, size: int, overlap: int, strategy: str) -> list[Chunk]:
    if overlap < 0 or overlap >= size:
        raise ChunkingError("overlap must be non-negative and smaller than chunk_size")
    count = _Counter(tok)
    raw: list[tuple[str, list[str], list[int], list[str]]] = []  # (content, block_ids, pages, path)

    if strategy == "fixed_token":
        raw = _fixed(doc, size, overlap, count)
    elif strategy in ("structural", "hybrid"):
        raw = _structured(doc, size, overlap if strategy == "hybrid" else 0, count)
    else:
        raise ChunkingError(f"unknown chunk strategy '{strategy}'")

    chunks: list[Chunk] = []
    for content, ids, pages, path in raw:
        pieces = [content]
        if count(content) > size:  # only reachable through BPE merge effects at joins
            pieces = split_text(content, size, 0, count)
        for piece in pieces:
            idx = len(chunks)
            digest = hashlib.sha1(piece.encode()).hexdigest()[:8]
            chunks.append(Chunk(
                chunk_id=f"{doc.id}_c{idx:05d}_{digest}", document_id=str(doc.id), index=idx, content=piece,
                token_count=count(piece), source=doc.source_filename, page_numbers=pages,
                section_path=path, block_ids=ids,
            ))
    for c in chunks:
        if c.token_count > size:
            raise ChunkingError("internal error: chunk exceeds token limit")
    return chunks


def _fixed(doc: CanonicalDocument, size: int, overlap: int, count: _Counter):
    text, spans, pos = "", [], 0
    for b in doc.blocks:
        t = block_text(b)
        if text:
            text += _SEP
            pos = len(text)
        spans.append((pos, pos + len(t), b))
        text += t
        pos = len(text)
    out = []
    for a, z in split_spans(text, size, overlap, count):
        hit = [b for s, e, b in spans if s < z and e > a]
        if not hit:
            continue
        pages = sorted({p for b in hit for p in b.page_numbers})
        out.append((text[a:z], [b.id for b in hit], pages, list(hit[0].section_path)))
    return out


def _structured(doc: CanonicalDocument, size: int, overlap: int, count: _Counter):
    out = []
    for seg in _segments(doc.blocks):
        prefix = heading_prefix(seg.path, size, count)
        if seg.heading_only is not None:
            out.append((prefix.strip(), [seg.heading_only.id], list(seg.heading_only.page_numbers), seg.path))
            continue
        budget = size - count(prefix) - _MARGIN
        if budget < 1:
            raise ChunkingError("chunk_size is too small for this document's heading context")
        units: list[tuple[str, str, list[int]]] = []
        for b in seg.blocks:
            for u in _units(b, budget, overlap, count):
                units.append((u, b.id, b.page_numbers))

        parts: list[str] = []
        ids: list[str] = []
        pages: set[int] = set()
        seeded = False  # parts[0] is overlap text copied from the previous chunk

        def emit() -> str:
            body = _SEP.join(parts)
            out.append((prefix + body, list(dict.fromkeys(ids)), sorted(pages), seg.path))
            return body

        for text, bid, pg in units:
            if parts and count(_SEP.join(parts + [text])) > budget:
                if seeded and len(parts) == 1:
                    parts, ids, pages, seeded = [], [], set(), False  # seed would block progress: drop it
                else:
                    body = emit()
                    last_id, last_pages = ids[-1], set(pages)
                    tail = tail_text(body, overlap, count) if overlap else ""
                    parts, ids, pages, seeded = [], [], set(), False
                    if tail and count(_SEP.join([tail, text])) <= budget:
                        parts, ids, pages, seeded = [tail], [last_id], last_pages, True
            parts.append(text)
            ids.append(bid)
            pages.update(pg)
            seeded = False  # parts now holds real content, not just overlap text
        if parts:
            emit()
    return out
