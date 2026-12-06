# Ingest

Ingest converts PDFs, Office documents, HTML and text into Markdown, JSON, JSONL and plain text for search and AI workflows. The repository contains the Next.js frontend, FastAPI service, background conversion worker and typed API client.

## Screenshots

### Landing page

![Ingest landing page with the interactive document pipeline, format highlights, and conversion links.](docs/screenshots/landing-desktop.png)

### Conversion workspace

![Connected Ingest workspace showing the Markdown export of an HTML project handoff, with token and chunk counts and download controls.](docs/screenshots/conversion-workspace.png)

### Collections in dark mode

![Three glass document folders in dark mode, with the AI Knowledge Base folder open and its documents visible.](docs/screenshots/collections-dark.png)

<details>
<summary>Mobile preview in dark mode</summary>

<img src="docs/screenshots/landing-mobile.png" alt="Mobile Ingest landing page in dark mode with the theme switch and conversion buttons." width="390">

</details>

## Deploy with Docker Compose

1. Create a Supabase project. Enable email/password sign-in, set the site's public URL, and allow `<site-url>/workspace` as an authentication redirect. Set up email delivery if your deployment uses sign-up confirmation or password resets.
2. Create private storage buckets named `original-documents` and `converted-documents`. Copy the project URL, public key, server storage key, and PostgreSQL direct or session-pooler connection string into a local `.env` copied from `.env.example`. Keep the server key and database password on the backend. Use TLS for the production site and database connection.
3. Build and start the web, API and worker services.

```sh
docker compose up --build -d --wait
```

Open [the local site](http://127.0.0.1:3000), sign in, and upload a document. The API applies Alembic migrations at startup. Check dependencies at [the readiness endpoint](http://127.0.0.1:3000/api/v1/ready) and inspect service logs with `docker compose logs api worker`.

The web port binds to loopback by default. For a public deployment, route HTTPS from your host's reverse proxy to the web port. Allow uploads at least as large as `MAX_UPLOAD_SIZE_MB` plus multipart overhead. The API and worker are reachable only inside the Compose network. For single-host filesystem storage, configure `STORAGE_BACKEND=local`, set `PUBLIC_API_URL` to the publicly reachable web origin, and set a random `LOCAL_SIGNING_SECRET` of at least 32 characters. Back up the database and the named `data` volume if using filesystem storage.

### Processing modes

The default deployment uses Lite mode. It processes text-bearing PDFs, DOCX, PPTX, XLSX, HTML and TXT. Scanned PDFs require Full mode with Docling and RapidOCR, which needs substantially more memory and model storage. To experiment with Full mode, set both `INSTALL_FULL=1` and `PROCESSING_MODE=full`, then rebuild. See [processing and deployment limitations](docs/LIMITATIONS.md) for the verification scope.

## Run the frontend locally

Use Node.js 22.13 or newer and pnpm 11. Run `pnpm install --frozen-lockfile` and `pnpm dev` from the project root. The sample workspace is available without backend configuration and keeps sample data in the browser.

To connect the dev frontend to a running API, set `INGEST_API_UPSTREAM`, `INGEST_SUPABASE_URL` and `INGEST_SUPABASE_PUBLISHABLE_KEY` in `apps/web/.env.local`. The API upstream must be reachable from the Next.js server. The browser accesses it through the same-origin `/api/v1` route. The authentication redirect URL should match the frontend origin in use.

## Verify

Run `pnpm lint`, `pnpm typecheck`, `pnpm build`, and `pnpm --filter @ingest/api-client test` after building the client. For the backend suite, use Python 3.12 on Linux, run `uv venv` and `uv pip install -r pyproject.toml --extra dev` in `apps/api`, then run `uv run --no-sync pytest`. The suite starts its own temporary PostgreSQL instance.

- [API contract and examples](docs/API.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Frontend integration](docs/FRONTEND_INTEGRATION.md)

## Component sources

The interactive hero and GlassFolder components came from the supplied references. The [karaUI Bento Grid](https://dev.21st.dev/@my/components/bento-grid) and [Caliper UI File Upload](https://dev.21st.dev/@sarmaasis/components/file-upload) are credited in [third-party notices](THIRD_PARTY_NOTICES.md).
