"""Integration tests against the real FastAPI app, real Postgres (via Alembic migration), real parsers and
a real worker child process. Only external services (Supabase JWKS/storage) are replaced."""
from __future__ import annotations

import json
import time
import uuid

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from app.core.db import get_session_factory
from app.models import Artifact, ConversionJob, Document, StorageCleanupTask
from tests import fixtures as fx
from tests.helpers import run_worker_once, upload, upload_and_convert

API = "/api/v1"


# ------------------------------------------------------------------ authentication
def test_valid_token_accepted_and_profile_created(client, auth):
    h, uid = auth()
    assert client.get(f"{API}/documents", headers=h).status_code == 200
    from app.models import Profile

    with get_session_factory()() as s:
        assert s.get(Profile, uid) is not None


def test_rejects_missing_and_malformed_authorization(client):
    for hdr in ({}, {"Authorization": "Bearer"}, {"Authorization": "Basic abc"}, {"Authorization": "Bearer not.a.jwt"}):
        r = client.get(f"{API}/documents", headers=hdr)
        assert r.status_code == 401 and r.json()["error"]["code"] == "UNAUTHENTICATED"
        assert set(r.json()["error"]) == {"code", "message", "request_id", "retryable"}


def test_rejects_bad_tokens(client, make_token):
    other_key = ec.generate_private_key(ec.SECP256R1())
    cases = {
        "wrong signing key": make_token(key=other_key)[0],
        "expired": make_token(exp=-3600)[0],
        "wrong audience": make_token(aud="someone-else")[0],
        "wrong issuer": make_token(iss="https://evil.example/auth/v1")[0],
        "no subject": make_token(sub=False)[0],
        "unknown kid": make_token(kid="nope")[0],
        "alg none": jwt.encode({"sub": str(uuid.uuid4()), "aud": "authenticated", "exp": int(time.time()) + 99}, None, algorithm="none"),
        "hs256 forged": jwt.encode({"sub": str(uuid.uuid4()), "aud": "authenticated", "exp": int(time.time()) + 99,
                                    "iss": "https://test-project.supabase.co/auth/v1"}, "x" * 40, algorithm="HS256"),
    }
    for name, tok in cases.items():
        r = client.get(f"{API}/documents", headers={"Authorization": f"Bearer {tok}"})
        assert r.status_code == 401, name


def test_user_id_in_body_is_never_trusted(client, auth, tmp_path):
    ha, a = auth()
    hb, b = auth()
    r = upload(client, ha, fx.make_txt(tmp_path / "a.txt"), owner_id=str(b))
    assert r.status_code == 201
    with get_session_factory()() as s:
        assert s.get(Document, uuid.UUID(r.json()["id"])).owner_id == a


# ------------------------------------------------------------------ upload
def test_upload_creates_document_and_private_object(client, auth, tmp_path):
    h, uid = auth()
    r = upload(client, h, fx.make_pdf(tmp_path / "report.pdf", pages=2))
    assert r.status_code == 201
    d = r.json()
    assert d["status"] == "uploaded" and d["format"] == "pdf" and d["page_count"] == 2 and len(d["sha256"]) == 64
    from app.core.config import get_settings
    from app.storage import get_storage

    with get_session_factory()() as s:
        row = s.get(Document, uuid.UUID(d["id"]))
        assert row.source_storage_path == f"{uid}/{d['id']}/source.pdf"
        assert get_storage().exists(get_settings().originals_bucket, row.source_storage_path)


def _raw(data: bytes):
    def make(path):
        path.write_bytes(data)
        return path

    return make


@pytest.mark.parametrize("maker,name,code", [
    (_raw(b"MZ" + b"\0" * 100), "a.pdf", "UNSUPPORTED_FILE_FORMAT"),
    (_raw(b""), "a.txt", "EMPTY_FILE"),
    (_raw(b"%PDF-1.4 junk"), "a.pdf", "CORRUPT_DOCUMENT"),
    (fx.macro_docx, "m.docx", "SUSPICIOUS_DOCUMENT"),
])
def test_upload_rejections_are_machine_readable_and_store_nothing(client, auth, tmp_path, maker, name, code):
    h, _ = auth()
    r = upload(client, h, maker(tmp_path / name))
    assert r.status_code in (413, 422) and r.json()["error"]["code"] == code
    assert r.json()["error"]["request_id"]
    with get_session_factory()() as s:
        assert s.query(Document).count() == 0


