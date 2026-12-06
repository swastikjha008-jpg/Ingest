"""Job queue, worker and failure-path tests. Conversions run in a real isolated child process."""
from __future__ import annotations

import glob
import json
import tempfile
import threading
import time
import uuid
import zipfile
from datetime import datetime, timedelta, timezone

import pytest

from app.core.config import get_settings
from app.core.db import get_session_factory
from app.models import Artifact, ConversionJob, ConversionResult, Document, StorageCleanupTask
from app.storage import get_storage
from app.workers import queue as q
from app.workers import runner
from app.workers.runner import process_job
from tests import fixtures as fx
from tests.helpers import run_worker_once, upload, upload_and_convert

API = "/api/v1"
PAST = datetime(2000, 1, 1, tzinfo=timezone.utc)


def _job_row(job_id):
    with get_session_factory()() as s:
        j = s.get(ConversionJob, uuid.UUID(str(job_id)))
        s.expunge(j)
        return j


def _converted_files():
    return [p for p in (get_storage().root / get_settings().converted_bucket).rglob("*") if p.is_file()] \
        if (get_storage().root / get_settings().converted_bucket).exists() else []


def _seed(client, auth, tmp_path, maker=fx.make_txt, name="a.txt", options=None):
    h, uid = auth()
    doc, job = upload_and_convert(client, h, maker(tmp_path / name), options)
    return h, uid, doc, job


# ------------------------------------------------------------------ claiming
def test_concurrent_claims_never_double_claim(client, auth, tmp_path):
    ids = {_seed(client, auth, tmp_path)[3]["id"] for _ in range(6)}
    sf = get_session_factory()
    claims, lock = [], threading.Lock()
    barrier = threading.Barrier(12)

    def work():
        barrier.wait()
        while (c := q.claim_job(sf, f"w-{threading.get_ident()}", 60)) is not None:
            with lock:
                claims.append(c)

    threads = [threading.Thread(target=work) for _ in range(12)]
    [t.start() for t in threads]; [t.join() for t in threads]
    assert sorted(str(c.job_id) for c in claims) == sorted(ids)  # every job exactly once
    assert len({c.attempt_id for c in claims}) == 6


def test_claim_sets_lease_attempt_and_status(client, auth, tmp_path):
    _, _, doc, job = _seed(client, auth, tmp_path)
    c = q.claim_job(get_session_factory(), "w1", 60)
    j = _job_row(job["id"])
    assert j.status == "processing" and j.attempt_count == 1 and j.attempt_id == c.attempt_id and j.lease_owner == "w1"
    assert j.lease_expires_at > datetime.now(timezone.utc) and j.started_at
    with get_session_factory()() as s:
        assert s.get(Document, uuid.UUID(doc["id"])).status == "processing"
    assert q.claim_job(get_session_factory(), "w2", 60) is None  # nothing else claimable


def test_claim_respects_next_attempt_at(client, auth, tmp_path):
    _, _, _, job = _seed(client, auth, tmp_path)
    with get_session_factory().begin() as s:
        s.get(ConversionJob, uuid.UUID(job["id"])).next_attempt_at = datetime.now(timezone.utc) + timedelta(hours=1)
    assert q.claim_job(get_session_factory(), "w", 60) is None


# ------------------------------------------------------------------ leases, recovery, fencing
def test_expired_lease_is_recovered_with_backoff_and_then_succeeds(client, auth, tmp_path):
    """Worker dies mid-job: the job survives, is re-queued, and a new worker completes it."""
    h, _, doc, job = _seed(client, auth, tmp_path)
    sf = get_session_factory()
    dead = q.claim_job(sf, "dead-worker", 60)
    with sf.begin() as s:
        s.get(ConversionJob, dead.job_id).lease_expires_at = PAST
    assert q.recover_expired(sf, retry_base=10) == 1
    j = _job_row(job["id"])
    assert j.status == "queued" and j.attempt_id is None and j.attempt_count == 1 and j.error_code == "WORKER_LOST"
    assert j.next_attempt_at > datetime.now(timezone.utc) + timedelta(seconds=5)  # backoff applied
    with sf.begin() as s:
        s.get(ConversionJob, dead.job_id).next_attempt_at = PAST
    status, c2 = run_worker_once()
    assert status == "completed" and c2.attempt_count == 2
    assert client.get(f"{API}/jobs/{job['id']}", headers=h).json()["error_code"] is None


