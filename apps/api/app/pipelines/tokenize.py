"""Tokenizer access. Counts are specific to the named tokenizer, not universal."""
from __future__ import annotations

from functools import lru_cache
from typing import Protocol

import tiktoken


class Tokenizer(Protocol):
    name: str

    def encode(self, text: str) -> list[int]: ...
    def decode(self, ids: list[int]) -> str: ...


class TokenizerError(Exception):
    pass


class _Tiktoken:
    def __init__(self, name: str):
        self.name = name
        self._enc = tiktoken.get_encoding(name)

    def encode(self, text: str) -> list[int]:
        # Documents may legitimately contain strings like "<|endoftext|>"; they are plain text here.
        return self._enc.encode(text, disallowed_special=())

    def decode(self, ids: list[int]) -> str:
        return self._enc.decode(ids)


_overrides: dict[str, Tokenizer] = {}


def register_tokenizer(name: str, impl: Tokenizer) -> None:
    """Test hook only. Production resolves tokenizers through tiktoken."""
    _overrides[name] = impl


def clear_tokenizer_overrides() -> None:
    _overrides.clear()
    get_tokenizer.cache_clear()


def available_tokenizers() -> list[str]:
    return sorted(set(tiktoken.list_encoding_names()) | set(_overrides))


def validate_tokenizer_name(name: str) -> None:
    if name not in available_tokenizers():
        raise TokenizerError(f"Unknown tokenizer '{name}'. Available: {', '.join(available_tokenizers())}")


@lru_cache(maxsize=8)
def get_tokenizer(name: str) -> Tokenizer:
    if name in _overrides:
        return _overrides[name]
    validate_tokenizer_name(name)
    try:
        return _Tiktoken(name)
    except Exception as exc:  # encoding files are downloaded on first use
        raise TokenizerError(f"Tokenizer '{name}' could not be loaded ({type(exc).__name__}).") from None


def count_tokens(tok: Tokenizer, text: str) -> int:
    return len(tok.encode(text)) if text else 0