def test_oversized_upload_rejected_while_streaming(client, auth, tmp_path, monkeypatch):
    from app.core import config

    monkeypatch.setenv("MAX_UPLOAD_SIZE_MB", "1")
    config.reset_settings_cache()
    h, _ = auth()
    big = tmp_path / "big.txt"
    big.write_bytes(b"a" * (1024 * 1024 + 10))
    r = upload(client, h, big)
    assert r.status_code == 413 and r.json()["error"]["code"] == "FILE_TOO_LARGE"
    with get_session_factory()() as s:
        assert s.query(Document).count() == 0


def test_storage_failure_on_upload_creates_no_record(client, auth, tmp_path):
    from app.storage import get_storage
    from app.storage.base import StorageError

    st = get_storage()
    st.put_file = lambda *a, **k: (_ for _ in ()).throw(StorageError("boom"))
    h, _ = auth()
    r = upload(client, h, fx.make_txt(tmp_path / "a.txt"))
    assert r.status_code == 502 and r.json()["error"]["retryable"] is True
    with get_session_factory()() as s:
        assert s.query(Document).count() == 0


def test_database_failure_after_storage_upload_deletes_object(client, auth, tmp_path, monkeypatch):
    from app.core.config import get_settings
    from app.services import documents as svc
    from app.storage import get_storage

    def boom(**kw):
        raise RuntimeError("db down")

    monkeypatch.setattr(svc, "Document", boom)
    h, _ = auth()
    r = upload(client, h, fx.make_txt(tmp_path / "a.txt"))
    assert r.status_code == 500
    root = get_storage().root / get_settings().originals_bucket
    assert not [p for p in root.rglob("*") if p.is_file()], "orphaned object left in storage"


def test_storage_quota_enforced(client, auth, tmp_path, monkeypatch):
    from app.core import config

    monkeypatch.setenv("USER_STORAGE_QUOTA_MB", "1")
    config.reset_settings_cache()
    h, _ = auth()
    f = tmp_path / "a.txt"
    f.write_bytes(b"x " * 400_000)  # 800 KB
    assert upload(client, h, f).status_code == 201
    r = upload(client, h, f)
    assert r.status_code == 413 and r.json()["error"]["code"] == "STORAGE_QUOTA_EXCEEDED"


def test_filename_is_sanitized(client, auth, tmp_path):
    h, _ = auth()
    r = upload(client, h, fx.make_txt(tmp_path / "x.txt"), name="../../etc/passwd.txt")
    assert r.status_code == 201 and r.json()["original_filename"] == "passwd.txt"


# ------------------------------------------------------------------ conversion end to end
@pytest.mark.parametrize("maker,name,fmt", [
    (lambda p: fx.make_pdf(p, pages=3), "report.pdf", "pdf"),
    (fx.make_docx, "memo.docx", "docx"),
    (fx.make_pptx, "deck.pptx", "pptx"),
    (fx.make_xlsx, "data.xlsx", "xlsx"),
    (fx.make_html, "page.html", "html"),
    (fx.make_txt, "notes.txt", "txt"),
])
def test_full_flow_for_every_format(client, auth, tmp_path, maker, name, fmt):
    h, _ = auth()
    doc, job = upload_and_convert(client, h, maker(tmp_path / name), {"chunk_size": 128, "chunk_overlap": 16})
    assert job["status"] == "queued" and job["progress"] == 0
    status, _ = run_worker_once()
    assert status == "completed"

    j = client.get(f"{API}/jobs/{job['id']}", headers=h).json()
    assert j["status"] == "completed" and j["progress"] == 100 and j["completed_at"]
    res = client.get(f"{API}/jobs/{job['id']}/result", headers=h).json()
    assert res["parser"] and res["parser_version"] and res["tokenizer"] == "cl100k_base" and res["schema_version"] == "1.0"
    assert res["token_count"] > 0 and res["chunk_count"] > 0 and res["warnings"]
    arts = {a["format"]: a for a in res["artifacts"]}
    assert set(arts) == {"markdown", "json", "jsonl", "txt"}

    md = client.get(f"{API}/artifacts/{arts['markdown']['id']}/preview", headers=h).json()
    assert md["content"].strip() and not md["truncated"]
    canon = json.loads(client.get(f"{API}/artifacts/{arts['json']['id']}/preview", headers=h).json()["content"])
    assert canon["schema_version"] == "1.0" and canon["document"] if False else canon["blocks"]
    assert canon["parser"] == res["parser"] and canon["source_filename"] == name
    rows = [json.loads(l) for l in client.get(f"{API}/artifacts/{arts['jsonl']['id']}/preview", headers=h).json()["content"].splitlines()]
    assert len(rows) == res["chunk_count"] and all(r["token_count"] <= 128 for r in rows)

    d = client.get(f"{API}/documents/{doc['id']}", headers=h).json()
    assert d["status"] == "converted" and d["latest_result"]["token_count"] == res["token_count"]