def test_lease_expiry_exhausts_attempts_and_fails(client, auth, tmp_path):
    _, _, _, job = _seed(client, auth, tmp_path)
    sf = get_session_factory()
    for _ in range(3):
        c = q.claim_job(sf, "w", 60)
        with sf.begin() as s:
            s.get(ConversionJob, c.job_id).lease_expires_at = PAST
        q.recover_expired(sf, 0)
    j = _job_row(job["id"])
    assert j.status == "failed" and j.error_code == "WORKER_LOST" and j.attempt_count == 3
    with sf() as s:
        assert s.get(Document, j.document_id).status == "failed"


def test_live_lease_is_not_recovered(client, auth, tmp_path):
    _seed(client, auth, tmp_path)
    q.claim_job(get_session_factory(), "w", 600)
    assert q.recover_expired(get_session_factory(), 10) == 0


def test_stale_worker_cannot_publish_or_change_state(client, auth, tmp_path):
    h, _, doc, job = _seed(client, auth, tmp_path)
    sf = get_session_factory()
    a = q.claim_job(sf, "A", 60)
    with sf.begin() as s:
        s.get(ConversionJob, a.job_id).lease_expires_at = PAST
    q.recover_expired(sf, 0)
    with sf.begin() as s:
        s.get(ConversionJob, a.job_id).next_attempt_at = PAST
    b = q.claim_job(sf, "B", 60)
    assert b.attempt_id != a.attempt_id

    result = dict(parser="x", parser_version="1", schema_version="1.0", tokenizer="cl100k_base", token_count=1, chunk_count=1,
                  processing_duration_ms=1, warnings=[], page_count=None)
    arts = [dict(format="txt", storage_path="p", file_size=1, sha256="0" * 64)]
    with pytest.raises(q.StaleAttempt):
        q.publish_success(sf, a, result, arts)
    assert q.heartbeat(sf, a, 60) is False and q.set_stage(sf, a, "parsing", 30) is False
    with pytest.raises(q.StaleAttempt):
        q.finish_failure(sf, a, "X", "stale failure", False, 1)
    with pytest.raises(q.StaleAttempt):
        q.finish_cancelled(sf, a)
    j = _job_row(job["id"])
    assert j.status == "processing" and j.attempt_id == b.attempt_id and j.error_code is None  # B untouched
    with sf() as s:
        assert s.query(ConversionResult).count() == 0
    assert q.publish_success(sf, b, result, arts)  # the current owner can publish
    assert _job_row(job["id"]).status == "completed"
    with pytest.raises(q.StaleAttempt):  # publishing twice is refused, never duplicated
        q.publish_success(sf, b, result, arts)
    with sf() as s:
        assert s.query(ConversionResult).count() == 1 and s.query(Artifact).count() == 1


def test_stale_worker_mid_processing_discards_result_and_stops_child(client, auth, tmp_path, monkeypatch):
    monkeypatch.setenv("INGEST_CHILD_PRELOAD", "tests.preload_hang")
    _, _, _, job = _seed(client, auth, tmp_path)
    s = get_settings().model_copy(update={"heartbeat_seconds": 1})
    sf = get_session_factory()
    claim = q.claim_job(sf, "A", 60)
    out = {}
    t = threading.Thread(target=lambda: out.update(r=process_job(sf, get_storage(), s, claim)))
    t.start()
    time.sleep(1.5)
    with sf.begin() as db:  # another worker takes over
        db.get(ConversionJob, claim.job_id).attempt_id = uuid.uuid4()
    t.join(timeout=20)
    assert not t.is_alive() and out["r"] == "stale"
    assert _converted_files() == []


