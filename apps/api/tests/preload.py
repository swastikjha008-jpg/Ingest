"""Registers a lossless stand-in tokenizer ONLY when the real cl100k_base cannot be loaded.

Imported by conftest in the test process and by the conversion child (via INGEST_CHILD_PRELOAD).
On a machine with network access to tiktoken's encoding files the real tokenizer is used.
"""
from app.pipelines import tokenize
from tests.support import PieceTokenizer

try:
    tokenize._Tiktoken("cl100k_base")
    REAL_TOKENIZER = True
except Exception:
    REAL_TOKENIZER = False
    tokenize.register_tokenizer("cl100k_base", PieceTokenizer("cl100k_base"))
    tokenize.get_tokenizer.cache_clear()