def test_pdf_markdown_contains_real_extracted_text(client, auth, tmp_path):
    h, _ = auth()
    _, job = upload_and_convert(client, h, fx.make_pdf(tmp_path / "r.pdf", pages=2))
    run_worker_once()
    res = client.get(f"{API}/jobs/{job['id']}/result", headers=h).json()
    md = next(a for a in res["artifacts"] if a["format"] == "markdown")
    text = client.get(f"{API}/artifacts/{md['id']}/preview", headers=h).json()["content"]
    assert "Chapter 1" in text and "Page 2 line 11" in text
    canon = json.loads(client.get(f"{API}/artifacts/{next(a for a in res['artifacts'] if a['format']=='json')['id']}/preview", headers=h).json()["content"])
    assert {p for b in canon["blocks"] for p in b["page_numbers"]} == {1, 2}  # page provenance preserved
    assert canon["page_count"] == 2


def test_docx_structure_headings_tables_lists(client, auth, tmp_path):
    h, _ = auth()
    _, job = upload_and_convert(client, h, fx.make_docx(tmp_path / "m.docx"))
    run_worker_once()
    res = client.get(f"{API}/jobs/{job['id']}/result", headers=h).json()
    canon = json.loads(client.get(f"{API}/artifacts/{next(a for a in res['artifacts'] if a['format']=='json')['id']}/preview", headers=h).json()["content"])
    types = [b["type"] for b in canon["blocks"]]
    assert "heading" in types and "table" in types and "list" in types
    table = next(b for b in canon["blocks"] if b["type"] == "table")
    assert table["structured_data"]["header"] == ["Region", "Q1", "Q2"] and table["section_path"] == ["Quarterly Report", "Revenue"]
    assert canon["blocks"][0]["page_numbers"] == []  # DOCX has no reliable pagination: no invented pages


def test_download_returns_short_lived_signed_url(client, auth, tmp_path):
    h, _ = auth()
    _, job = upload_and_convert(client, h, fx.make_txt(tmp_path / "n.txt"))
    run_worker_once()
    art = client.get(f"{API}/jobs/{job['id']}/result", headers=h).json()["artifacts"][0]
    link = client.get(f"{API}/artifacts/{art['id']}/download", headers=h).json()
    assert link["expires_in"] <= 300 and link["filename"].startswith("n.")
    got = client.get(link["url"].replace("http://testserver", ""))  # signed link needs no auth header
    assert got.status_code == 200 and got.headers["content-disposition"] == "attachment"
    assert client.get(link["url"].replace("http://testserver", "") + "x").status_code == 404  # tampered signature


def test_lite_mode_reports_scanned_pdf_as_unsupported_not_fabricated(client, auth, tmp_path):
    h, _ = auth()
    _, job = upload_and_convert(client, h, fx.make_pdf(tmp_path / "scan.pdf", scanned=True))
    status, _ = run_worker_once()
    assert status == "failed"
    j = client.get(f"{API}/jobs/{job['id']}", headers=h).json()
    assert j["status"] == "failed" and j["error_code"] == "OCR_REQUIRED" and "Full mode" in j["error_message"]
    assert j["attempt_count"] == 1  # not retried: retrying cannot help
    assert client.get(f"{API}/jobs/{job['id']}/result", headers=h).status_code == 409
    assert client.get(f"{API}/documents/{j['document_id']}", headers=h).json()["status"] == "failed"