# ------------------------------------------------------------------ process failures
def test_parser_timeout_kills_child_and_fails_without_retry(client, auth, tmp_path, monkeypatch):
    monkeypatch.setenv("INGEST_CHILD_PRELOAD", "tests.preload_hang")
    h, _, doc, job = _seed(client, auth, tmp_path)
    s = get_settings().model_copy(update={"max_processing_seconds": 2})
    t0 = time.monotonic()
    status, _ = run_worker_once(s)
    assert status == "failed" and time.monotonic() - t0 < 15
    j = client.get(f"{API}/jobs/{job['id']}", headers=h).json()
    assert j["error_code"] == "PROCESSING_TIMEOUT" and j["attempt_count"] == 1 and j["status"] == "failed"
    assert client.get(f"{API}/documents/{doc['id']}", headers=h).json()["status"] == "failed"


def test_worker_crash_is_retried_with_backoff_until_attempts_exhausted(client, auth, tmp_path, monkeypatch):
    monkeypatch.setenv("INGEST_CHILD_PRELOAD", "tests.preload_crash")
    _, _, _, job = _seed(client, auth, tmp_path)
    sf = get_session_factory()
    status, _ = run_worker_once()
    assert status == "queued"
    j = _job_row(job["id"])
    assert j.error_code == "WORKER_CRASH" and j.attempt_count == 1 and j.next_attempt_at > datetime.now(timezone.utc)
    assert q.claim_job(sf, "w", 60) is None  # backoff holds it back
    waits = []
    for expected in ("queued", "failed"):
        with sf.begin() as s:
            row = s.get(ConversionJob, j.id)
            waits.append((row.next_attempt_at - datetime.now(timezone.utc)).total_seconds())
            row.next_attempt_at = PAST
        status, _ = run_worker_once()
        assert status == expected
    assert _job_row(job["id"]).status == "failed" and _job_row(job["id"]).attempt_count == 3
    assert waits[0] > 5  # exponential backoff between attempts


def test_corrupt_document_fails_once_with_clear_error(client, auth, tmp_path):
    bad = tmp_path / "broken.docx"
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", "this is not xml <<<")
    h, _, _, job = _seed(client, auth, tmp_path, maker=lambda p: bad, name="broken.docx")
    assert run_worker_once()[0] == "failed"
    j = client.get(f"{API}/jobs/{job['id']}", headers=h).json()
    assert j["error_code"] == "CORRUPT_DOCUMENT" and j["attempt_count"] == 1 and j["retryable"] is False
    assert client.post(f"{API}/jobs/{job['id']}/retry", headers=h).status_code == 409


def test_cancellation_during_processing(client, auth, tmp_path, monkeypatch):
    monkeypatch.setenv("INGEST_CHILD_PRELOAD", "tests.preload_hang")
    monkeypatch.setattr(runner, "CANCEL_GRACE_SECONDS", 1)
    h, _, doc, job = _seed(client, auth, tmp_path)
    s = get_settings().model_copy(update={"heartbeat_seconds": 1})
    sf = get_session_factory()
    claim = q.claim_job(sf, "w", 60)
    out = {}
    t = threading.Thread(target=lambda: out.update(r=process_job(sf, get_storage(), s, claim)))
    t.start()
    time.sleep(0.5)
    r = client.post(f"{API}/jobs/{job['id']}/cancel", headers=h)
    assert r.status_code == 200 and r.json()["cancel_requested"] is True and r.json()["status"] == "processing"
    t.join(timeout=25)
    assert out["r"] == "cancelled"
    j = client.get(f"{API}/jobs/{job['id']}", headers=h).json()
    assert j["status"] == "cancelled" and j["progress"] == 0
    assert client.get(f"{API}/documents/{doc['id']}", headers=h).json()["status"] == "uploaded"
    assert _converted_files() == []
    with sf() as db:
        assert db.query(ConversionResult).count() == 0


