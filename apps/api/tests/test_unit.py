"""Unit tests: detection, validation, normalization, tokenization, chunking, exporters, state machine, API keys."""
from __future__ import annotations

import hashlib
import json
import random
import re
import uuid

import pytest

from app.core.config import Settings
from app.core.errors import AppError
from app.core.security import generate_api_key, hash_api_key, parse_api_key
from app.pipelines.canonical import Block, CanonicalDocument
from app.pipelines.chunk import ChunkingError, chunk_document
from app.pipelines.export import to_json, to_jsonl, to_markdown, to_plain_text
from app.pipelines.normalize import normalize_blocks
from app.pipelines.options import ConversionOptions
from app.pipelines.tokenize import TokenizerError, count_tokens, get_tokenizer, validate_tokenizer_name
from app.processors.markdown_blocks import markdown_to_blocks, neutralize_links
from app.services.inspect import inspect_upload, sanitize_filename
from app.storage.base import StorageError, safe_path
from app.workers.queue import ALLOWED_TRANSITIONS, assert_transition, backoff_seconds
from tests import fixtures as fx

S = Settings(database_url="postgresql://x/y", storage_backend="local", app_env="test")


# ------------------------------------------------------------------ file detection / signatures
def test_detects_each_format_by_signature(tmp_path):
    cases = {"a.pdf": fx.make_pdf, "b.docx": fx.make_docx, "c.pptx": fx.make_pptx, "d.xlsx": fx.make_xlsx,
             "e.html": fx.make_html, "f.txt": fx.make_txt}
    for name, maker in cases.items():
        p = maker(tmp_path / name)
        assert inspect_upload(p, name, S).format == name.split(".")[1]


def test_pdf_page_count_reported(tmp_path):
    assert inspect_upload(fx.make_pdf(tmp_path / "a.pdf", pages=4), "a.pdf", S).page_count == 4


def test_extension_must_match_content(tmp_path):
    p = fx.make_pdf(tmp_path / "x.pdf")
    with pytest.raises(AppError) as e:
        inspect_upload(p, "renamed.docx", S)
    assert e.value.code in {"FILE_TYPE_MISMATCH", "UNSUPPORTED_FILE_FORMAT"}


def test_executable_disguised_as_pdf_is_rejected(tmp_path):
    p = tmp_path / "evil.pdf"
    p.write_bytes(b"MZ\x90\x00" + b"\x00" * 200)
    with pytest.raises(AppError) as e:
        inspect_upload(p, "evil.pdf", S)
    assert e.value.code == "UNSUPPORTED_FILE_FORMAT"


def test_binary_with_txt_extension_rejected(tmp_path):
    p = tmp_path / "a.txt"
    p.write_bytes(bytes(range(256)) * 4)
    with pytest.raises(AppError) as e:
        inspect_upload(p, "a.txt", S)
    assert e.value.code == "UNSUPPORTED_FILE_FORMAT"


def test_empty_file_rejected(tmp_path):
    p = tmp_path / "a.txt"
    p.write_bytes(b"")
    with pytest.raises(AppError) as e:
        inspect_upload(p, "a.txt", S)
    assert e.value.code == "EMPTY_FILE"


def test_corrupt_pdf_rejected(tmp_path):
    p = tmp_path / "a.pdf"
    p.write_bytes(b"%PDF-1.4\nthis is not really a pdf\n")
    with pytest.raises(AppError) as e:
        inspect_upload(p, "a.pdf", S)
    assert e.value.code == "CORRUPT_DOCUMENT"


def test_corrupt_docx_rejected(tmp_path):
    p = tmp_path / "a.docx"
    p.write_bytes(b"PK\x03\x04" + b"garbage" * 50)
    with pytest.raises(AppError) as e:
        inspect_upload(p, "a.docx", S)
    assert e.value.code == "CORRUPT_DOCUMENT"


def test_pdf_page_limit(tmp_path):
    small = S.model_copy(update={"max_pdf_pages": 2})
    with pytest.raises(AppError) as e:
        inspect_upload(fx.make_pdf(tmp_path / "a.pdf", pages=3), "a.pdf", small)
    assert e.value.code == "TOO_MANY_PAGES" and e.value.status == 413


def test_zip_bomb_rejected(tmp_path):
    small = S.model_copy(update={"max_zip_uncompressed_mb": 20})
    with pytest.raises(AppError) as e:
        inspect_upload(fx.zip_bomb(tmp_path / "b.docx", mb=30), "b.docx", small)
    assert e.value.code == "ARCHIVE_TOO_LARGE"