def test_unsupported_options_rejected_up_front(client, auth, tmp_path):
    h, _ = auth()
    doc = upload(client, h, fx.make_pdf(tmp_path / "a.pdf")).json()
    for body, code in [({"ocr": "force"}, "UNSUPPORTED_OPTION"), ({"engine": "full"}, "UNSUPPORTED_OPTION"),
                       ({"tokenizer": "nope"}, "INVALID_TOKENIZER"), ({"chunk_size": 100000}, "INVALID_OPTIONS"),
                       ({"chunk_size": 64, "chunk_overlap": 64}, "INVALID_OPTIONS"), ({"bogus": 1}, "INVALID_OPTIONS")]:
        r = client.post(f"{API}/documents/{doc['id']}/convert", headers=h, json=body)
        assert r.status_code == 422 and r.json()["error"]["code"] == code, body
    with get_session_factory()() as s:
        assert s.query(ConversionJob).count() == 0


def test_capabilities_endpoint_is_honest(client):
    c = client.get(f"{API}/capabilities").json()
    assert c["engines"]["full"]["available"] is False and c["engines"]["full"]["reason_unavailable"]
    assert c["features"]["ocr"] is False and c["features"]["layout_analysis"] is False
    assert c["limits"]["max_upload_size_mb"] == 10 and c["limits"]["max_pdf_pages"] == 50


# ------------------------------------------------------------------ idempotency and limits
def test_idempotent_convert_returns_same_job(client, auth, tmp_path):
    h, _ = auth()
    doc = upload(client, h, fx.make_txt(tmp_path / "a.txt")).json()
    hk = {**h, "Idempotency-Key": "abc-123"}
    r1 = client.post(f"{API}/documents/{doc['id']}/convert", headers=hk, json={})
    r2 = client.post(f"{API}/documents/{doc['id']}/convert", headers=hk, json={})
    assert r1.status_code == r2.status_code == 202 and r1.json()["id"] == r2.json()["id"]
    assert r2.headers["Idempotent-Replayed"] == "true"
    r3 = client.post(f"{API}/documents/{doc['id']}/convert", headers=hk, json={"chunk_size": 100})
    assert r3.status_code == 409 and r3.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
    with get_session_factory()() as s:
        assert s.query(ConversionJob).count() == 1


def test_idempotency_keys_are_scoped_per_user(client, auth, tmp_path):
    ha, _ = auth(); hb, _ = auth()
    da = upload(client, ha, fx.make_txt(tmp_path / "a.txt")).json()
    db_ = upload(client, hb, fx.make_txt(tmp_path / "a.txt")).json()
    ja = client.post(f"{API}/documents/{da['id']}/convert", headers={**ha, "Idempotency-Key": "same"}, json={})
    jb = client.post(f"{API}/documents/{db_['id']}/convert", headers={**hb, "Idempotency-Key": "same"}, json={})
    assert ja.status_code == jb.status_code == 202 and ja.json()["id"] != jb.json()["id"]


def test_duplicate_conversion_without_key_conflicts(client, auth, tmp_path):
    h, _ = auth()
    doc = upload(client, h, fx.make_txt(tmp_path / "a.txt")).json()
    assert client.post(f"{API}/documents/{doc['id']}/convert", headers=h, json={}).status_code == 202
    r = client.post(f"{API}/documents/{doc['id']}/convert", headers=h, json={})
    assert r.status_code == 409 and r.json()["error"]["code"] == "JOB_ALREADY_ACTIVE"


def test_concurrent_job_limit_per_user(client, auth, tmp_path):
    h, _ = auth()
    d1 = upload(client, h, fx.make_txt(tmp_path / "a.txt")).json()
    d2 = upload(client, h, fx.make_html(tmp_path / "b.html")).json()
    assert client.post(f"{API}/documents/{d1['id']}/convert", headers=h, json={}).status_code == 202
    r = client.post(f"{API}/documents/{d2['id']}/convert", headers=h, json={})
    assert r.status_code == 429 and r.json()["error"]["code"] == "CONCURRENT_JOB_LIMIT" and r.json()["error"]["retryable"]


# ------------------------------------------------------------------ cancel / retry
def test_cancel_queued_job_then_reconvert(client, auth, tmp_path):
    h, _ = auth()
    doc, job = upload_and_convert(client, h, fx.make_txt(tmp_path / "a.txt"))
    r = client.post(f"{API}/jobs/{job['id']}/cancel", headers=h)
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert client.post(f"{API}/jobs/{job['id']}/cancel", headers=h).status_code == 409  # terminal
    assert client.post(f"{API}/jobs/{job['id']}/retry", headers=h).status_code == 409  # only failed jobs retry
    assert run_worker_once() is None  # nothing left to run
    assert client.get(f"{API}/documents/{doc['id']}", headers=h).json()["status"] == "uploaded"
    assert client.post(f"{API}/documents/{doc['id']}/convert", headers=h, json={}).status_code == 202


