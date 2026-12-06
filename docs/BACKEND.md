# Backend services

- `apps/api/app/routes` contains account-scoped FastAPI endpoints for documents, jobs, collections, artifacts and developer keys.
- `apps/api/app/workers` claims jobs in PostgreSQL and runs conversion in a separate child process. The worker leases, retries and recovers interrupted jobs.
- `apps/api/app/pipelines` extracts and normalizes document blocks, measures and chunks text with a selected tokenizer, and validates export artifacts.
- `apps/api/alembic` owns the database schema. The API container applies migrations before serving requests.
- `apps/api/tests` includes parser, tokenizer, authorization, integration, job, and worker tests.

See the [deployment instructions](../README.md), [API contract](API.md), and [operating limitations](LIMITATIONS.md).