def test_high_compression_ratio_rejected(tmp_path):
    with pytest.raises(AppError) as e:
        inspect_upload(fx.zip_bomb(tmp_path / "b.docx", mb=30), "b.docx", S.model_copy(update={"max_zip_ratio": 50}))
    assert e.value.code == "ARCHIVE_TOO_LARGE"


def test_macro_documents_rejected(tmp_path):
    with pytest.raises(AppError) as e:
        inspect_upload(fx.macro_docx(tmp_path / "m.docx"), "m.docx", S)
    assert e.value.code == "SUSPICIOUS_DOCUMENT"


def test_password_protected_pdf_rejected(tmp_path):
    from pypdf import PdfReader, PdfWriter

    w = PdfWriter()
    w.append(PdfReader(str(fx.make_pdf(tmp_path / "plain.pdf", pages=1))))
    w.encrypt("secret")
    p = tmp_path / "locked.pdf"
    with p.open("wb") as fh:
        w.write(fh)
    with pytest.raises(AppError) as e:
        inspect_upload(p, "locked.pdf", S)
    assert e.value.code == "PASSWORD_PROTECTED"


def test_legacy_office_ole_rejected(tmp_path):
    p = tmp_path / "old.docx"
    p.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 600)
    with pytest.raises(AppError) as e:
        inspect_upload(p, "old.docx", S)
    assert e.value.code == "UNSUPPORTED_FILE_FORMAT"


@pytest.mark.parametrize("raw,expected", [
    ("../../etc/passwd", "passwd"), ("C:\\Users\\x\\evil.pdf", "evil.pdf"), ("a\x00b.pdf", "ab.pdf"),
    ("", "document"), ("   ", "document"), ("re\u202eport.pdf", "report.pdf"), ("...", "document"),
    ("a/b/c.txt", "c.txt"),
])
def test_sanitize_filename(raw, expected):
    assert sanitize_filename(raw) == expected


def test_sanitize_filename_length_limit():
    assert len(sanitize_filename("x" * 600 + ".pdf")) <= 255


def test_checksum_matches_hashlib(tmp_path):
    from app.services.documents import _stream_to_temp

    data = b"hello ingest" * 5000
    import io

    p, size, digest = _stream_to_temp(io.BytesIO(data), 10**7)
    try:
        assert size == len(data) and digest == hashlib.sha256(data).hexdigest()
    finally:
        p.unlink()


def test_stream_enforces_byte_limit_and_cleans_up():
    import glob, io, tempfile
    from app.services.documents import _stream_to_temp

    before = set(glob.glob(tempfile.gettempdir() + "/ingest-upload-*"))
    with pytest.raises(AppError) as e:
        _stream_to_temp(io.BytesIO(b"x" * 5000), 1000)
    assert e.value.code == "FILE_TOO_LARGE" and e.value.status == 413
    assert set(glob.glob(tempfile.gettempdir() + "/ingest-upload-*")) == before


# ------------------------------------------------------------------ storage paths
@pytest.mark.parametrize("bad", ["..", ".", "", "a/b", "a\\b", "../x", "a b", "x\x00"])
def test_safe_path_rejects_traversal(bad):
    with pytest.raises(StorageError):
        safe_path("owner", bad)


# ------------------------------------------------------------------ normalization
def _doc(blocks, **kw):
    return CanonicalDocument(id=uuid.uuid4(), source_filename="t.md", mime_type="text/markdown", parser="t",
                             parser_version="1", blocks=blocks, **kw)


def _blk(i, type_, text, **kw):
    return Block(id=f"b{i}", type=type_, text=text, position=i, **kw)


def test_normalize_unicode_whitespace_and_invisibles():
    out = normalize_blocks([_blk(1, "paragraph", "Cafe\u0301   \u00a0 ex\u200bample\r\nsecond\tline")])
    assert out[0].text == "Café example second line"


def test_normalize_repairs_hyphen_wrap_conservatively():
    out = normalize_blocks([_blk(1, "paragraph", "inter-\nnational and well-\nKnown and 10-\n20")])
    assert out[0].text == "international and well- Known and 10- 20"


def test_normalize_preserves_code_and_tables():
    code = "def f():\n    return   1\n\n\n    x = 2"
    out = normalize_blocks([_blk(1, "code", code), _blk(2, "table", "| a | b |\n|---|---|\n| 1 | 2 |")])
    assert out[0].text == code and out[1].text.count("\n") == 2


