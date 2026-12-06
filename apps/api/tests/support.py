"""Test-only helpers.

PieceTokenizer is a lossless stand-in used ONLY in tests, because this sandbox cannot download the
real cl100k_base file. It is registered under the name "cl100k_base" by conftest when (and only when)
tiktoken cannot load the real one. Production code never uses it.
"""
from __future__ import annotations

import re

_PIECE = re.compile(r"\s+|\w+|[^\w\s]", re.UNICODE)


class PieceTokenizer:
    """Words, whitespace runs and punctuation are one token each; long words cost more, like BPE."""

    def __init__(self, name: str = "cl100k_base"):
        self.name = name
        self._to_id: dict[str, int] = {}
        self._from_id: list[str] = []

    def _id(self, piece: str) -> int:
        if piece not in self._to_id:
            self._to_id[piece] = len(self._from_id)
            self._from_id.append(piece)
        return self._to_id[piece]

    def encode(self, text: str) -> list[int]:
        ids: list[int] = []
        for m in _PIECE.finditer(text):
            piece = m.group(0)
            # split long pieces in 6-char sub-tokens so token counts grow with length
            for i in range(0, len(piece), 6):
                ids.append(self._id(piece[i:i + 6]))
        return ids

    def decode(self, ids: list[int]) -> str:
        return "".join(self._from_id[i] for i in ids)