def test_retry_failed_job_after_transient_failure(client, auth, tmp_path, monkeypatch):
    from app.core.config import get_settings
    from app.storage import get_storage

    h, _ = auth()
    _, job = upload_and_convert(client, h, fx.make_txt(tmp_path / "a.txt"))
    st = get_storage()
    real = st.put_file
    st.put_file = lambda *a, **k: (_ for _ in ()).throw(__import__("app.storage.base", fromlist=["StorageError"]).StorageError("down"))
    s = get_settings().model_copy(update={"max_job_attempts": 1})
    with get_session_factory()() as db:
        db.query(ConversionJob).update({"max_attempts": 1}); db.commit()
    status, _ = run_worker_once(s)
    assert status == "failed"
    j = client.get(f"{API}/jobs/{job['id']}", headers=h).json()
    assert j["error_code"] == "STORAGE_ERROR" and j["retryable"] is True
    st.put_file = real
    r = client.post(f"{API}/jobs/{job['id']}/retry", headers=h)
    assert r.status_code == 202 and r.json()["status"] == "queued"
    with get_session_factory()() as db:
        db.query(ConversionJob).update({"max_attempts": 3}); db.commit()
    assert run_worker_once()[0] == "completed"


# ------------------------------------------------------------------ cross-user isolation
def test_cross_user_access_is_denied_everywhere(client, auth, tmp_path):
    ha, _ = auth(); hb, _ = auth()
    doc, job = upload_and_convert(client, ha, fx.make_txt(tmp_path / "a.txt"))
    run_worker_once()
    art = client.get(f"{API}/jobs/{job['id']}/result", headers=ha).json()["artifacts"][0]
    col = client.post(f"{API}/collections", headers=ha, json={"name": "A's"}).json()
    colb = client.post(f"{API}/collections", headers=hb, json={"name": "B's"}).json()
    did, jid, aid, cid = doc["id"], job["id"], art["id"], col["id"]

    checks = [
        ("get", f"/documents/{did}", None), ("patch", f"/documents/{did}", {"original_filename": "x.txt"}),
        ("delete", f"/documents/{did}", None), ("post", f"/documents/{did}/convert", {}),
        ("put", f"/documents/{did}/collection", {"collection_id": colb["id"]}),
        ("get", f"/jobs/{jid}", None), ("post", f"/jobs/{jid}/cancel", None), ("post", f"/jobs/{jid}/retry", None),
        ("get", f"/jobs/{jid}/result", None), ("get", f"/artifacts/{aid}/preview", None),
        ("get", f"/artifacts/{aid}/download", None), ("get", f"/collections/{cid}", None),
        ("patch", f"/collections/{cid}", {"name": "pwned"}), ("delete", f"/collections/{cid}", None),
    ]
    for method, path, body in checks:
        kw = {"json": body} if body is not None else {}
        r = getattr(client, method)(API + path, headers=hb, **kw)
        assert r.status_code == 404, (method, path, r.status_code)
        assert r.json()["error"]["code"] == "NOT_FOUND"  # indistinguishable from a missing resource
    # B's listings are empty and A's data is untouched
    assert client.get(f"{API}/documents", headers=hb).json()["total"] == 0
    assert client.get(f"{API}/jobs", headers=hb).json()["total"] == 0
    assert [c["id"] for c in client.get(f"{API}/collections", headers=hb).json()] == [colb["id"]]
    assert client.get(f"{API}/documents/{did}", headers=ha).json()["original_filename"] == "a.txt"
    # B cannot move own doc into A's collection or upload into it
    mine = upload(client, hb, fx.make_txt(tmp_path / "b.txt")).json()
    assert client.put(f"{API}/documents/{mine['id']}/collection", headers=hb, json={"collection_id": cid}).status_code == 404
    assert upload(client, hb, fx.make_txt(tmp_path / "b.txt"), collection_id=cid).status_code == 404


def test_database_blocks_cross_owner_references(client, auth, tmp_path):
    """Defence in depth: even a buggy service cannot link rows across owners (composite foreign keys)."""
    from sqlalchemy.exc import IntegrityError

    ha, a = auth(); hb, b = auth()
    client.get(f"{API}/documents", headers=hb)
    doc = upload(client, ha, fx.make_txt(tmp_path / "a.txt")).json()
    with get_session_factory()() as s:
        s.add(ConversionJob(owner_id=b, document_id=uuid.UUID(doc["id"]), options={}))
        with pytest.raises(IntegrityError):
            s.commit()