def test_normalize_drops_empty_and_restamps_ids_and_section_paths():
    out = normalize_blocks([_blk(1, "heading", "A", heading_level=1), _blk(2, "paragraph", "  "),
                            _blk(3, "heading", "B", heading_level=2), _blk(4, "paragraph", "x")])
    assert [b.id for b in out] == ["block_00001", "block_00002", "block_00003"]
    assert out[-1].section_path == ["A", "B"]


def test_normalize_does_not_rewrite_content():
    text = "The quick brown fox. It jumped over 3 lazy dogs!"
    assert normalize_blocks([_blk(1, "paragraph", text)])[0].text == text


# ------------------------------------------------------------------ markdown parsing safety
def test_neutralize_links_and_images():
    t = neutralize_links("see [a](javascript:alert(1)) and [b](https://ok.example) ![x](http://evil/p.png)")
    assert "javascript" not in t and "evil" not in t and "https://ok.example" in t


def test_markdown_blocks_structure():
    md = "# T\n\npara one\nstill one\n\n- a\n- b\n\n1. x\n\n| h |\n|---|\n| v |\n\n```py\nx=1\n```\n\n## Sub\n\ntext"
    blocks = markdown_to_blocks(md)
    assert [b.type for b in blocks] == ["heading", "paragraph", "list", "list", "table", "code", "heading", "paragraph"]
    assert blocks[1].text == "para one still one"
    assert blocks[-1].section_path == ["T", "Sub"]
    assert blocks[4].structured_data == {"header": ["h"], "rows": [["v"]]}


def test_slide_markers_become_page_numbers():
    blocks = markdown_to_blocks("<!-- Slide number: 1 -->\n# One\n\ntext\n\n<!-- Slide number: 2 -->\n# Two")
    assert blocks[0].page_numbers == [1] and blocks[-1].page_numbers == [2]


# ------------------------------------------------------------------ tokenizer
def test_token_counting_consistent():
    tok = get_tokenizer("cl100k_base")
    assert count_tokens(tok, "") == 0 and count_tokens(tok, "hello world") == len(tok.encode("hello world")) > 0
    assert tok.decode(tok.encode("round trip text")) == "round trip text"


def test_invalid_tokenizer_rejected():
    with pytest.raises(TokenizerError):
        validate_tokenizer_name("not-a-tokenizer")


def test_special_token_strings_are_plain_text():
    tok = get_tokenizer("cl100k_base")
    assert count_tokens(tok, "<|endoftext|>") >= 1  # must not raise


# ------------------------------------------------------------------ options validation
@pytest.mark.parametrize("kw", [{"chunk_overlap": -1}, {"chunk_size": 64, "chunk_overlap": 64}, {"chunk_size": 64, "chunk_overlap": 100},
                                {"formats": []}, {"unknown": 1}, {"chunk_strategy": "semantic"}])
def test_invalid_options_rejected(kw):
    with pytest.raises(Exception):
        ConversionOptions(**kw)


def test_formats_deduplicated_in_stable_order():
    assert ConversionOptions(formats=["jsonl", "markdown", "jsonl"]).formats == ["markdown", "jsonl"]


# ------------------------------------------------------------------ chunking
def _big_doc():
    rnd = random.Random(7)
    words = ["alpha", "beta", "gamma", "international", "extraordinarily", "x", "日本語のテキスト" * 3]
    para = lambda n: " ".join(rnd.choice(words) for _ in range(n))  # noqa: E731
    md = ("# Intro\n\n" + para(300) + "\n\n## Background\n\n" + para(120) + "\n\n- a\n- b\n- c\n\n| h1 | h2 |\n|---|---|\n"
          + "\n".join(f"| r{i} | {para(5)} |" for i in range(80)) + "\n\n```py\n"
          + "\n".join(f"x{i} = {i}" for i in range(200)) + "\n```\n\n# Empty\n\n## Also empty\n\n# Last\n\nhttps://example.com/" + "a" * 400)
    return _doc(normalize_blocks(markdown_to_blocks(md)))


@pytest.mark.parametrize("strategy", ["structural", "fixed_token", "hybrid"])
@pytest.mark.parametrize("size,overlap", [(48, 0), (48, 12), (64, 16), (200, 40), (512, 64)])
def test_every_chunk_respects_token_limit(strategy, size, overlap):
    doc = _big_doc()
    tok = get_tokenizer("cl100k_base")
    chunks = chunk_document(doc, tok, size, overlap, strategy)
    assert chunks
    for c in chunks:
        assert 0 < c.token_count <= size
        assert c.token_count == len(tok.encode(c.content))