def test_cooperative_cancellation_between_stages(tmp_path):
    from app.pipelines.convert import Cancelled, Limits, run_conversion
    from app.pipelines.options import ConversionOptions

    calls = []
    with pytest.raises(Cancelled):
        run_conversion(source=fx.make_txt(tmp_path / "a.txt"), out_dir=tmp_path / "o", document_id=uuid.uuid4(), filename="a.txt",
                       mime_type="text/plain", fmt="txt", options=ConversionOptions(), limits=Limits(),
                       on_stage=lambda s, p: calls.append(s), should_cancel=lambda: len(calls) >= 2)
    assert calls == ["inspecting", "parsing"]


# ------------------------------------------------------------------ storage failures and orphans
def test_storage_failure_mid_upload_leaves_no_partial_artifacts_and_retries(client, auth, tmp_path):
    from app.storage.base import StorageError

    h, _, _, job = _seed(client, auth, tmp_path)
    st = get_storage()
    real, n = st.put_file, {"n": 0}

    def flaky(bucket, path, file, ct):
        if bucket == get_settings().converted_bucket:
            n["n"] += 1
            if n["n"] == 3:
                raise StorageError("down")
        return real(bucket, path, file, ct)

    st.put_file = flaky
    status, _ = run_worker_once()
    assert status == "queued"  # transient: retried
    assert _converted_files() == []  # artifacts 1 and 2 were rolled back
    with get_session_factory()() as s:
        assert s.query(StorageCleanupTask).count() == 0 and s.query(Artifact).count() == 0
    j = _job_row(job["id"])
    assert j.error_code == "STORAGE_ERROR" and j.status == "queued"
    st.put_file = real
    with get_session_factory().begin() as s:
        s.get(ConversionJob, j.id).next_attempt_at = PAST
    assert run_worker_once()[0] == "completed"
    assert len(_converted_files()) == 4


def test_source_download_failure_is_retried(client, auth, tmp_path):
    from app.storage.base import StorageError

    _, _, _, job = _seed(client, auth, tmp_path)
    st = get_storage()
    real = st.download_to
    st.download_to = lambda *a, **k: (_ for _ in ()).throw(StorageError("down"))
    assert run_worker_once()[0] == "queued"
    st.download_to = real
    assert _job_row(job["id"]).error_code == "STORAGE_ERROR"


def test_orphaned_attempt_objects_are_detected_and_deleted(client, auth, tmp_path):
    """Worker uploads artifacts, then dies before publishing: the pre-registered cleanup task removes them."""
    _, _, _, job = _seed(client, auth, tmp_path)
    sf, st, s = get_session_factory(), get_storage(), get_settings()
    claim = q.claim_job(sf, "dying", 60)
    from app.storage.base import artifact_path

    path = artifact_path(claim.owner_id, claim.document_id, claim.job_id, claim.attempt_id, "output.md")
    q.register_cleanup(sf, claim, s.converted_bucket, [path], datetime.now(timezone.utc) + timedelta(seconds=900))
    f = tmp_path / "x"; f.write_text("orphan")
    st.put_file(s.converted_bucket, path, f, "text/plain")
    assert q.sweep_cleanup(sf, st) == 0 and st.exists(s.converted_bucket, path)  # attempt may still be running
    with sf.begin() as db:
        db.query(StorageCleanupTask).update({"not_before": PAST})
    assert q.sweep_cleanup(sf, st) == 1 and not st.exists(s.converted_bucket, path)


def test_published_artifacts_are_not_swept(client, auth, tmp_path):
    _, _, _, job = _seed(client, auth, tmp_path)
    assert run_worker_once()[0] == "completed"
    with get_session_factory().begin() as db:
        db.query(StorageCleanupTask).update({"not_before": PAST})
    assert q.sweep_cleanup(get_session_factory(), get_storage()) == 0
    assert len(_converted_files()) == 4