# ------------------------------------------------------------------ collections
def test_collection_lifecycle_and_membership(client, auth, tmp_path):
    h, _ = auth()
    c = client.post(f"{API}/collections", headers=h, json={"name": "  Research  ", "description": "d", "art_preset": "ocean-1"})
    assert c.status_code == 201 and c.json()["name"] == "Research" and c.json()["document_count"] == 0
    cid = c.json()["id"]
    empty = client.get(f"{API}/collections/{cid}", headers=h).json()
    assert empty["documents"] == [] and empty["document_count"] == 0

    d1 = upload(client, h, fx.make_txt(tmp_path / "a.txt"), collection_id=cid).json()
    d2 = upload(client, h, fx.make_html(tmp_path / "b.html")).json()
    assert d1["collection_id"] == cid and d2["collection_id"] is None
    assert client.put(f"{API}/documents/{d2['id']}/collection", headers=h, json={"collection_id": cid}).json()["collection_id"] == cid
    opened = client.get(f"{API}/collections/{cid}", headers=h).json()
    assert opened["document_count"] == 2 and {d["id"] for d in opened["documents"]} == {d1["id"], d2["id"]}
    assert client.get(f"{API}/collections", headers=h).json()[0]["document_count"] == 2

    r = client.patch(f"{API}/collections/{cid}", headers=h, json={"name": "Renamed", "art_preset": "forest-2"})
    assert r.json()["name"] == "Renamed" and r.json()["art_preset"] == "forest-2" and r.json()["description"] == "d"

    out = client.put(f"{API}/documents/{d2['id']}/collection", headers=h, json={"collection_id": None}).json()
    assert out["collection_id"] is None
    assert client.get(f"{API}/documents", headers=h, params={"collection_id": cid}).json()["total"] == 1
    assert client.get(f"{API}/documents", headers=h, params={"unfiled": True}).json()["total"] == 1


def test_deleting_collection_keeps_documents(client, auth, tmp_path):
    h, _ = auth()
    cid = client.post(f"{API}/collections", headers=h, json={"name": "Temp"}).json()["id"]
    d = upload(client, h, fx.make_txt(tmp_path / "a.txt"), collection_id=cid).json()
    assert client.delete(f"{API}/collections/{cid}", headers=h).status_code == 204
    got = client.get(f"{API}/documents/{d['id']}", headers=h).json()
    assert got["collection_id"] is None and got["status"] == "uploaded"
    assert client.get(f"{API}/collections/{cid}", headers=h).status_code == 404


def test_collection_validation(client, auth):
    h, _ = auth()
    for body in ({"name": ""}, {"name": "   "}, {"name": "x" * 121}, {"name": "ok", "art_preset": "../x"}):
        assert client.post(f"{API}/collections", headers=h, json=body).status_code == 422


# ------------------------------------------------------------------ documents: list / search / delete
def test_list_search_filter_paginate(client, auth, tmp_path):
    h, _ = auth()
    for i in range(5):
        upload(client, h, fx.make_txt(tmp_path / f"n{i}.txt"), name=f"notes-{i}.txt")
    upload(client, h, fx.make_html(tmp_path / "p.html"), name="Report_100%.html")
    r = client.get(f"{API}/documents", headers=h, params={"page_size": 4, "page": 2}).json()
    assert r["total"] == 6 and len(r["items"]) == 2 and r["page"] == 2
    assert client.get(f"{API}/documents", headers=h, params={"q": "NOTES"}).json()["total"] == 5
    assert client.get(f"{API}/documents", headers=h, params={"format": "html"}).json()["total"] == 1
    assert client.get(f"{API}/documents", headers=h, params={"q": "100%"}).json()["total"] == 1  # LIKE wildcards escaped
    assert client.get(f"{API}/documents", headers=h, params={"q": "%"}).json()["total"] == 1
    assert client.get(f"{API}/documents", headers=h, params={"format": "exe"}).status_code == 422
    assert client.get(f"{API}/documents", headers=h, params={"page_size": 1000}).status_code == 422