def test_chunking_is_deterministic_with_stable_ids():
    doc, tok = _big_doc(), get_tokenizer("cl100k_base")
    a = [c.to_dict() for c in chunk_document(doc, tok, 64, 16, "hybrid")]
    b = [c.to_dict() for c in chunk_document(doc, tok, 64, 16, "hybrid")]
    assert a == b and len({c["chunk_id"] for c in a}) == len(a)
    assert all(c["chunk_id"].startswith(str(doc.id)) for c in a)


def test_structural_zero_overlap_loses_no_words():
    doc, tok = _big_doc(), get_tokenizer("cl100k_base")
    joined = " ".join(c.content for c in chunk_document(doc, tok, 64, 0, "structural"))
    for b in doc.blocks:
        if b.type == "paragraph":
            for w in re.findall(r"[A-Za-z]+", b.text):
                if len(w) < 50:  # very long unbroken words are split by design; covered below
                    assert w in joined


def test_long_unbroken_token_is_split_without_losing_characters():
    tok = get_tokenizer("cl100k_base")
    content = "a" * 4096  # remains longer than 64 tokens with real cl100k_base
    doc = _doc([_blk(1, "paragraph", content)])  # no heading, so chunks carry no prefix
    chunks = chunk_document(doc, tok, 64, 0, "structural")
    assert len(chunks) > 1 and all(c.token_count <= 64 for c in chunks)
    assert "".join(c.content for c in chunks) == content


def test_no_text_lost_fixed_token_zero_overlap():
    tok = get_tokenizer("cl100k_base")
    text = " ".join(f"word{i}" for i in range(500))
    doc = _doc([_blk(1, "paragraph", text)])
    chunks = chunk_document(doc, tok, 40, 0, "fixed_token")
    assert "".join(c.content for c in chunks) == text


def test_overlap_repeats_tail_but_makes_progress():
    tok = get_tokenizer("cl100k_base")
    text = " ".join(f"w{i}" for i in range(300))
    chunks = chunk_document(_doc([_blk(1, "paragraph", text)]), tok, 50, 20, "fixed_token")
    assert len(chunks) > 3
    for a, b in zip(chunks, chunks[1:]):
        assert set(a.content.split()) & set(b.content.split())  # overlap present
    assert chunks[-1].content.endswith("w299")


def test_heading_context_included_and_counted():
    tok = get_tokenizer("cl100k_base")
    doc = _doc(normalize_blocks(markdown_to_blocks("# Alpha\n\n## Beta\n\n" + "word " * 200)))
    chunks = chunk_document(doc, tok, 64, 8, "hybrid")
    assert all(c.content.startswith("[Alpha > Beta]") for c in chunks)
    assert all(c.token_count <= 64 for c in chunks)
    assert chunks[0].section_path == ["Alpha", "Beta"]


def test_headings_without_body_are_not_lost():
    tok = get_tokenizer("cl100k_base")
    doc = _doc(normalize_blocks(markdown_to_blocks("# Only Heading\n\n# Next\n\ntext")))
    joined = "\n".join(c.content for c in chunk_document(doc, tok, 64, 0, "structural"))
    assert "Only Heading" in joined


def test_table_split_keeps_row_boundaries_and_repeats_header():
    tok = get_tokenizer("cl100k_base")
    rows = "\n".join(f"| row{i} | value number {i} |" for i in range(60))
    doc = _doc(normalize_blocks(markdown_to_blocks(f"| name | value |\n|---|---|\n{rows}")))
    chunks = chunk_document(doc, tok, 80, 0, "structural")
    assert len(chunks) > 2
    for c in chunks:
        assert "| name | value |" in c.content and c.token_count <= 80
        for line in c.content.split("\n"):
            assert line.startswith("|")  # never cut mid-row
    all_rows = "\n".join(c.content for c in chunks)
    assert all(f"| row{i} |" in all_rows for i in range(60))


def test_code_block_split_stays_fenced():
    tok = get_tokenizer("cl100k_base")
    code = "\n".join(f"line_{i} = {i}" for i in range(150))
    doc = _doc(normalize_blocks(markdown_to_blocks(f"```py\n{code}\n```")))
    chunks = chunk_document(doc, tok, 60, 0, "structural")
    assert len(chunks) > 2
    for c in chunks:
        assert c.content.startswith("```py\n") and c.content.rstrip().endswith("```") and c.token_count <= 60


def test_unbroken_text_without_spaces_is_split_by_characters():
    tok = get_tokenizer("cl100k_base")
    doc = _doc([_blk(1, "paragraph", "日本語" * 400)])
    chunks = chunk_document(doc, tok, 32, 0, "fixed_token")
    assert all(c.token_count <= 32 for c in chunks)
    assert "".join(c.content for c in chunks) == "日本語" * 400