# ------------------------------------------------------------------ isolation and hygiene
def test_child_process_never_receives_credentials(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pw@h/db")
    monkeypatch.setenv("SUPABASE_SERVER_KEY", "super-secret")
    monkeypatch.setenv("SUPABASE_JWT_SECRET", "jwt-secret")
    env = runner._child_env(get_settings())
    assert not {"DATABASE_URL", "SUPABASE_SERVER_KEY", "SUPABASE_JWT_SECRET", "SUPABASE_URL"} & set(env)
    assert "super-secret" not in json.dumps(env)


def test_temp_files_are_cleaned_after_success_and_failure(client, auth, tmp_path, monkeypatch):
    before = set(glob.glob(tempfile.gettempdir() + "/ingest-job-*")) | set(glob.glob(tempfile.gettempdir() + "/ingest-upload-*"))
    _seed(client, auth, tmp_path)
    run_worker_once()
    _seed(client, auth, tmp_path, maker=lambda p: fx.make_pdf(p, scanned=True), name="s.pdf")
    run_worker_once()
    after = set(glob.glob(tempfile.gettempdir() + "/ingest-job-*")) | set(glob.glob(tempfile.gettempdir() + "/ingest-upload-*"))
    assert after == before


def test_progress_is_stage_based_and_100_only_when_persisted(client, auth, tmp_path):
    h, _, _, job = _seed(client, auth, tmp_path)
    seen = []
    sf = get_session_factory()
    real = q.set_stage

    def spy(sf_, c, stage, progress):
        seen.append((stage, progress))
        return real(sf_, c, stage, progress)

    q.set_stage = spy
    try:
        run_worker_once()
    finally:
        q.set_stage = real
    stages = [s for s, _ in seen]
    order = ["downloading", "inspecting", "parsing", "normalizing", "tokenizing", "chunking", "exporting", "persisting"]
    # Stages are observed by polling the child, so very fast jobs may skip some; they never go out of order or repeat.
    assert stages[0] == "downloading" and stages[-1] == "persisting"
    assert [order.index(x) for x in stages] == sorted(order.index(x) for x in set(stages))
    progress = [p for _, p in seen]
    assert progress == sorted(progress) and max(progress) < 100
    final = client.get(f"{API}/jobs/{job['id']}", headers=h).json()
    assert final["progress"] == 100 and final["status"] == "completed"


def test_result_publication_is_atomic_on_database_error(client, auth, tmp_path):
    """If artifact rows fail to insert, no result row, no completed job, no stray objects."""
    _, _, _, job = _seed(client, auth, tmp_path)
    sf, s = get_session_factory(), get_settings()
    claim = q.claim_job(sf, "w", 60)
    result = dict(parser="x", parser_version="1", schema_version="1.0", tokenizer="t", token_count=1, chunk_count=1,
                  processing_duration_ms=1, warnings=[], page_count=None)
    bad = [dict(format="exe", storage_path="p", file_size=1, sha256="0" * 64)]  # violates the format CHECK constraint
    from sqlalchemy.exc import IntegrityError

    with pytest.raises(IntegrityError):
        q.publish_success(sf, claim, result, bad)
    with sf() as db:
        assert db.query(ConversionResult).count() == 0
    assert _job_row(job["id"]).status == "processing"


# ------------------------------------------------------------------ real worker loop
def test_worker_loop_processes_jobs_end_to_end(client, auth, tmp_path, monkeypatch):
    from app.workers.main import start_workers

    monkeypatch.setattr(get_settings(), "worker_poll_seconds", 0.2)
    h, _, doc, job = _seed(client, auth, tmp_path, maker=fx.make_docx, name="m.docx")
    stop = threading.Event()
    threads = start_workers(stop, 1)
    try:
        deadline = time.monotonic() + 40
        status = None
        while time.monotonic() < deadline:
            status = client.get(f"{API}/jobs/{job['id']}", headers=h).json()["status"]
            if status in ("completed", "failed"):
                break
            time.sleep(0.3)
        assert status == "completed"
    finally:
        stop.set()
        [t.join(timeout=10) for t in threads]
    assert client.get(f"{API}/jobs/{job['id']}/result", headers=h).json()["chunk_count"] > 0