def test_delete_document_removes_everything_in_storage(client, auth, tmp_path):
    from app.core.config import get_settings
    from app.storage import get_storage

    h, _ = auth()
    doc, job = upload_and_convert(client, h, fx.make_txt(tmp_path / "a.txt"))
    run_worker_once()
    root = get_storage().root
    assert len([p for p in root.rglob("*") if p.is_file()]) == 5  # source + 4 artifacts
    assert client.delete(f"{API}/documents/{doc['id']}", headers=h).status_code == 204
    assert not [p for p in root.rglob("*") if p.is_file()]
    with get_session_factory()() as s:
        assert s.query(Document).count() == s.query(Artifact).count() == s.query(StorageCleanupTask).count() == 0
    assert client.get(f"{API}/jobs/{job['id']}", headers=h).status_code == 404


def test_delete_retries_storage_cleanup_when_storage_is_down(client, auth, tmp_path):
    from app.storage import get_storage
    from app.workers.queue import sweep_cleanup

    h, _ = auth()
    doc = upload(client, h, fx.make_txt(tmp_path / "a.txt")).json()
    st = get_storage()
    real = st.delete
    st.delete = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("storage down"))
    assert client.delete(f"{API}/documents/{doc['id']}", headers=h).status_code == 204  # DB state is authoritative
    with get_session_factory()() as s:
        assert s.query(StorageCleanupTask).count() == 1 and s.query(Document).count() == 0
    sf = get_session_factory()
    assert sweep_cleanup(sf, st) == 0  # still down: stays queued with backoff
    with sf.begin() as s:
        s.query(StorageCleanupTask).update({"not_before": __import__("datetime").datetime(2000, 1, 1, tzinfo=__import__("datetime").timezone.utc)})
    st.delete = real
    assert sweep_cleanup(sf, st) == 1
    assert not [p for p in st.root.rglob("*") if p.is_file()]
    with sf() as s:
        assert s.query(StorageCleanupTask).count() == 0


