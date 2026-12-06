# Processing and deployment limits

- The default Lite engine supports source documents with extractable text. It rejects scanned-only PDFs with `OCR_REQUIRED`. The browser displays this failure and offers the engine options reported by the server.
- Full mode uses Docling models and RapidOCR. Its deployment needs separate resource and scanned-document validation before enabling it for users. The Lite verification does not certify Full mode.
- The end-to-end stack can be exercised with local PostgreSQL and filesystem storage. Hosted Supabase email delivery, production RLS policies and storage credentials should be confirmed in the target project before opening the deployment to users.
- Lite mode does not reconstruct PDF reading order or tables. It uses cached XLSX formula values and does not execute formulas. Output preview limits apply to the UI. Signed downloads return the entire export.
- Originals remain in private storage so jobs can be retried. Deleting a document schedules its originals and artifacts for cleanup. Back up storage and the database together.
- API rate limiting is per process. For scaled deployments, add shared ingress limits and a tested worker capacity plan. Concurrent requests for one account can briefly exceed the configured storage quota.
- Full-mode models need more memory and storage than Lite. A sleeping host pauses job execution until the worker starts again and recovers its leases.