def test_page_numbers_and_block_ids_preserved():
    tok = get_tokenizer("cl100k_base")
    doc = _doc([_blk(1, "paragraph", "page one text", page_numbers=[1]), _blk(2, "paragraph", "page two text", page_numbers=[2])])
    c = chunk_document(doc, tok, 100, 0, "structural")[0]
    assert c.page_numbers == [1, 2] and c.block_ids == ["b1", "b2"]


def test_chunk_size_too_small_fails_cleanly_not_loops():
    tok = get_tokenizer("cl100k_base")
    doc = _doc(normalize_blocks(markdown_to_blocks("# " + "Very long heading title " * 10 + "\n\nbody text here")))
    try:
        chunks = chunk_document(doc, tok, 8, 0, "structural")
        assert all(c.token_count <= 8 for c in chunks)
    except ChunkingError:
        pass


def test_invalid_overlap_rejected():
    tok = get_tokenizer("cl100k_base")
    with pytest.raises(ChunkingError):
        chunk_document(_doc([_blk(1, "paragraph", "x")]), tok, 10, 10, "hybrid")


def test_document_token_count_is_not_double_counted():
    from app.pipelines.convert import run_conversion, Limits
    import tempfile
    from pathlib import Path

    d = Path(tempfile.mkdtemp())
    p = fx.make_txt(d / "a.txt")
    out = run_conversion(source=p, out_dir=d / "o", document_id=uuid.uuid4(), filename="a.txt", mime_type="text/plain",
                         fmt="txt", options=ConversionOptions(chunk_size=32, chunk_overlap=16), limits=Limits())
    tok = get_tokenizer("cl100k_base")
    assert out.token_count == sum(count_tokens(tok, t) for t in p.read_text().strip().split("\n\n"))


# ------------------------------------------------------------------ exporters
def test_exporters_produce_valid_outputs():
    tok = get_tokenizer("cl100k_base")
    doc = _doc(normalize_blocks(markdown_to_blocks("# T\n\nhello <script>alert(1)</script> world\n\n- a\n- b\n\n```\ncode\n```")))
    md = to_markdown(doc)
    assert md.startswith("# T") and "\\<script" in md
    assert not re.search(r"(?<!\\)<script", md)  # every tag opener is escaped, so it renders as text
    assert "- a" in to_plain_text(doc)
    assert CanonicalDocument.model_validate_json(to_json(doc)).schema_version == "1.0"
    for line in to_jsonl(chunk_document(doc, tok, 64, 0, "hybrid")).splitlines():
        row = json.loads(line)
        assert set(row) == {"chunk_id", "document_id", "index", "content", "token_count", "metadata"}
        assert set(row["metadata"]) == {"source", "page_numbers", "section_path", "block_ids"}


def test_artifacts_are_utf8(tmp_path):
    from app.pipelines.export import write_artifact

    af = write_artifact(tmp_path, "txt", "naïve 日本語 ✓\n")
    assert af.path.read_bytes().decode("utf-8") == "naïve 日本語 ✓\n"


# ------------------------------------------------------------------ job state machine
def test_state_transitions_match_spec():
    assert ALLOWED_TRANSITIONS == {"queued": {"processing", "cancelled"}, "processing": {"completed", "failed", "queued", "cancelled"},
                                   "failed": {"queued"}, "completed": set(), "cancelled": set()}
    assert_transition("queued", "processing")
    for old, new in [("completed", "queued"), ("cancelled", "queued"), ("queued", "completed"), ("failed", "processing")]:
        with pytest.raises(ValueError):
            assert_transition(old, new)


def test_backoff_is_exponential_and_capped():
    assert [backoff_seconds(n, 10) for n in (1, 2, 3, 4)] == [10, 20, 40, 80]
    assert backoff_seconds(30, 10) == 3600


# ------------------------------------------------------------------ API keys
def test_api_key_generation_and_hashing():
    full, prefix, digest = generate_api_key()
    assert full.startswith("ing_") and parse_api_key(full) == prefix and digest == hash_api_key(full)
    assert full not in digest and len(digest) == 64
    keys = {generate_api_key()[0] for _ in range(200)}
    assert len(keys) == 200


@pytest.mark.parametrize("bad", ["", "ing_", "ing__x", "abc_def_ghi", "ing_onlyprefix"])
def test_malformed_api_keys_do_not_parse(bad):
    assert parse_api_key(bad) is None