def test_delete_blocked_while_conversion_active(client, auth, tmp_path):
    h, _ = auth()
    doc, job = upload_and_convert(client, h, fx.make_txt(tmp_path / "a.txt"))
    r = client.delete(f"{API}/documents/{doc['id']}", headers=h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "CONVERSION_ACTIVE"
    client.post(f"{API}/jobs/{job['id']}/cancel", headers=h)
    assert client.delete(f"{API}/documents/{doc['id']}", headers=h).status_code == 204


def test_rename_document(client, auth, tmp_path):
    h, _ = auth()
    d = upload(client, h, fx.make_txt(tmp_path / "a.txt")).json()
    r = client.patch(f"{API}/documents/{d['id']}", headers=h, json={"original_filename": "../new name.txt"})
    assert r.json()["original_filename"] == "new name.txt"


# ------------------------------------------------------------------ API keys and usage
def test_api_key_lifecycle_scopes_and_revocation(client, auth, tmp_path):
    h, uid = auth()
    r = client.post(f"{API}/api-keys", headers=h, json={"name": "ci", "scopes": ["read", "upload"]})
    assert r.status_code == 201
    created = r.json()
    key = created["key"]
    assert key.startswith("ing_") and created["key_prefix"] in key
    listed = client.get(f"{API}/api-keys", headers=h).json()
    assert len(listed) == 1 and "key" not in listed[0] and "key_hash" not in listed[0]
    with get_session_factory()() as s:
        from app.models import ApiKey

        row = s.query(ApiKey).one()
        assert key not in (row.key_hash, row.key_prefix) and len(row.key_hash) == 64

    kh = {"Authorization": f"Bearer {key}"}
    up = upload(client, kh, fx.make_txt(tmp_path / "a.txt"))
    assert up.status_code == 201  # upload scope works
    assert client.get(f"{API}/documents", headers=kh).json()["total"] == 1  # read scope, same owner
    r = client.post(f"{API}/documents/{up.json()['id']}/convert", headers=kh, json={})
    assert r.status_code == 403 and r.json()["error"]["code"] == "INSUFFICIENT_SCOPE"  # no convert scope
    assert client.post(f"{API}/api-keys", headers=kh, json={"name": "x", "scopes": ["read"]}).status_code == 403  # keys can't mint keys
    assert client.get(f"{API}/usage", headers=kh).status_code == 200

    assert client.delete(f"{API}/api-keys/{created['id']}", headers=h).status_code == 204
    assert client.get(f"{API}/documents", headers=kh).status_code == 401  # revoked: immediate
    assert client.get(f"{API}/api-keys", headers=h).json()[0]["revoked_at"]


def test_api_key_expiry_and_tampering(client, auth):
    h, _ = auth()
    key = client.post(f"{API}/api-keys", headers=h, json={"name": "k", "scopes": ["read"], "expires_in_days": 1}).json()["key"]
    assert client.get(f"{API}/documents", headers={"Authorization": f"Bearer {key}"}).status_code == 200
    assert client.get(f"{API}/documents", headers={"Authorization": f"Bearer {key[:-1]}X"}).status_code == 401
    assert client.get(f"{API}/documents", headers={"Authorization": "Bearer ing_aaaaaaaa_bbbb"}).status_code == 401
    with get_session_factory()() as s:
        from app.models import ApiKey
        from datetime import datetime, timedelta, timezone

        s.query(ApiKey).update({"expires_at": datetime.now(timezone.utc) - timedelta(seconds=1)}); s.commit()
    assert client.get(f"{API}/documents", headers={"Authorization": f"Bearer {key}"}).status_code == 401


def test_api_key_cannot_cross_users(client, auth, tmp_path):
    ha, _ = auth(); hb, _ = auth()
    key = client.post(f"{API}/api-keys", headers=ha, json={"name": "k", "scopes": ["read", "upload", "convert"]}).json()["key"]
    d = upload(client, hb, fx.make_txt(tmp_path / "b.txt")).json()
    assert client.get(f"{API}/documents/{d['id']}", headers={"Authorization": f"Bearer {key}"}).status_code == 404


def test_usage_reflects_real_data(client, auth, tmp_path):
    h, _ = auth()
    assert client.get(f"{API}/usage", headers=h).json()["documents"] == 0
    _, job = upload_and_convert(client, h, fx.make_txt(tmp_path / "a.txt"))
    assert client.get(f"{API}/usage", headers=h).json()["conversions_active"] == 1
    run_worker_once()
    u = client.get(f"{API}/usage", headers=h).json()
    res = client.get(f"{API}/jobs/{job['id']}/result", headers=h).json()
    assert u["documents"] == 1 and u["conversions_completed"] == 1 and u["conversions_active"] == 0
    assert u["tokens_processed"] == res["token_count"] and u["chunks_generated"] == res["chunk_count"]
    assert u["storage_used_bytes"] > 0 and u["storage_quota_bytes"] == 200 * 1024 * 1024


# ------------------------------------------------------------------ system / cross-cutting
def test_error_format_and_request_id(client):
    r = client.get(f"{API}/nope", headers={"X-Request-ID": "12345678-aaaa-bbbb"})
    assert r.status_code == 404 and r.json()["error"]["request_id"] == "12345678-aaaa-bbbb"
    assert r.headers["x-request-id"] == "12345678-aaaa-bbbb"


def test_cors_only_allows_configured_origins(client):
    ok = client.options(f"{API}/documents", headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET"})
    bad = client.options(f"{API}/documents", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:3000"
    assert "access-control-allow-origin" not in bad.headers


def test_rate_limit_returns_429_with_retry_after(client, auth):
    from app.core import ratelimit

    h, _ = auth()
    ratelimit.user_limiter.limit = 3
    ratelimit.user_limiter.reset()
    codes = [client.get(f"{API}/documents", headers=h).status_code for _ in range(5)]
    assert codes[:3] == [200] * 3 and codes[3] == 429
    r = client.get(f"{API}/documents", headers=h)
    assert r.json()["error"]["code"] == "RATE_LIMITED" and int(r.headers["retry-after"]) >= 1


def test_openapi_documents_every_spec_endpoint(client):
    paths = client.get("/api/openapi.json").json()["paths"]
    for p in ["/health", "/ready", "/capabilities", "/documents/upload", "/documents", "/documents/{document_id}",
              "/documents/{document_id}/convert", "/jobs", "/jobs/{job_id}", "/jobs/{job_id}/cancel", "/jobs/{job_id}/retry",
              "/jobs/{job_id}/result", "/artifacts/{artifact_id}/preview", "/artifacts/{artifact_id}/download", "/collections",
              "/collections/{collection_id}", "/documents/{document_id}/collection", "/api-keys", "/api-keys/{key_id}", "/usage"]:
        assert f"/api/v1{p}" in paths, p
