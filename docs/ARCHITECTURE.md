# Architecture

```
Browser --Bearer JWT--> Next.js API proxy --> FastAPI (api) --SQL--> Postgres <--SKIP LOCKED-- worker
                                      |                                                        |
                                      +----------- Supabase Storage (private buckets) <--------+
                                                                                        child process
                                                                                        (parse, OCR, chunk)
```

## Job lifecycle

1. `POST /documents/{id}/convert` validates ownership + options, enforces quotas, inserts a `queued` job (idempotent via
   `Idempotency-Key`, unique per owner) and returns 202.
2. A worker claims with `SELECT ... FOR UPDATE SKIP LOCKED`, sets `processing`, a lease and a fresh `attempt_id`, then
   **commits before doing any work**.
3. The worker downloads the source and starts `app.workers.child` in its own process group. It heartbeats the lease,
   mirrors stage progress, forwards cancellation, and kills the child on timeout.
4. Artifacts are validated in the child, registered in `storage_cleanup_tasks` *before* upload, uploaded under
   `owner/document/job/attempt/output.ext`, then published in **one transaction** fenced on `(job, attempt_id, processing)`.
5. A stale worker (lease expired, superseded, or cancelled) cannot publish: its objects are deleted and its result discarded.

Recovery: `recover_expired` re-queues jobs whose lease expired (exponential backoff, bounded attempts, then `failed/WORKER_LOST`).
`sweep_cleanup` deletes orphaned objects (crashed attempts, interrupted deletions) and retries until storage confirms.

State machine: `queued -> processing | cancelled`; `processing -> completed | failed | queued | cancelled`; `failed -> queued` (manual retry).
Only transient failures are retried automatically (storage errors, worker crashes). Corrupt, encrypted and empty documents,
timeouts and OCR-required failures are not.

## Pipeline stages

inspect -> parse (MarkItDown/pypdf or Docling) -> normalize -> tokenize -> chunk -> export + validate. Progress is reported only at
real stage boundaries; very fast jobs may skip intermediate stages because stages are observed by polling.

* **Canonical schema 1.0** is identical for every parser. Unknown values are `null`; page numbers are empty when the format has no
  reliable pagination (DOCX, HTML, TXT, XLSX). PPTX slides are reported as pages.
* **Chunking** is deterministic, rule-based and structure-aware. It is *not* embedding-based semantic chunking. Heading context is
  prefixed and counted inside the limit; tables split on row boundaries with the header repeated; code blocks stay fenced; unbroken
  text falls back to character splitting. Every chunk's token count is measured on the final text and verified <= `chunk_size`.
* Token counts are tokenizer-specific (`cl100k_base` by default) and recorded with the result.

## Data model

`profiles`, `collections`, `documents`, `conversion_jobs`, `conversion_results`, `artifacts`, `api_keys` as specified, plus
`storage_cleanup_tasks`, and extra job columns `attempt_id` (fencing token) and `cancel_requested`. UUID keys, timezone-aware timestamps,
CHECK-constrained statuses, partial unique index on `(owner_id, idempotency_key)`, composite owner foreign keys, RLS enabled on all tables.
Deleting a collection sets `documents.collection_id` to NULL (documents are kept); deleting a document cascades to jobs, results and artifacts
and enqueues storage cleanup in the same transaction.

## Decisions and trade-offs

* **Sync SQLAlchemy + threadpool routes.** FastAPI runs `def` routes in a threadpool, so the event loop never parses documents.
* **Polling, not websockets** for job status (per spec); the client backs off exponentially and stops at terminal states.
* **In-process rate limiter**: per API process only. Use a proxy-level limiter if you run several API instances.
* **API-key hashing**: SHA-256 (keys are 256-bit random, so slow hashing adds nothing); verification is constant-time.
* **Supabase connection**: the API connects as a privileged DB role and enforces ownership in code; RLS policies are a second layer for
  any PostgREST / user-scoped access.
